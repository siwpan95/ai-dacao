#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练集导出：把生成结果整理成 ``(text, label)`` 样本。

为什么需要单独一层而不是「输出 JSON 就完事」：训练集的下游是分类器，
它关心四件事，和「看一眼文案」完全不同：

1. **标签从哪来**：模板 ID 的中间段（``tpl.workplace.001`` → ``workplace``）。
   不用 tags —— 模板的 tags 是 ``set``，顺序不稳定；用「第一个标签」当 label，
   换个 Python 版本就可能换类别。模板 ID 是作者手写的，分组稳定。
2. **能不能复现**：每条带 seed / fingerprint / template / skeleton；
   ``id`` 是正文哈希前 12 位，同一句话永远同 id，跨批次可对账。
3. **类别平不平衡**：分层切分 + 显式报「最大/最小 = N×」，
   不平衡就让用户看见，而不是让模型悄悄偏向多数类。
4. **下游吃得下吗**：``Chinese-Text-Classification-Pytorch`` 要的是
   ``text\\tlabel_id`` 三件套 + ``class.txt``；这里直接产出，
   不要求用户再写一遍转换脚本。

**诚实的边界**：按模板分组的标签是**结构标签**（workplace / rhetoric / pigeon），
模型很可能学到的是模板指纹而不是语义。它验证的是「管线通不通」，
不是「模型懂不懂文案」。真正的质量标签要等 write 的审校结果接进来。
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

UNKNOWN_LABEL = "untagged"
SPLIT_NAMES = ("train", "dev", "test")


def infer_label(template_id: str, tags: Iterable[str] = ()) -> str:
    """模板 ID 的第二段就是分组；没有 ID 时退回标签字典序第一个。"""
    parts = (template_id or "").split(".")
    if len(parts) >= 3 and parts[0] == "tpl" and parts[1]:
        return parts[1]
    if len(parts) >= 2 and parts[0] and parts[0] != "tpl":
        return parts[0]
    ordered = sorted(tags)
    return ordered[0] if ordered else UNKNOWN_LABEL


def build_record(
    item: Dict[str, Any],
    *,
    label: str,
    tags: Sequence[str],
    source: str,
    seed: Optional[int],
    fingerprint: str,
) -> Dict[str, Any]:
    """一条训练样本；``id`` 用正文哈希，同一句话跨批次可对账。"""
    text = item.get("text", "")
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
    return {
        "id": f"px-{digest}",
        "text": text,
        "label": label,
        "tags": sorted(tags),
        "source": source,
        "template": item.get("template", ""),
        "skeleton": item.get("skeleton", ""),
        "seed": seed,
        "fingerprint": fingerprint,
        "chars": len(text),
    }


def parse_ratios(spec: str) -> Tuple[float, float, float]:
    """``"0.8,0.1,0.1"`` → 三元组；和必须为 1（容差 0.01）。"""
    parts = [part.strip() for part in str(spec).split(",") if part.strip()]
    if len(parts) != 3:
        raise ValueError(f"切分比例要三段（train,dev,test），收到 {spec!r}")
    try:
        values = tuple(float(part) for part in parts)
    except ValueError as exc:
        raise ValueError(f"切分比例必须是数字：{spec!r}") from exc
    if any(value < 0 for value in values):
        raise ValueError(f"切分比例不能为负：{spec!r}")
    if abs(sum(values) - 1.0) > 0.01:
        raise ValueError(f"切分比例之和应为 1，收到 {sum(values):.3f}")
    return values  # type: ignore[return-value]


def stratified_split(
    records: Sequence[Dict[str, Any]],
    *,
    ratios: Tuple[float, float, float] = (0.8, 0.1, 0.1),
    seed: int = 0,
) -> Dict[str, List[Dict[str, Any]]]:
    """按标签分层切分；同一 ``seed`` 下结果可复现。

    小类保护：样本 ≥3 条时，尽量让 dev / test 各留一条 —— 否则某个类只在训练集里，
    验证集上等于没测。样本 <3 条时只能全给训练集，并在报告里点名。
    """
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for record in records:
        groups.setdefault(record["label"], []).append(record)
    rnd = random.Random(seed)
    splits: Dict[str, List[Dict[str, Any]]] = {name: [] for name in SPLIT_NAMES}
    for label in sorted(groups):
        rows = list(groups[label])
        rnd.shuffle(rows)
        total = len(rows)
        counts = [int(total * ratio) for ratio in ratios]
        counts[0] += total - sum(counts)  # 余数给训练集
        if total >= 3:
            for index in (1, 2):
                if counts[index] == 0:
                    counts[index] = 1
                    counts[0] -= 1
        cursor = 0
        for name, count in zip(SPLIT_NAMES, counts):
            splits[name].extend(rows[cursor : cursor + count])
            cursor += count
    return splits


