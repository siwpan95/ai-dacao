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

    def add(text, label, source):
        key = digest(text)
        if key in seen or key in gold_hashes:
            return
        seen.add(key)
        rows.append({"text": text, "label": label, "source": source, "split": split_of(text), "sha256": key})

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
    target.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf-8")
    counts = {split: sum(row["split"] == split for row in rows) for split in ("train", "val", "test")}
    manifest = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "counts": counts,
                "sha256": hashlib.sha256(target.read_bytes()).hexdigest()[:16],
                "sources": {source: sum(row["source"] == source for row in rows)
                            for source in ("human", "degraded", "machine", "feedback")}}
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
