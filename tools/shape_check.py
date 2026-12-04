#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""形状检验：产出是否复现语料的形状分布（「怎么写」的客观判据）。

为什么需要它：判断生成质量通常靠人读几条看顺不顺，样本一换结论就变。
形状分布是可比量的——语料 41% 是 2 分句，产出也应该是 41% 左右；
如果产出偏短，说明某些骨架在抽样中系统性失败；偏长说明把排版噪音当成了句形。

    python tools/shape_check.py --corpus "packages/write/霜语"
    python tools/shape_check.py --corpus <dir> --json --max-clauses 6

三条判据与阈值（阈值来自蜀山与霜语的实测，见 docs/PIPELINE-GAPS.md）：
1. 总变差距离 ≤ 0.10 —— 形状分布偏离语料太多，说明骨架没有被忠实复现；
2. 越界产出 = 0 —— 超过 max_clauses 的句子不该出现（那是在复现排版噪音）；
3. compose 失败率 ≤ 2% —— 抽样失败会让分布系统性偏向短句（修复前 30.8%）。

退出码：0 全过，1 有判据不达标，2 语料不可用。
"""
from __future__ import annotations

import argparse
import collections
import json
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import skeleton_gen as sg  # noqa: E402

TV_MAX = 0.10
FAIL_MAX = 0.02
CONT = __import__("re").compile(r"[，。！？、；：]{2,}")


def check(corpus: pathlib.Path, samples: int = 500, max_clauses: int = 6,
          seed: int = 3, use_index: bool = True) -> dict:
    paragraphs = sg.load_paragraphs(corpus)
    if not paragraphs:
        return {"ok": False, "error": "没有可用的叙事段落", "corpus": str(corpus)}

    shapes, pool, by_shape = sg.build(paragraphs, None, max_clauses=max_clauses)

    # 语料基准：只用参与骨架统计的块（≤max_clauses），否则是拿两把尺子量
    corpus_dist: collections.Counter = collections.Counter()
    for clauses in paragraphs:
        if len(clauses) <= max_clauses:
            corpus_dist[len(clauses)] += 1
    corpus_total = sum(corpus_dist.values()) or 1

    rng = random.Random(seed)
    items, attempts = [], 0
    for _ in range(samples):
        attempts += 1
        # use_index=False 是给检验器自身做反向验证用的：关掉倒排就退回
        # 「随机挑段落再检查」，失败率应立刻升到 30% 量级、判据必须报不达标。
        # 一个永远不会报错的检查器等于没有检查器。
        item = sg.compose(shapes, paragraphs, pool, rng,
                          by_shape=by_shape if use_index else None)
        if item:
            items.append(item)
    if not items:
        return {"ok": False, "error": "一条也生成不出", "corpus": str(corpus)}

    prod_dist: collections.Counter = collections.Counter(
        int(item["skeleton"].split("分句")[0]) for item in items)
    keys = set(corpus_dist) | set(prod_dist)
    tv = sum(abs(corpus_dist.get(k, 0) / corpus_total - prod_dist.get(k, 0) / len(items))
             for k in keys) / 2
    over = sum(v for k, v in prod_dist.items() if k > max_clauses)
    fail_rate = 1 - len(items) / attempts

    # 连续标点：`。，`、`，，`、`。。` 这类拼接缺陷。
    # 这条是补盲区 —— 实测切分器换成保留句号后，`。，` 大量出现，
    # 而当时的三条判据（分布/越界/失败率）全部通过。分布对了不等于输出能看。
    cont_defects = sum(1 for item in items if CONT.findall(item["text"]))

    checks = [
        {"name": "形状总变差距离", "value": round(tv, 3), "limit": TV_MAX,
         "ok": tv <= TV_MAX, "note": "产出与语料的句形分布偏离"},
        {"name": "越界产出", "value": over, "limit": 0,
         "ok": over == 0, "note": f"超过 {max_clauses} 分句的句子数"},
        {"name": "抽样失败率", "value": round(fail_rate, 4), "limit": FAIL_MAX,
         "ok": fail_rate <= FAIL_MAX, "note": "compose 抽不到可拼分句的比例"},
        {"name": "连续标点", "value": cont_defects, "limit": 0,
         "ok": cont_defects == 0, "note": "拼接产生的 。， / ，， / 。。 等"},
    ]
    return {
        "ok": all(c["ok"] for c in checks),
        "corpus": str(corpus),
        "paragraphs": len(paragraphs),
        "shapes": len(shapes),
        "samples": len(items),
        "use_index": use_index,
        "max_clauses": max_clauses,
        "corpus_dist": {str(k): round(v / corpus_total, 4) for k, v in sorted(corpus_dist.items())},
        "product_dist": {str(k): round(v / len(items), 4) for k, v in sorted(prod_dist.items())},
        "checks": checks,
        "examples": [item["text"] for item in items[:5]],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", required=True, help="书目录（含 正文/ 子目录）")
    parser.add_argument("--samples", type=int, default=500)
    parser.add_argument("--max-clauses", type=int, default=6)
    parser.add_argument("--seed", type=int, default=3)
    parser.add_argument("--no-index", action="store_true",
                        help="诊断用：关掉骨架倒排，检验器应报不达标")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    corpus = pathlib.Path(args.corpus)
    if not corpus.is_absolute():
        corpus = ROOT / corpus
    if not corpus.is_dir():
        print(f"语料目录不存在：{corpus}", file=sys.stderr)
        return 2

    report = check(corpus, args.samples, args.max_clauses, args.seed,
                   use_index=not args.no_index)
    if "error" in report:
        print(f"不可用：{report['error']}（{report['corpus']}）", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(f"语料 {report['corpus']}")
        print(f"段落 {report['paragraphs']}  骨架 {report['shapes']}  "
              f"产出 {report['samples']}  max_clauses {report['max_clauses']}")
        print(f"\n{'判据':<16}{'实测':>10}{'阈值':>10}  结果")
        for item in report["checks"]:
            mark = "通过" if item["ok"] else "不达标"
            print(f"{item['name']:<16}{item['value']:>10}{item['limit']:>10}  {mark}")
        print("\n示例：")
        for text in report["examples"]:
            print(" ", text)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
