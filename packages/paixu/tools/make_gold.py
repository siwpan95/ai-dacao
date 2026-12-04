#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""程序化金标：人写（来源 A）vs 机器（来源 B）→ 平衡训练/留出集。

    python tools/make_gold.py --human <人写目录> --machine <机器文本> --out <dir>

不逐条人工标注：标签由来源决定（provenance labeling），切分按来源分层。
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.calibrate import read_texts


def write_split(path: Path, rows: list[tuple[str, str]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for text, label in rows:
            handle.write(f"{text}\t{0 if label == 'human' else 1}\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--human", required=True)
    parser.add_argument("--machine", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    out = Path(args.out).expanduser()
    (out / "ds").mkdir(parents=True, exist_ok=True)
    (out / "human").mkdir(parents=True, exist_ok=True)
    (out / "machine").mkdir(parents=True, exist_ok=True)
    human = [t for t in read_texts(Path(args.human).expanduser()) if 20 <= len(t) <= 300]
    machine = [t for t in read_texts(Path(args.machine).expanduser()) if 20 <= len(t) <= 300]
    random.Random(args.seed).shuffle(human)
    random.Random(args.seed + 1).shuffle(machine)
    n = min(len(human), len(machine), args.limit)
    rows = [(t, "human") for t in human[:n]] + [(t, "machine") for t in machine[:n]]
    random.Random(args.seed + 2).shuffle(rows)

    train = rows[: int(n * 1.6)]
    dev = rows[int(n * 1.6) : int(n * 1.8)]
    test = rows[int(n * 1.8) :]
    write_split(out / "ds" / "train.txt", train)
    write_split(out / "ds" / "dev.txt", dev)
    write_split(out / "ds" / "test.txt", test)
    (out / "ds" / "class.txt").write_text("human\nmachine\n", encoding="utf-8")
    with (out / "ds" / "dataset.jsonl").open("w", encoding="utf-8") as handle:
        for text, label in rows:
            handle.write(json.dumps({"text": text, "label": label}, ensure_ascii=False) + "\n")
    for name, label in (("human", "human"), ("machine", "machine")):
        with (out / name / "test.jsonl").open("w", encoding="utf-8") as handle:
            for index, (text, _) in enumerate(row for row in test if row[1] == label):
                handle.write(json.dumps({"id": f"{name}{index}", "text": text}, ensure_ascii=False) + "\n")
    print(f"n={n} train={len(train)} dev={len(dev)} test={len(test)} → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
