"""构建版本化数据 artifact：data/train.jsonl + data/manifest.json。

生产（write/paixu）与消费（peasy 训练）只通过该 artifact 交接。
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import time
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from textfilters import acceptable  # noqa: E402

# 目标规模（E1 扩标注）：good 600 / 真实生成 bad 300 / 构造退化 bad 300。
# 依据：公开基准（DetectRL-ZH 32k、MIRAGE 10 万对）说明这类任务的数据量级远大于
# 我们的 698 条；而 FineWeb-Edu 的经验是「标注量是瓶颈，不是网络结构」。
# 可用环境变量覆盖，便于做「纯真实差异」对照实验：
#   GOOD_TARGET=300 DEGRADED_TARGET=0 GENERATED_TARGET=300 python tools/build_dataset.py
GOOD_TARGET = int(os.environ.get("GOOD_TARGET", "600"))
GENERATED_TARGET = int(os.environ.get("GENERATED_TARGET", "300"))
DEGRADED_TARGET = int(os.environ.get("DEGRADED_TARGET", "300"))
# 机器文本优先用批量生成产物（一次 `-n 500` 生成，0.5 s），旧文件只作兜底。
# 旧文件 300 行里能用的只有 247 条，且与 early 构造退化来自同一批文本。
MACHINE = ROOT / "output" / "gen-large" / "products-20261205.jsonl"
MACHINE_FALLBACK = ROOT / "output" / "dacao-gen.txt"
GOLD = ROOT / "eval" / "gold.jsonl"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _grams(text: str, n: int = 8) -> set[str]:
    """8-gram 集合（去空白、小写）——与 eval_frozen_v1 污染检查同口径。"""
    s = "".join(str(text).split()).lower()
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def degrade(text: str) -> str:
    parts = [p for p in re.split(r"(?<=[。！？])", text) if p.strip()]
    random.Random(len(text)).shuffle(parts)
    merged = "".join(parts).replace("，", "").replace("。", "，")
    return (merged + merged[-12:])[:160]


def lines(path: Path):
    out = []
    for raw in path.read_text("utf-8-sig", errors="ignore").splitlines():
        for sentence in re.split(r"(?<=[。！？])", raw.strip()):
            sentence = sentence.strip()
            if 20 <= len(sentence) <= 120 and not sentence.startswith(("#", "|", "**")) and acceptable(sentence):
                out.append(sentence)
    return out


def split_of(text: str) -> str:
    bucket = int(hashlib.sha256(text.encode()).hexdigest()[:8], 16) % 100
    return "train" if bucket < 70 else "val" if bucket < 85 else "test"


def main() -> int:
    # 按书名分层：每本配额与其可抽句数成正比，避免某一本独占训练集
    pools: dict[str, list[str]] = {}
    for path in (ROOT / "packages" / "write").rglob("*.md"):
        if "正文" in path.parts:
            book = path.parent.parent.name or path.parent.name
            found = lines(path)
            if found:
                pools.setdefault(book, []).extend(found)

    rng = random.Random(0)
    for items in pools.values():
        rng.shuffle(items)
    total = sum(len(items) for items in pools.values())
    pool: list[str] = []
    need = GOOD_TARGET + DEGRADED_TARGET
    for book in sorted(pools):
        quota = max(20, round(need * len(pools[book]) / total))
        pool.extend(pools[book][:quota])
    rng.shuffle(pool)
    pool = pool[:need]
    human = pool[:GOOD_TARGET]
    # 退化源必须与 good **不重叠**：同一句话既有原文（good）又有去标点版（bad），
    # 模型会学「有没有标点」这条捷径，而真实机器文本并不长这样。
    degraded_src = pool[GOOD_TARGET:GOOD_TARGET + DEGRADED_TARGET]

    machine_source = MACHINE if MACHINE.is_file() else MACHINE_FALLBACK
    machine = lines(machine_source) if machine_source.is_file() else []
    rng.shuffle(machine)
    machine = machine[:GENERATED_TARGET]
    rows, seen = [], set()
    gold_hashes = {digest(json.loads(line)["text"]) for line in GOLD.read_text("utf-8").splitlines() if line.strip()} if GOLD.is_file() else set()
    # P0-2（2026-12-06）：与冻结 eval 做 8-gram 污染检查（阈值 0，命中即剔除并记账）。
    # 口径来自生产去重实践：n-gram 污染门禁须独立于普通去重，保护评测可信度。
    frozen = ROOT / "eval" / "eval_frozen_v1.jsonl"
    frozen_grams, frozen_hashes = set(), set()
    if frozen.is_file():
        for line in frozen.read_text("utf-8").splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            text = str(item.get("text", ""))
            frozen_hashes.add(digest(text))
            frozen_grams |= _grams(text)
    drop_log = []

    def add(text, label, source):
        key = digest(text)
        if key in seen or key in gold_hashes:
            return
        if key in frozen_hashes:
            drop_log.append({"sha256": key, "reason": "exact_leak_from_eval_frozen_v1", "source": source})
            return
        hit = _grams(text) & frozen_grams
        if hit:
            drop_log.append({"sha256": key, "reason": f"8gram_overlap({len(hit)})", "source": source})
            return
        seen.add(key)
        rows.append({
            "text": text,
            "label": label,
            "source": source,
            "split": split_of(text),
            "sha256": key,
            # P0-2 lineage 强制字段：谁生的 / 哪版 / 过了哪版过滤
            "lineage": {
                "seed_id": f"{source}:{key[:12]}",
                "gen_model": "human" if source in ("human", "degraded") else source,
                "gen_version": "build_dataset-2026-12-06",
                "filter_verdicts": [f"source={source}", "gold_overlap=0", "frozen_eval_overlap=0"],
            },
        })

    for text in human:
        add(text, "good", "human")
    # 退化样本只覆盖一部分 good：一一对应会让模型学到「去标点/重复 = 坏」这条捷径，
    # 而真实机器文本并不长这样（实测金标上 system_accuracy 0.906 → 0.640 就是这个原因）。
    for text in degraded_src:
        add(degrade(text), "bad", "degraded")
    for text in machine:
        add(text, "bad", "machine")
    feedback = ROOT / "output" / "labels" / "quality.jsonl"
    if feedback.is_file():
        for line in feedback.read_text("utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                add(item["text"], item.get("label", "good"), "feedback")
    random.Random(2).shuffle(rows)
    target = ROOT / "data" / "train.jsonl"
    target.parent.mkdir(exist_ok=True)

    counts = {split: sum(row["split"] == split for row in rows) for split in ("train", "val", "test")}
    sources = {source: sum(row["source"] == source for row in rows)
               for source in ("human", "degraded", "machine", "feedback")}
    total = max(1, len(rows))
    synthetic = sources.get("machine", 0) + sources.get("degraded", 0)
    synthetic_ratio = round(synthetic / total, 4)

    # ---- 回流口径（2026-12-06 复核 2.2）----
    # feedback（人审回流）只进 real 侧，且有独立上限 30%：
    #   * 不占 synthetic 配额 → 飞轮回流使分母变大、synthetic 比例下降，不会第一轮就撞 50% 门；
    #   * 独立上限防「回流淹没原始人类数据」；
    #   * synthetic 的绝对数由 GENERATED_TARGET/DEGRADED_TARGET 固定，不随回流扩张。
    real = sources.get("human", 0) + sources.get("feedback", 0)
    feedback_ratio = round(sources.get("feedback", 0) / total, 4)
    FEEDBACK_CAP = 0.30

    # ---- 绝对数硬断言（复核 2.3）----
    # 事故根因是 human 池为空而比例门仍可通过；比例门挡不住源缺失，必须校验绝对数。
    abs_errors = []
    if sources.get("human", 0) <= 0:
        abs_errors.append("human 池为空（packages/write/正文 是否已 `git submodule update --init`？）")
    if sources.get("human", 0) < GOOD_TARGET * 0.5:
        abs_errors.append(f"human={sources.get('human', 0)} 低于目标 {GOOD_TARGET} 的一半")
    if synthetic < (GENERATED_TARGET + DEGRADED_TARGET) * 0.5:
        abs_errors.append(f"synthetic={synthetic} 低于目标 {GENERATED_TARGET + DEGRADED_TARGET} 的一半")
    if len(rows) < (GOOD_TARGET + GENERATED_TARGET + DEGRADED_TARGET) * 0.5:
        abs_errors.append(f"总行数 {len(rows)} 低于目标规模的一半")
    if abs_errors:
        # 写盘前失败：不覆盖既有数据集（2026-12-06 事故教训）
        raise SystemExit("P0-2 绝对数门禁失败（未写盘）：\n  - " + "\n  - ".join(abs_errors))

    manifest = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "counts": counts,
                "sha256": hashlib.sha256(
                    "\n".join(json.dumps(row, ensure_ascii=False) for row in rows).encode("utf-8")
                ).hexdigest()[:16],
                "sources": sources,
                "lineage": {
                    "required_fields": ["seed_id", "gen_model", "gen_version", "filter_verdicts"],
                    "complete": all(all(k in row.get("lineage", {}) for k in
                                        ("seed_id", "gen_model", "gen_version", "filter_verdicts"))
                                    for row in rows),
                    "dropped_by_frozen_eval": drop_log,
                },
                "mix": {
                    "real": real,
                    "synthetic": synthetic,
                    "synthetic_ratio": synthetic_ratio,
                    "cap": 0.5,
                    "within_cap": synthetic_ratio <= 0.5,
                    "feedback": sources.get("feedback", 0),
                    "feedback_ratio": feedback_ratio,
                    "feedback_cap": FEEDBACK_CAP,
                    "feedback_within_cap": feedback_ratio <= FEEDBACK_CAP,
                    "policy": "回流(feedback)只计 real 侧且有 30% 独立上限；不占 synthetic 配额；"
                              "synthetic 绝对数由 GENERATED_TARGET/DEGRADED_TARGET 固定",
                    "absolute_targets": {"good": GOOD_TARGET, "generated": GENERATED_TARGET,
                                         "degraded": DEGRADED_TARGET},
                }}
    if not manifest["lineage"]["complete"]:
        raise SystemExit("P0-2 违规（未写盘）：存在缺 lineage 字段的样本")
    if not manifest["mix"]["within_cap"]:
        raise SystemExit(f"P0-2 违规（未写盘）：合成占比 {synthetic_ratio:.1%} 超过上限 50%")
    if not manifest["mix"]["feedback_within_cap"]:
        raise SystemExit(f"P0-2 违规（未写盘）：回流占比 {feedback_ratio:.1%} 超过上限 30%")

    # 全部门禁通过后才落盘
    target.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf-8")
    (ROOT / "data" / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    # 写完立刻校验：数据集是所有下游指标的源头，坏一行会让整个评测失真。
    import sys as _sys

    if str(ROOT) not in _sys.path:
        _sys.path.insert(0, str(ROOT))
    from contracts import guard, guard_file

    guard("dataset-manifest", manifest)
    problems = guard_file("dataset", str(target))
    print(json.dumps(manifest, ensure_ascii=False))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
