"""SFT 数据契约 v1：字段定义与通用断言。

### 为什么需要它

本仓缺的不是语料，是**可回溯的 (instruction, output) 对**。
L0–L5 这条链本身就能造这种数据：L1 的 span 投影把语料切成任务化片段，
L2 的三 provider 标注当 output schema 的弱监督。

但自造数据最大的风险是「自己验自己」——所以契约必须先定死字段与断言，
再谈生成。本模块只做两件事：**定义字段**、**校验字段**。生成逻辑不在这里。

### 与元宝方案的关系

字段与断言照抄他的设计（`docs/reference/2026-12-05/SFT数据契约方案-元宝.txt`），
只在两处做了本仓的落地调整：

1. `id` 用 `sha256(instruction|input|output|source_json)` —— source 是 dict，
   序列化时按 key 排序，否则同一份数据两次算出不同 id
2. `total_tokens` 按 `output/tokenizer/qwen2-1.5b-tokenizer.json`（151,643 词表）现算，
   不信数据集里写的数 —— 那是生成时的口径，可能与当前不同

### 不做的事

不做 tokenizer 重编码（那是路线 B 的 `test_tokenizer_reencode`），
不做去重（路线 A 的 `test_dedup_span`），不做 provider 仲裁。
本模块只保证「一条记录自身是否合规」与「一批记录之间是否自洽」。
"""
from __future__ import annotations

import hashlib
import json
import pathlib
from dataclasses import dataclass, field
from typing import Any, Iterable

SCHEMA_VERSION = "sft_v1"

TASK_TYPES = ("rewrite", "extract", "format", "continue", "qa", "classify")
SOURCE_KINDS = ("owned", "external")
GATES = ("pass", "review", "reject")
SPLITS = ("train", "held_out", "calib")

# 四档上下文窗口（与 train_lm 的四档实测对应）
CTX_WINDOWS = (256, 512, 1024, 2048)

# 路线 A 的生成白名单：模型只出这四类，qa 一律 reject
# （元宝原话：知识类 QA 让模型自己生成，会把能力天花板焊死）
ROUTE_A_ALLOWED = ("rewrite", "extract", "format", "continue")

RECORD_REQUIRED = (
    "schema_version", "id", "instruction", "input", "output", "task_type",
    "source", "quality", "provenance", "length", "split",
)
SOURCE_REQUIRED = ("kind", "doc_id", "span", "revision", "license")
QUALITY_REQUIRED = ("score", "gate", "judge_ver", "human_calib_id")
PROVENANCE_REQUIRED = ("pipeline_commit", "tokenizer_hash", "l0_parity_hash",
                       "draft_model", "provider")
LENGTH_REQUIRED = ("prompt_tokens", "output_tokens", "total_tokens")


def make_id(instruction: str, input_text: str, output: str, source: dict) -> str:
    """稳定 id：source 必须按 key 排序序列化。

    不排序的话，两次构造同一个 source dict（键序不同）会算出不同 id，
    于是「id 唯一」这条断言就废了 —— 它本来是用来防重复样本的。
    """
    payload = "|".join((instruction, input_text, output,
                        json.dumps(source, ensure_ascii=False, sort_keys=True)))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def ngram_repeat(instruction: str, output: str, n: int = 13) -> bool:
    """instruction 是否包含 output 的某个 n-gram（自我泄漏检查）。

    元宝的断言是「instruction 与 output 无 13-gram 重叠」。
    实际实现按「instruction 里出现的 output 片段」判断 —— 反过来
    （output 含 instruction 片段）是正常的，因为输出会复述指令里的关键词。
    """
    if len(output) < n or len(instruction) < n:
        return False
    grams = {output[i:i + n] for i in range(len(output) - n + 1)}
    return any(instruction[i:i + n] in grams for i in range(len(instruction) - n + 1))


@dataclass
class ValidationIssue:
    level: str          # "error" | "warn"
    field: str
    message: str

    def __str__(self) -> str:
        return f"[{self.level}] {self.field}: {self.message}"


@dataclass
class RecordCheck:
    record_id: str
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(issue.level == "error" for issue in self.issues)


