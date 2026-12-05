"""生成训练数据清单（MANIFEST）：声明 real:synthetic 比例、长度分布、多样性与去重。

为什么必须有一份 manifest（docs/AI-DACAO-NORTH-STAR.md §四 N2/N3/N4）：
  1. **real:synthetic 比例不声明**，就无法防「递归训练崩塌」——模型代代只学自己
     的输出的众数，罕见但正确的知识被挤出。业界做法是保留真实数据底仓并给合成占比封顶。
  2. **多样性不度量**，就可能是在 50 个改写上训练，学到的是模板腔而不是语言。
  3. **长度分布不匹配**是端侧模型失败头号原因（生产输入 50–200 字，训练却是别的量级）。

本脚本只读，产出 `data/MANIFEST.json`（可入库，作为数据口径的事实源）。

real / synthetic 的判定口径：
  - **real**：source 属于人类产出或真实反馈（human / feedback）
  - **synthetic**：degraded（机器劣化）/ machine（机器生成）/ generated_* / constructed.*

用法：
    python tools/data_manifest.py
    python tools/data_manifest.py --json
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 主训练集（超集关系：aug ⊂ gen ⊂ train，所以默认只清点最全的那个，避免重复计数）
DEFAULT_DATASET = "data/quality/train_gen.clean.jsonl"
REFERENCE_CORPUS = "data/train.jsonl"     # 真实样本参照（算 n-gram 新颖度用）
REAL_SOURCES = {"human", "feedback"}
NGRAM = 8


def load(path: str) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def classify(source: str) -> str:
    return "real" if source in REAL_SOURCES else "synthetic"


def quantiles(vals: list[int]) -> dict:
    if not vals:
        return {}
    s = sorted(vals)
    q = lambda p: s[min(len(s) - 1, int(len(s) * p))]
    return {"min": s[0], "p25": q(.25), "median": q(.5), "p75": q(.75),
            "p90": q(.90), "max": s[-1], "mean": round(statistics.mean(s), 1)}


def grams(text: str, n: int = NGRAM) -> set[str]:
    s = "".join(text.split())
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=DEFAULT_DATASET)
    ap.add_argument("--reference", default=REFERENCE_CORPUS)
    ap.add_argument("--out", default="data/MANIFEST.json")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    path = os.path.join(ROOT, args.dataset)
    if not os.path.isfile(path):
        print(f"数据集不存在：{args.dataset}", file=sys.stderr)
        return 2
    rows = load(path)

    sources = collections.Counter(r.get("source", "?") for r in rows)
    kinds = collections.Counter(classify(r.get("source", "?")) for r in rows)
    total = len(rows)

    # 长度分布
    lens = [len(r.get("text", "")) for r in rows]
    len_by_kind = {
        k: quantiles([len(r.get("text", "")) for r in rows if classify(r.get("source", "?")) == k])
        for k in ("real", "synthetic")
    }

    # 去重（精确）与近似（8-gram 集合）
    hashes = [r.get("sha256") or hashlib.sha256(r.get("text", "").encode()).hexdigest()[:16] for r in rows]
    dup = len(hashes) - len(set(hashes))

    # n-gram 新颖度：合成样本的 8-gram 有多少不出现在真实样本里
    ref_path = os.path.join(ROOT, args.reference)
    novelty = None
    if os.path.isfile(ref_path):
        ref_grams: set[str] = set()
        for r in load(ref_path):
            if classify(r.get("source", "?")) == "real":
                ref_grams |= grams(r.get("text", ""))
        syn = [r.get("text", "") for r in rows if classify(r.get("source", "?")) == "synthetic"]
        if syn and ref_grams:
            scores = []
            for t in syn:
                g = grams(t)
                if not g:
                    continue
                scores.append(len(g - ref_grams) / len(g))
            novelty = {
                "synthetic_samples": len(scores),
                "mean_new_gram_ratio": round(statistics.mean(scores), 4) if scores else None,
                "median_new_gram_ratio": round(statistics.median(scores), 4) if scores else None,
                "note": "越低说明合成样本越是真实语料的改写；接近 0 等于在重复训练",
            }

    real_ratio = round(kinds.get("real", 0) / total, 4) if total else 0.0
    payload = {
        "dataset": args.dataset,
        "rows": total,
        "labels": dict(collections.Counter(r.get("label") for r in rows)),
        "sources": dict(sources.most_common()),
        "kinds": dict(kinds),
        "real_ratio": real_ratio,
        "synthetic_ratio": round(1 - real_ratio, 4),
        "length_chars": quantiles(lens),
        "length_by_kind": len_by_kind,
        "exact_dup_rows": dup,
        "dup_ratio": round(dup / total, 4) if total else 0.0,
        "novelty_vs_real": novelty,
        "policy": {
            "real_floor_required": True,
            "note": "真实数据是分布锚点，不可被合成替代；合成占比需封顶，且每代保留真实底仓",
            "cap_synthetic_ratio_suggested": 0.6,
            "frozen_eval": ["eval/gold.v3.jsonl", "eval/gold.nonshared.jsonl"],
        },
    }

    out = os.path.join(ROOT, args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"数据清单 · {args.dataset}")
    print(f"  {total} 条 · label {payload['labels']}")
    print(f"  real {kinds.get('real',0)} / synthetic {kinds.get('synthetic',0)}"
          f" → real_ratio {real_ratio:.1%}")
    if real_ratio < 0.4:
        print(f"  ⚠️ real_ratio 低于 40%：真实底仓偏薄，递归训练风险上升")
    print(f"  长度 中位 {payload['length_chars']['median']} / p90 {payload['length_chars']['p90']}"
          f" · 精确重复 {dup}（{payload['dup_ratio']:.1%}）")
    if novelty:
        print(f"  新颖度（合成 vs 真实 8-gram）：中位 {novelty['median_new_gram_ratio']:.1%}"
              f"、均值 {novelty['mean_new_gram_ratio']:.1%}")
    print(f"  清单已写入 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
