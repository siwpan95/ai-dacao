#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""随机抽手：像纳博科夫那样，从卡盒里抽几张，不按目录顺序。

权重按 ABC（A=3 / B=2 / C=1 / 判定=1），抽后不再排序 ——
要的是「远距联想」，不是「最相关 Top-N」。

    python tools/pick.py --index ../write/PKM/02-索引/标签索引.jsonl -n 5 --seed 7
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--index", required=True)
    parser.add_argument("-n", type=int, default=5)
    parser.add_argument("--tag", default=None, help="只抽含该标签的卡")
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()

    rows = []
    for line in Path(args.index).expanduser().read_text("utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if item.get("kind") != "part":
            continue
        if args.tag and args.tag not in (item.get("tags") or []) and args.tag not in (item.get("class_tags") or []):
            continue
        rows.append(item)
    if not rows:
        print("没有可抽的卡")
        return 1

    weight = {"A": 3.0, "B": 2.0, "C": 1.0, "N/A": 1.0}
    rnd = random.Random(args.seed)
    keyed = [(rnd.random() ** (1.0 / weight.get(item.get("abc"), 1.0)), item) for item in rows]
    keyed.sort(key=lambda pair: pair[0], reverse=True)
    hand = [item for _key, item in keyed[: args.n]]

    print(f"手牌 {len(hand)} 张（随机，不排序）")
    for item in hand:
        print(
            f"  [{item.get('abc', '-')}] {item['id']} {item['title']} "
            f"| 具体度 {item.get('specificity', 0)} | 被引 {item.get('usage', 0)}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