def label_counts(records: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for record in records:
        counts[record["label"]] = counts.get(record["label"], 0) + 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def write_dataset(
    directory: Path,
    records: Sequence[Dict[str, Any]],
    splits: Dict[str, List[Dict[str, Any]]],
    *,
    formats: str = "both",
) -> Dict[str, Any]:
    """落盘：``dataset.jsonl`` ± ``class.txt/train.txt/dev.txt/test.txt``。"""
    directory = Path(directory).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    written: List[str] = []
    labels: List[str] = []
    if formats in {"jsonl", "both"}:
        path = directory / "dataset.jsonl"
        with path.open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        written.append(str(path))
    if formats in {"tsv", "both"}:
        # 标签按名称排序固定编号，class.txt 与三个 tsv 必须来自同一份顺序
        labels = sorted({record["label"] for record in records})
        index = {label: position for position, label in enumerate(labels)}
        (directory / "class.txt").write_text("\n".join(labels) + "\n", encoding="utf-8")
        written.append(str(directory / "class.txt"))
        for name in SPLIT_NAMES:
            path = directory / f"{name}.txt"
            with path.open("w", encoding="utf-8") as handle:
                for record in splits[name]:
                    text = record["text"].replace("\t", " ").replace("\n", " ")
                    handle.write(f"{text}\t{index[record['label']]}\n")
            written.append(str(path))
    return {"directory": str(directory), "files": written, "label_index": labels}


def summarize(
    records: Sequence[Dict[str, Any]],
    splits: Dict[str, List[Dict[str, Any]]],
    *,
    directory: str,
) -> List[str]:
    """人能读的导出报告：分布、切分、两类风险提示。"""
    counts = label_counts(records)
    lines = [f"训练集: {len(records)} 条 → {directory}"]
    lines.append("  标签: " + " / ".join(f"{label} {count}" for label, count in counts.items()))
    unique = len({record["id"] for record in records})
    if unique < len(records):
        lines.append(
            f"  注意: {len(records) - unique} 条重复正文（同 id）—— 训练前建议 --unique 或按 id 去重"
        )
    if counts:
        top, bottom = max(counts.values()), min(counts.values())
        ratio = top / bottom if bottom else float("inf")
        lines.append(f"  切分: train {len(splits['train'])} / dev {len(splits['dev'])} / test {len(splits['test'])}（按标签分层）")
        if ratio >= 3:
            lines.append(f"  注意: 类别不平衡 {ratio:.1f}×（最多 {top} / 最少 {bottom}）—— 过采样或按类限额后再训")
        small = [f"{label}({count})" for label, count in counts.items() if count < 20]
        if small:
            lines.append(f"  注意: 这些类不足 20 条，分类器大概率学不动：{'、'.join(small)}")
    return lines


# --------------------------------------------------------------------------- #
# 对比导出：人写 vs 机器生成
#
# 为什么需要它：write 的规则审校只有 WARN，没有 ERROR（实测 593 个文件、
# 237 万字、0 error、1156 warn），拿它当「质量标签」学到的只会是「别用破折号」。
# 「这句话是人写的还是模板拼的」却是**有真值、可平衡、可复现**的标签，
# 而且正好量化最担心的事：模板指纹有多好认。
#
# 两条公平性纪律（来自检测器研究）：
# 1. **配长**：机器句和人写句按长度分桶 1:1 配对。不配长，分类器会靠长度作弊；
# 2. **分组切分**：人写按文件、机器按模板分组，同一组不跨 train/dev/test。
#    否则同一章的句子/同一个模板同时出现在训练和测试里，准确率是虚的。
# --------------------------------------------------------------------------- #
LENGTH_BUCKETS = ((0, 24), (24, 32), (32, 40), (40, 52), (52, 72), (72, 10 ** 6))


def length_bucket(text: str) -> int:
    size = len(text)
    for index, (low, high) in enumerate(LENGTH_BUCKETS):
        if low <= size < high:
            return index
    return len(LENGTH_BUCKETS) - 1


def match_human(
    machine_texts: Sequence[str],
    human_rows: Sequence[Dict[str, Any]],
    *,
    seed: int = 0,
) -> List[Tuple[int, Dict[str, Any]]]:
    """给机器文本配**同长度桶**的人写句子，返回 ``(机器下标, 人写行)``。

    **不做「退到最近桶」**：退桶会让两类长度重新错开，配长就白做了。
    桶里没人写句子就跳过这条机器样本 —— 宁可少几条，也不要长度作弊。
    """
    buckets: Dict[int, List[Dict[str, Any]]] = {index: [] for index in range(len(LENGTH_BUCKETS))}
    for row in human_rows:
        buckets[length_bucket(row["text"])].append(dict(row))
    rnd = random.Random(seed)
    for rows in buckets.values():
        rnd.shuffle(rows)
    cursor = {index: 0 for index in buckets}
    pairs: List[Tuple[int, Dict[str, Any]]] = []
    for index, text in enumerate(machine_texts):
        bucket = length_bucket(text)
        if cursor[bucket] < len(buckets[bucket]):
            pairs.append((index, buckets[bucket][cursor[bucket]]))
            cursor[bucket] += 1
    return pairs


def group_split(
    records: Sequence[Dict[str, Any]],
    *,
    ratios: Tuple[float, float, float] = (0.8, 0.1, 0.1),
    seed: int = 0,
) -> Dict[str, List[Dict[str, Any]]]:
    """按 ``group`` 切分（人写=文件，机器=模板），同组只进一个集合。

    在每个标签内部独立分配，保证 train/dev/test 都有人写与机器两类；
    组按大小降序贪心填缺口，避免大文件把 dev/test 撑爆。
    """
    splits: Dict[str, List[Dict[str, Any]]] = {name: [] for name in SPLIT_NAMES}
    by_label: Dict[str, List[Dict[str, Any]]] = {}
    for record in records:
        by_label.setdefault(record["label"], []).append(record)
    rnd = random.Random(seed)
    for label in sorted(by_label):
        groups: Dict[str, List[Dict[str, Any]]] = {}
        for record in by_label[label]:
            groups.setdefault(record.get("group") or record["id"], []).append(record)
        keys = sorted(groups)
        rnd.shuffle(keys)
        keys.sort(key=lambda key: -len(groups[key]))
        totals = [len(by_label[label]) * ratio for ratio in ratios]
        current = [0.0, 0.0, 0.0]
        for key in keys:
            index = max(range(3), key=lambda position: (totals[position] - current[position], -position))
            splits[SPLIT_NAMES[index]].extend(groups[key])
            current[index] += len(groups[key])
    return splits


def _length_summary(rows: Sequence[Dict[str, Any]]) -> str:
    lengths = sorted(len(row["text"]) for row in rows)
    if not lengths:
        return "—"
    mean = sum(lengths) / len(lengths)
    return f"{lengths[0]}–{lengths[-1]}（均 {mean:.1f}）"


def summarize_contrast(
    records: Sequence[Dict[str, Any]],
    splits: Dict[str, List[Dict[str, Any]]],
    *,
    directory: str,
) -> List[str]:
    """对比集报告：两类条数、长度是否配平、分组数、切分后的两类占比。"""
    rows = {label: [row for row in records if row["label"] == label] for label in ("human", "machine")}
    lines = [
        f"对比集: {len(records)} 条（human {len(rows['human'])} / machine {len(rows['machine'])}）→ {directory}"
    ]
    lines.append(f"  长度: human {_length_summary(rows['human'])} / machine {_length_summary(rows['machine'])}")
    human_groups = len({row.get("group") for row in rows["human"]})
    machine_groups = len({row.get("group") for row in rows["machine"]})
    lines.append(f"  分组: human {human_groups} 个文件 / machine {machine_groups} 个模板")
    counts = [
        f"{name} {len(splits[name])}"
        f"（human {sum(1 for row in splits[name] if row['label'] == 'human')}"
        f" / machine {sum(1 for row in splits[name] if row['label'] == 'machine')}）"
        for name in SPLIT_NAMES
    ]
    lines.append("  切分: " + " / ".join(counts) + "（按组切分，同组不跨集）")
    unique = len({row["id"] for row in records})
    if unique < len(records):
        lines.append(f"  注意: {len(records) - unique} 条重复正文（同 id）—— 建议加 --unique")
    means = {}
    for label, group in rows.items():
        lengths = [len(row["text"]) for row in group]
        means[label] = sum(lengths) / len(lengths) if lengths else 0.0
    if means["human"] and means["machine"]:
        gap = abs(means["human"] - means["machine"]) / max(means["human"], means["machine"])
        if gap > 0.2:
            lines.append(f"  注意: 两类平均长度差 {gap:.0%}，模型可能靠长度作弊，先看长度分层准确率")
    return lines
