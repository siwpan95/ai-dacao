#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按类别拆解金标错误，找出模型真正弱在哪。

    python tools/diagnose_gold_errors.py --gold eval/gold.v2.jsonl
"""
from __future__ import annotations

import argparse
import collections
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))                      # 为了 `import app.paths`
sys.path.insert(0, str(ROOT / "packages" / "paixu"))


def load_quality(peasy_src: str | None):
    """加载方式与 eval_quality_gold.py 保持一致。

    第一版用 `from_config({"model_dir": ...})` 失败 —— facade 不认这个键，
    退回默认的 `.peasy/models/quality` 然后报 NoModelError。
    照抄评审脚本的做法：显式传 model_dir + tokenizer_spec。
    """
    if peasy_src:
        sys.path.insert(0, peasy_src)
    from app.paths import quality_model_dir  # type: ignore[import-not-found]
    from easy_ai.packs.quality.model_store import load_meta
    from easy_ai.quality.facade import QualityService

    model_dir = quality_model_dir(ROOT)
    meta = load_meta(model_dir) or {}
    return QualityService(model_dir=str(model_dir),
                          tokenizer_spec=meta.get("tokenizer") or {"kind": "char"})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gold", default=str(ROOT / "eval" / "gold.v2.jsonl"))
    parser.add_argument("--peasy-src", default=None)
    parser.add_argument("--show", type=int, default=6)
    args = parser.parse_args()

    service = load_quality(args.peasy_src)
    rows = [json.loads(l) for l in pathlib.Path(args.gold).read_text(encoding="utf-8").splitlines() if l.strip()]

    by_category: dict[str, list[tuple[bool, dict]]] = collections.defaultdict(list)
    for row in rows:
        meta = row.get("meta") or {}
        category = meta.get("kind") or row.get("source") or "unknown"
        # classify 返回 dict（契约 result=("label","confidence","model_version")），不是 tuple
        out = service.classify(row["text"])
        pred, conf = out["label"], out["confidence"]
        ok = pred == row["label"]
        by_category[category].append((ok, {"label": row["label"], "pred": pred,
                                           "conf": conf, "text": row["text"],
                                           "id": row.get("id", "")}))

    print(f"{'类别':<22}{'总数':>6}{'正确':>6}{'准确率':>8}")
    print("-" * 44)
    total = correct = 0
    for category in sorted(by_category, key=lambda c: -len(by_category[c])):
        items = by_category[category]
        good = sum(1 for ok, _ in items if ok)
        total += len(items)
        correct += good
        print(f"{category:<22}{len(items):>6}{good:>6}{good / len(items):>8.1%}")
    print("-" * 44)
    print(f"{'合计':<22}{total:>6}{correct:>6}{correct / total:>8.1%}")

    # 混淆：哪类错误最多
    print("\n错分方向：")
    confusions: collections.Counter = collections.Counter()
    for items in by_category.values():
        for ok, item in items:
            if not ok:
                confusions[(item["label"], item["pred"])] += 1
    for (truth, pred), count in confusions.most_common():
        print(f"  真 {truth} → 判 {pred}: {count} 条")

    # 典型错误样本
    print(f"\n前 {args.show} 条错分样本：")
    shown = 0
    for category, items in by_category.items():
        for ok, item in items:
            if ok or shown >= args.show:
                continue
            shown += 1
            print(f"  [{category}] 真 {item['label']} 判 {item['pred']}（置信 {item['conf']:.2f}）")
            print(f"    {item['text'][:70]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
