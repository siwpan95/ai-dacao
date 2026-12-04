#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""评审闭环：导出候选 → 人标 +/- → 折算权重。

这是「自动机」与「生成器」的分界线：前四版都能生成，但没有回路 —— 人觉得哪句好，
系统不知道。这里把它接上。

三条来自调研的纪律（见 docs/plans/2026-12-03-automaton-loop.md §2）：

1. **三态标记，不打分**：人擅长比较、不擅长打分（1–5 分里 70% 只用 3 和 5）。
   评审文件里只写 ``[+]`` / ``[-]`` / ``[ ]``。
2. **贝叶斯折算，不是命中率**：一次 ``+`` 的命中率是 100%，直接乘会翻倍；
   ``Beta(1,1)`` 后验给出 2/3，温和得多。样本不足 3 次不调 —— 一次评价不改命。
3. **下限 0.2×**：差词也要保有被再次看到的机会，否则它永远拿不到新评价
   （这是 bandit 里「探索 floor」的离线版）。

归因是句子级的：一句被标 ``+``，它用到的模板与全部词条各 +1。不是精确归因，
但多轮之后噪声会被平均；不做「哪个词贡献大」的猜测 —— 没有数据支撑的臆断比不猜更糟。
"""

from __future__ import annotations

import gzip
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .archive import item_id, read_texts
from .models import Pack

# 评审文件里的一行结论：[+] 1. 句子
VERDICT_LINE = re.compile(r"^\[(?P<mark>[+\- ])\]\s*(?P<index>\d+)\.\s*(?P<text>.*)$")
# 紧随其后的元信息：# 模板=tpl.x | 主角=打工人 | 动作=...
META_LINE = re.compile(r"^\s*#\s*(?P<body>.+)$")

DEFAULT_WEIGHTS_PATH = "content/user/weights.yaml"

# 折算参数
PRIOR_PLUS = 1.0   # Beta(1,1) 先验：等价于「先给每个词一次 + 一次 -」
PRIOR_MINUS = 1.0
MIN_VOTES = 3      # 少于 3 次评价不动权重
LOWER_RATIO = 0.2  # 权重下限（相对 base）
UPPER_RATIO = 3.0  # 权重上限

# 统计结构：{"templates": {id: {plus, minus}}, "slots": {槽位: {词条: {plus, minus}}}}
Stats = Dict[str, Dict[str, Any]]


@dataclass
class Verdict:
    """一条评审结论：标记 + 句子 + 它用到的模板与词条。"""

    mark: str            # "+" | "-" | " "
    index: int
    text: str
    id: str = ""         # 成品 id（px-…）；老文件没有就按正文重算
    template: str = ""
    slots: Dict[str, str] = field(default_factory=dict)

    @property
    def counted(self) -> bool:
        return self.mark in ("+", "-")


# --------------------------------------------------------------------------- #
# 导出
# --------------------------------------------------------------------------- #
def build_review(
    items: Sequence[Dict[str, Any]],
    pack: Pack,
    *,
    seed: Optional[int] = None,
    limit: Optional[int] = None,
) -> str:
    """生成人可编辑的评审文件。"""
    lines = [
        f"# paixu-textgen 评审文件 · 指纹 {pack.fingerprint()} · seed={seed}",
        "# 把 [ ] 改成 [+] 或 [-]（留空=跳过），改完跑：paixu-textgen --apply 本文件",
        "# 只标句子，不用打分：一句好就是 +，读着别扭就是 -。",
        "",
    ]
    for position, item in enumerate(items[: limit or len(items)], start=1):
        slots = item.get("slots", {})
        lines.append(f"[ ] {position}. {item['text']}")
        detail = " | ".join(
            [f"id={item_id(item['text'])}", f"模板={item.get('template', '-')}"]
            + [f"{k}={v}" for k, v in slots.items()]
        )
        lines.append(f"    # {detail}")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# 解析
# --------------------------------------------------------------------------- #
def parse_review(text: str) -> Tuple[List[Verdict], List[str]]:
    """解析评审文件；返回 ``(结论列表, 问题列表)``。坏行不抛异常，只记录。"""
    verdicts: List[Verdict] = []
    problems: List[str] = []
    current: Optional[Verdict] = None
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip()
        if not line.strip():
            continue
        verdict_match = VERDICT_LINE.match(line)
        if verdict_match:
            current = Verdict(
                mark=verdict_match.group("mark"),
                index=int(verdict_match.group("index")),
                text=verdict_match.group("text").strip(),
            )
            verdicts.append(current)
            continue
        meta_match = META_LINE.match(line)
        if meta_match and current is not None:
            _apply_meta(current, meta_match.group("body"), problems, lineno)
            continue
        if not line.lstrip().startswith("#"):
            problems.append(f"第 {lineno} 行无法识别（既不是 [标记] 也不是注释）: {line.strip()[:40]}")
    return verdicts, problems


def _apply_meta(verdict: Verdict, body: str, problems: List[str], lineno: int) -> None:
    for part in body.split("|"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        key, _, value = part.partition("=")
        key, value = key.strip(), value.strip()
        if key == "id":
            verdict.id = value
        elif key == "模板":
            verdict.template = value
        elif key:
            verdict.slots[key] = value
    if not verdict.template and not verdict.slots:
        problems.append(f"第 {lineno} 行的元信息里没有模板或槽位，这条标记会被忽略")


# --------------------------------------------------------------------------- #
# 台账
# --------------------------------------------------------------------------- #
DEFAULT_LEDGER = "output/reviews/ledger.jsonl"


def write_ledger(path: Path, verdicts: Iterable[Verdict]) -> int:
    """把本次评审追加到台账（只记 +/-，跳过 [ ]）。同 id 多次评审都留痕。"""
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    count = 0
    with path.open("a", encoding="utf-8") as handle:
        for verdict in verdicts:
            if not verdict.counted:
                continue
            record = {
                "ts": stamp,
                "id": verdict.id or item_id(verdict.text),
                "mark": verdict.mark,
                "text": verdict.text,
                "template": verdict.template,
                "slots": verdict.slots,
            }
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    return count


def _ledger_ids(ledger_path: Path) -> set:
    reviewed: set = set()
    path = Path(ledger_path).expanduser()
    if path.is_file():
        for line in path.read_text("utf-8-sig").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            text = str(row.get("text") or "")
            rid = str(row.get("id") or item_id(text)) if text else str(row.get("id") or "")
            if rid:
                reviewed.add(rid)
    return reviewed


def unreviewed_items(archive_dir: Path, ledger_path: Path) -> List[Dict[str, str]]:
    """成品库里还没进台账的条目（按 id 去重），供 --pipeline 生成评审队列。"""
    directory = Path(archive_dir).expanduser()
    reviewed = _ledger_ids(ledger_path)
    items: List[Dict[str, str]] = []
    seen = set()
    for path in sorted(directory.rglob("*.jsonl")) + sorted(directory.rglob("*.jsonl.gz")):
        handle = gzip.open(path, "rt", encoding="utf-8-sig") if path.suffix == ".gz" else path.open("r", encoding="utf-8-sig")
        try:
            with handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    text = str(row.get("text") or "")
                    if not text:
                        continue
                    rid = str(row.get("id") or item_id(text))
                    if rid in reviewed or rid in seen:
                        continue
                    seen.add(rid)
                    items.append({"id": rid, "text": text})
        except OSError:
            continue
    return items


def review_status(archive_dir: Path, ledger_path: Path) -> Dict[str, Any]:
    """成品 vs 台账对账：已评审 / 未评审。id 从正文重算，老数据也能对上。"""
    directory = Path(archive_dir).expanduser()
    files = sorted(directory.rglob("*.jsonl")) + sorted(directory.rglob("*.jsonl.gz"))
    texts = [text for file in files for text in read_texts(file)]
    total_ids = {item_id(text) for text in texts}
    reviewed = _ledger_ids(ledger_path)
    covered = reviewed & total_ids
    return {
        "archive": str(archive_dir),
        "ledger": str(Path(ledger_path).expanduser()),
        "total": len(total_ids),
        "reviewed": len(covered),
        "unreviewed": len(total_ids - covered),
        "coverage": round(len(covered) / len(total_ids), 3) if total_ids else 0.0,
    }


def summarize_status(report: Dict[str, Any]) -> List[str]:
    lines = [
        f"评审台账: {report['ledger']}",
        f"  成品 {report['total']} 条（按 id 去重）/ 已评审 {report['reviewed']} "
        f"（{report['coverage']:.1%}）/ 未评审 {report['unreviewed']}",
    ]
    if report["unreviewed"] and report["coverage"] < 0.2:
        lines.append("  提示: 覆盖率 <20%，先攒评审再谈权重自动调整")
    return lines


# --------------------------------------------------------------------------- #
# 折算
# --------------------------------------------------------------------------- #
def fold_verdicts(verdicts: Iterable[Verdict]) -> Stats:
    """把句子级标记摊到它用到的模板与词条上（嵌套结构，YAML 里能直接读）。"""
    counts: Stats = {"templates": {}, "slots": {}}
    for verdict in verdicts:
        if not verdict.counted:
            continue
        bucket = "plus" if verdict.mark == "+" else "minus"
        if verdict.template:
            entry = counts["templates"].setdefault(verdict.template, {"plus": 0, "minus": 0})
            entry[bucket] += 1
        for slot, value in verdict.slots.items():
            if not value or "$" in value:
                continue  # 引用展开过的值反查不到词条，跳过
            slot_stats = counts["slots"].setdefault(slot, {})
            entry = slot_stats.setdefault(value, {"plus": 0, "minus": 0})
            entry[bucket] += 1
    return counts


def compute_weight(
    base: float,
    plus: int,
    minus: int,
    *,
    min_votes: int = MIN_VOTES,
    lower_ratio: float = LOWER_RATIO,
    upper_ratio: float = UPPER_RATIO,
) -> float:
    """贝叶斯折算：Beta(1,1) 后验均值相对先验的倍率，乘到基准权重上。

    ``p = (plus+1)/(plus+minus+2)``，先验 0.5，所以 ``lift = 2p`` 落在 (0, 2)。
    样本不足 ``min_votes`` 或基准权重非正时原样返回。
    """
    total = plus + minus
    if total < min_votes or base <= 0:
        return base
    posterior = (plus + PRIOR_PLUS) / (total + PRIOR_PLUS + PRIOR_MINUS)
    lift = posterior / 0.5
    weight = base * lift
    return round(min(max(weight, base * lower_ratio), base * upper_ratio), 3)


def _clip(stats: Dict[str, Any]) -> Dict[str, int]:
    return {"plus": int(stats.get("plus", 0)), "minus": int(stats.get("minus", 0))}


def merge_stats(previous: Stats, current: Stats) -> Stats:
    """累计两轮统计（同名 key 相加），结构保持嵌套。"""
    merged: Stats = {"templates": {}, "slots": {}}
    for tid, stats in (previous.get("templates") or {}).items():
        merged["templates"][tid] = _clip(stats)
    for tid, stats in (current.get("templates") or {}).items():
        entry = merged["templates"].setdefault(tid, {"plus": 0, "minus": 0})
        entry["plus"] += int(stats.get("plus", 0))
        entry["minus"] += int(stats.get("minus", 0))
    for slot, values in (previous.get("slots") or {}).items():
        for text, stats in (values or {}).items():
            merged["slots"].setdefault(slot, {})[text] = _clip(stats)
    for slot, values in (current.get("slots") or {}).items():
        for text, stats in (values or {}).items():
            entry = merged["slots"].setdefault(slot, {}).setdefault(text, {"plus": 0, "minus": 0})
            entry["plus"] += int(stats.get("plus", 0))
            entry["minus"] += int(stats.get("minus", 0))
    return merged


def build_overrides(pack: Pack, stats: Stats) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """按累计统计算出覆盖表；同时返回人能读的变化说明。

    始终以 **base 权重**为锚重算（stats 是唯一真相），所以多轮 apply 单调收敛，
    不会因为上一轮的覆盖值产生漂移。
    """
    overrides: Dict[str, Dict[str, Any]] = {"templates": {}, "slots": {}}
    changes: List[str] = []

    templates = {template.id: template for template in pack.templates}
    for tid, counted in (stats.get("templates") or {}).items():
        template = templates.get(tid)
        if template is None:
            continue
        new = compute_weight(template.weight, counted["plus"], counted["minus"])
        if new != template.weight:
            overrides["templates"][tid] = new
            changes.append(
                f"模板 {tid}: {template.weight} → {new}"
                f"（+{counted['plus']} −{counted['minus']}，样本 {counted['plus'] + counted['minus']}）"
            )

    for slot, values in (stats.get("slots") or {}).items():
        slot_def = pack.slots.get(slot)
        if slot_def is None:
            continue
        index = {entry.text: entry for entry in slot_def.entries}
        for text, counted in (values or {}).items():
            target = index.get(text)
            if target is None:
                continue
            new = compute_weight(target.weight, counted["plus"], counted["minus"])
            if new != target.weight:
                overrides["slots"].setdefault(slot, {})[text] = new
                changes.append(
                    f"{slot}/{text}: {target.weight} → {new}"
                    f"（+{counted['plus']} −{counted['minus']}，样本 {counted['plus'] + counted['minus']}）"
                )
    return overrides, changes


# --------------------------------------------------------------------------- #
# 覆盖表读写与应用
# --------------------------------------------------------------------------- #
def _load_yaml(path: Path) -> Dict[str, Any]:
    try:
        import yaml  # 延迟导入，与 loader 一致
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("读写权重表需要 PyYAML：pip install 'paixu[textgen]'") from exc
    try:
        return yaml.safe_load(path.read_text("utf-8")) or {}
    except OSError:
        return {}


def _dump_yaml(data: Dict[str, Any]) -> str:
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("读写权重表需要 PyYAML：pip install 'paixu[textgen]'") from exc
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=True, default_flow_style=False)


def load_weights(path: Path) -> Tuple[Dict[str, Dict[str, Any]], Stats]:
    """读覆盖表：返回 ``(权重覆盖, 历史统计)``。文件不存在时返回空表。"""
    empty_overrides: Dict[str, Dict[str, Any]] = {"templates": {}, "slots": {}}
    empty_stats: Stats = {"templates": {}, "slots": {}}
    if not path.is_file():
        return empty_overrides, empty_stats
    data = _load_yaml(path)
    overrides = {
        "templates": {
            str(k): float(v)
            for k, v in ((data.get("overrides") or {}).get("templates") or {}).items()
        },
        "slots": {
            str(slot): {str(text): float(weight) for text, weight in (values or {}).items()}
            for slot, values in ((data.get("overrides") or {}).get("slots") or {}).items()
        },
    }
    stats: Stats = {"templates": {}, "slots": {}}
    for tid, value in ((data.get("stats") or {}).get("templates") or {}).items():
        stats["templates"][str(tid)] = _clip(value or {})
    for slot, values in ((data.get("stats") or {}).get("slots") or {}).items():
        for text, value in (values or {}).items():
            stats["slots"].setdefault(str(slot), {})[str(text)] = _clip(value or {})
    return overrides, stats


def save_weights(path: Path, overrides: Dict[str, Dict[str, Any]], stats: Stats) -> None:
    """写覆盖表；同时把历史统计存进去，下次才能累计。"""
    payload = {
        "overrides": {
            "templates": dict(sorted((overrides.get("templates") or {}).items())),
            "slots": {
                slot: dict(sorted(values.items()))
                for slot, values in sorted((overrides.get("slots") or {}).items())
            },
        },
        "stats": {
            "templates": dict(sorted((stats.get("templates") or {}).items())),
            "slots": {
                slot: dict(sorted(values.items()))
                for slot, values in sorted((stats.get("slots") or {}).items())
            },
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# 由 paixu-textgen --apply 自动写出的权重覆盖表；手改也生效。\n"
        "# overrides: 按评审折算的权重；stats: 累计的 +/- 计数（下次 apply 在此基础上累加）。\n"
        + _dump_yaml(payload),
        encoding="utf-8",
    )


def apply_overrides(pack: Pack, overrides: Dict[str, Dict[str, Any]]) -> int:
    """把覆盖表套到 pack 上，返回实际改动的条目数。"""
    changed = 0
    template_weights = overrides.get("templates") or {}
    for template in pack.templates:
        if template.id in template_weights:
            template.weight = float(template_weights[template.id])
            changed += 1
    for slot_name, values in (overrides.get("slots") or {}).items():
        slot = pack.slots.get(slot_name)
        if slot is None:
            continue
        for entry in slot.entries:
            if entry.text in values:
                entry.weight = float(values[entry.text])
                changed += 1
    return changed


def format_summary(verdicts: Sequence[Verdict], changes: Sequence[str], path: Path) -> List[str]:
    """给人看的 apply 结果。"""
    plus = sum(1 for v in verdicts if v.mark == "+")
    minus = sum(1 for v in verdicts if v.mark == "-")
    skipped = len(verdicts) - plus - minus
    lines = [f"读取 {len(verdicts)} 条评审：+{plus} −{minus} 跳过 {skipped}"]
    if not changes:
        lines.append("没有需要调整的条目（样本不足 3 次，或全部未变）")
    else:
        lines.append(f"调整 {len(changes)} 项：")
        lines += [f"  {line}" for line in changes]
    lines.append(f"覆盖表已写入 {path}")
    return lines