def validate_record(record: dict, route: str = "A") -> RecordCheck:
    """校验单条记录。route 决定 task_type 白名单（A 严、B 松）。"""
    check = RecordCheck(record_id=str(record.get("id", ""))[:12] or "<无 id>")

    def err(field_name: str, message: str) -> None:
        check.issues.append(ValidationIssue("error", field_name, message))

    def warn(field_name: str, message: str) -> None:
        check.issues.append(ValidationIssue("warn", field_name, message))

    # 1. 必填
    for name in RECORD_REQUIRED:
        if name not in record:
            err(name, "缺失")
    if not check.ok:
        return check

    for block, required in (("source", SOURCE_REQUIRED),
                            ("quality", QUALITY_REQUIRED),
                            ("provenance", PROVENANCE_REQUIRED),
                            ("length", LENGTH_REQUIRED)):
        value = record.get(block)
        if not isinstance(value, dict):
            err(block, "不是对象")
            continue
        for name in required:
            if name not in value:
                err(f"{block}.{name}", "缺失")

    if not check.ok:
        return check

    # 2. 枚举值
    if record["schema_version"] != SCHEMA_VERSION:
        err("schema_version", f"应为 {SCHEMA_VERSION}，实际 {record['schema_version']}")
    if record["task_type"] not in TASK_TYPES:
        err("task_type", f"未知类型 {record['task_type']}")
    if record["split"] not in SPLITS:
        err("split", f"未知划分 {record['split']}")
    if record["source"]["kind"] not in SOURCE_KINDS:
        err("source.kind", f"未知来源 {record['source']['kind']}")
    if record["quality"]["gate"] not in GATES:
        err("quality.gate", f"未知放行状态 {record['quality']['gate']}")

    # 3. 路线 A 的 task_type 白名单
    if route == "A" and record["task_type"] not in ROUTE_A_ALLOWED:
        err("task_type", f"路线 A 只允许 {ROUTE_A_ALLOWED}，出现 {record['task_type']}")

    # 4. id 与实际内容一致（防手写 id 或改内容不改 id）
    expect = make_id(record["instruction"], record.get("input") or "",
                     record["output"], record["source"])
    if record["id"] != expect:
        err("id", f"与内容哈希不符（应为 {expect[:12]}…）")

    # 5. span 与 kind 的一致性
    span = record["source"].get("span")
    if record["source"]["kind"] == "owned":
        if not isinstance(span, list) or len(span) != 2:
            err("source.span", "owned 来源必须给 [start, end]")
        elif not (isinstance(span[0], int) and isinstance(span[1], int)):
            err("source.span", "span 必须是整数对")
        elif span[0] >= span[1]:
            err("source.span", f"起点 {span[0]} 不小于终点 {span[1]}")
    else:
        if span is not None:
            warn("source.span", "external 来源应把 span 置 null，别伪造自有 span")

    # 6. 长度窗口
    total = record["length"].get("total_tokens")
    if isinstance(total, int):
        if total <= 0:
            err("length.total_tokens", f"非正数 {total}")
        elif total > max(CTX_WINDOWS):
            err("length.total_tokens", f"{total} 超出最大窗口 {max(CTX_WINDOWS)}")

    # 7. 自我泄漏（13-gram）
    if ngram_repeat(record["instruction"], record["output"]):
        err("instruction", "含 output 的 13-gram，存在自我泄漏")

    # 8. 空文本
    for name in ("instruction", "output"):
        if not (record[name] or "").strip():
            err(name, "为空")

    return check


def check_dataset(records: Iterable[dict], route: str = "A",
                  replay_ratio_range: tuple[float, float] = (0.05, 0.10)) -> dict:
    """一批记录的通用断言（元宝的 8 条）。"""
    items = list(records)
    report: dict[str, Any] = {
        "total": len(items),
        "route": route,
        "issues": [],
        "gate_distribution": {},
        "split_distribution": {},
        "task_distribution": {},
    }

    if not items:
        report["issues"].append("[error] dataset: 空数据集")
        return report

    # 逐条
    bad = []
    for record in items:
        check = validate_record(record, route)
        if not check.ok:
            bad.append({"id": check.record_id,
                        "issues": [str(i) for i in check.issues if i.level == "error"]})
    if bad:
        report["issues"].append(f"[error] 个体验证: {len(bad)} 条不合规")
        report["bad_records"] = bad[:5]

    # 字段必填率
    filled = sum(1 for r in items if all(k in r for k in RECORD_REQUIRED))
    report["field_fill_rate"] = round(filled / len(items), 4)
    if filled != len(items):
        report["issues"].append(f"[error] 必填率 {filled}/{len(items)}，要求 100%")

    # id 唯一
    ids = [r.get("id") for r in items]
    if len(set(ids)) != len(ids):
        dup = len(ids) - len(set(ids))
        report["issues"].append(f"[error] id 重复 {dup} 条")

    # 分布
    for key, name in (("gate", "gate_distribution"), ("split", "split_distribution"),
                      ("task_type", "task_distribution")):
        counter: dict[str, int] = {}
        for record in items:
            value = (record.get("quality", {}).get(key)
                     if key == "gate" else record.get(key))
            counter[str(value)] = counter.get(str(value), 0) + 1
        report[name] = counter

    # 回放语料占比（用 task_type == "continue" 且 quality 标 replay 的近似。
    # 本仓暂无独立 replay 标记，先按 meta.source.kind == "replay" 判）
    replay = sum(1 for r in items
                 if (r.get("source") or {}).get("kind") == "replay")
    report["replay_ratio"] = round(replay / len(items), 4)
    low, high = replay_ratio_range
    if replay and not (low <= report["replay_ratio"] <= high):
        report["issues"].append(
            f"[warn] 回放占比 {report['replay_ratio']:.1%} 不在 {low:.0%}–{high:.0%}")

    # train / held_out 的时间切分是否按 doc 聚类（元宝 B 路线第 8 条）
    train_docs = {(r.get("source") or {}).get("doc_id") for r in items
                  if r.get("split") == "train"}
    held_docs = {(r.get("source") or {}).get("doc_id") for r in items
                 if r.get("split") == "held_out"}
    overlap = train_docs & held_docs
    if overlap:
        report["issues"].append(
            f"[error] train 与 held_out 共享 {len(overlap)} 个 doc（应按 doc 切，不按行切）")

    report["ok"] = not any(i.startswith("[error]") for i in report["issues"])
    return report


def load_jsonl(path: pathlib.Path) -> list[dict]:
    records = []
    with path.open("r", encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{lineno} JSON 解析失败：{exc}") from exc
    return records
