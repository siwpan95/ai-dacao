#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阈值校准：用程序化金标（人写 vs 机器生成，来源分离）选 auto_review 阈值。

    python tools/calibrate.py --model model.json \
        --human ../write --machine output/gen \
        --target-precision 0.95 --out output/policy.json

目标不是最高准确率，是「在 precision ≥ 目标」下覆盖率最大（selective classification）。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from paixu.textgen.train import uncertainty_rows

SKIP = {".git", "node_modules", "通用模板包", "PKM", "tools", "docs", "零件库", "审校报告"}


def read_texts(path: Path) -> List[str]:
    if path.is_file():
        return [line.strip() for line in path.read_text("utf-8-sig", errors="ignore").splitlines() if 12 <= len(line.strip()) <= 120]
    texts: List[str] = []
    for file in list(path.rglob("*.md")) + list(path.rglob("*.jsonl")):
        if set(file.parts) & SKIP:
            continue
        if file.suffix == ".jsonl":
            for line in file.read_text("utf-8-sig", errors="ignore").splitlines():
                try:
                    text = json.loads(line).get("text", "")
                except json.JSONDecodeError:
                    continue
                if 12 <= len(text) <= 120:
                    texts.append(text)
            continue
        for line in file.read_text("utf-8-sig", errors="ignore").splitlines():
            line = line.strip()
            if 12 <= len(line) <= 120 and not any(mark in line for mark in ("|", "**", "#", "模板")):
                texts.append(line)
    return texts


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--human", required=True)
    parser.add_argument("--machine", required=True)
    parser.add_argument("--target-precision", type=float, default=0.95)
    parser.add_argument("--min-margin", type=float, default=0.10)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    rows: List[Tuple[str, str]] = []
    for text in read_texts(Path(args.human).expanduser()):
        rows.append((text, "human"))
    for text in read_texts(Path(args.machine).expanduser()):
        rows.append((text, "machine"))
    predictions = uncertainty_rows(Path(args.model).expanduser(), [text for text, _ in rows])

    sweep = []
    for step in range(50, 100):
        threshold = step / 100
        accepted = correct = 0
        for (text, gold), prediction in zip(rows, predictions):
            label = prediction["label"]
            confidence = prediction["confidence"]
            margin = prediction.get("margin", 0.0)
            if confidence < threshold or margin < args.min_margin:
                continue
            accepted += 1
            correct += int(label == gold)
        precision = correct / accepted if accepted else 0.0
        coverage = accepted / len(rows) if rows else 0.0
        sweep.append({"threshold": threshold, "precision": round(precision, 3), "coverage": round(coverage, 3)})

    feasible = [row for row in sweep if row["precision"] >= args.target_precision]
    best = max(feasible, key=lambda row: row["coverage"]) if feasible else None
    policy: Dict[str, Any] = {
        "target_precision": args.target_precision,
        "min_margin": args.min_margin,
        "min_confidence": best["threshold"] if best else 0.95,
        "calibration": {
            "samples": len(rows),
            "human": sum(1 for _, label in rows if label == "human"),
            "machine": sum(1 for _, label in rows if label == "machine"),
            "precision": best["precision"] if best else None,
            "coverage": best["coverage"] if best else 0.0,
        },
        "sweep": sweep[::10],
    }
    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(policy, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({key: policy[key] for key in ("min_confidence", "calibration")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
