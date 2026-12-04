#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自动评审：规则硬门 + 模型置信度 + 弃权（park），替代无人可做的人审。

    python tools/auto_review.py --archive <dir> --model model.json \
        --ledger auto-ledger.jsonl --parked parked.jsonl

三路：
  +  accept  硬门全过，且模型判 human 且置信度/边际达阈值
  -  reject  硬门失败（长度/重复/禁用词/空文本）
  ?  park    模型不确定或判 machine —— 不阻塞，不进入训练
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import yaml

from paixu.textgen.train import uncertainty_rows

HERE = Path(__file__).resolve().parent.parent


def load_archive(directory: Path) -> List[Dict[str, Any]]:
    rows = []
    for path in sorted(directory.glob("*.jsonl")):
        for line in path.read_text("utf-8-sig").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return rows


def hard_gate(text: str, banned: List[str]) -> str:
    if not text.strip():
        return "empty"
    if not (12 <= len(text) <= 160):
        return f"length={len(text)}"
    if banned and any(word in text for word in banned):
        return "banned"
    counts = Counter(text)
    if counts and counts.most_common(1)[0][1] / len(text) > 0.18:
        return "repetition"
    return ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--ledger", required=True)
    parser.add_argument("--parked", required=True)
    parser.add_argument("--profile", default=None)
    parser.add_argument("--policy", default=None)
    parser.add_argument("--min-confidence", type=float, default=0.75)
    parser.add_argument("--min-margin", type=float, default=0.10)
    args = parser.parse_args()

    rows = load_archive(Path(args.archive).expanduser())
    texts = [row.get("text", "") for row in rows]
    predictions = uncertainty_rows(Path(args.model).expanduser(), texts)

    if args.policy:
        policy = json.loads(Path(args.policy).expanduser().read_text("utf-8"))
        args.min_confidence = policy.get("min_confidence", args.min_confidence)
        args.min_margin = policy.get("min_margin", args.min_margin)

    banned: List[str] = []
    if args.profile:
        profile = yaml.safe_load(Path(args.profile).expanduser().read_text("utf-8")) or {}
        banned = [str(word) for word in (profile.get("banned") or profile.get("banned_words") or [])]

    ledger = Path(args.ledger).expanduser()
    parked = Path(args.parked).expanduser()
    stats = Counter()
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a", encoding="utf-8") as ledger_handle, parked.open("a", encoding="utf-8") as parked_handle:
        for row, prediction in zip(rows, predictions):
            text = row.get("text", "")
            reason = hard_gate(text, banned)
            label = prediction["label"]
            confidence = prediction["confidence"]
            margin = prediction.get("margin", 0.0)
            if reason:
                mark, decision = "-", "reject"
            elif label == "machine" and confidence >= args.min_confidence:
                mark, decision = "-", "reject"
                reason = f"ai-like conf={confidence}"
            elif label == "human" and confidence >= args.min_confidence and margin >= args.min_margin:
                mark, decision = "+", "accept"
            else:
                mark, decision = "?", "park"
                reason = f"label={label} conf={confidence} margin={margin}"
            stats[decision] += 1
            record = {
                "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "id": row.get("id", ""),
                "mark": mark,
                "text": text,
                "template": row.get("template", ""),
                "slots": row.get("slots", {}),
                "auto": True,
                "reason": reason,
            }
            if decision == "park":
                parked_handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            else:
                ledger_handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    total = sum(stats.values()) or 1
    summary = {
        "total": total,
        "accept": stats["accept"],
        "reject": stats["reject"],
        "park": stats["park"],
        "coverage": round((stats["accept"] + stats["reject"]) / total, 3),
        "accept_rate": round(stats["accept"] / total, 3),
        "policy": {"min_confidence": args.min_confidence, "min_margin": args.min_margin},
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
