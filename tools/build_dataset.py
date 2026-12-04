"""构建版本化数据 artifact：data/train.jsonl + data/manifest.json。

生产（write/paixu）与消费（peasy 训练）只通过该 artifact 交接。
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MACHINE = ROOT / "output" / "dacao-gen.txt"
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
            if 20 <= len(sentence) <= 120 and not sentence.startswith(("#", "|", "**")):
                out.append(sentence)
    return out


def split_of(text: str) -> str:
    bucket = int(hashlib.sha256(text.encode()).hexdigest()[:8], 16) % 100
    return "train" if bucket < 70 else "val" if bucket < 85 else "test"


def main() -> int:
    human = []
    for path in (ROOT / "packages" / "write").rglob("*.md"):
        if "正文" in path.parts:
            human.extend(lines(path))
    machine = lines(MACHINE) if MACHINE.is_file() else []
    random.Random(0).shuffle(human)
    human = human[:300]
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
        add(degrade(text), "bad", "degraded")
    for text in machine[: max(1, len(human) // 3)]:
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
