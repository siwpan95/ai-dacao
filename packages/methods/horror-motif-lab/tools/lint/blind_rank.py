#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
docs/11 附录 · 盲评排序统计（零依赖）

M13 的问题不是"没有样本"，是"用绝对分数当判据"。本脚本把判据换成
**读者间排序一致性**，从而把"尺子好不好"和"分数定多少"拆开。

输入 CSV（无表头亦可，三列：reader,item,rank）：
    reader,item,rank
    A,base,1
    A,same_axis,2
    A,cross_axis,5
    ...

用法：
    python tools/lint/blind_rank.py ranks.csv
    python tools/lint/blind_rank.py ranks.csv --expect base=1,cross_axis=5
    python tools/lint/blind_rank.py --selftest

判定口径（写在 docs/11 附录二）：
    W ≥ 0.6 且预测命中      → 尺子有排序力，铁律改为"斜率"形态（H2 方向）
    W ≥ 0.6 但预测相反      → 铁律被反向证伪，必须改
    W < 0.3                 → 读者间无共识，"好看"不可排序，方案作废

**0.6 是本项目预登记阈值（自定义），不是统计惯例，也不是显著性检验。**
常见教科书经验值 0.3/0.5/0.7 只作参考；3 人 × 5 份的 W 置信区间很宽，只能看方向。
"""

import argparse
import csv
import itertools
import random
import sys
from collections import Counter, defaultdict

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


def load(path):
    """读 CSV。表头/注释/非数字 rank 一律跳过，不猜列名。"""
    data = defaultdict(dict)
    with open(path, encoding="utf-8-sig") as fh:
        for row in csv.reader(fh):
            if not row or row[0].lstrip().startswith("#"):
                continue
            if len(row) < 3:
                continue
            reader, item, rank = row[0].strip(), row[1].strip(), row[2].strip()
            if not rank.isdigit():
                continue
            data[reader][item] = int(rank)
    return data


def check_ranks(data):
    """每位读者必须是 1..n 的完整排列；缺项/跳号/并列都拒收。"""
    items = sorted({i for d in data.values() for i in d})
    n = len(items)
    problems = []
    for reader in sorted(data):
        ranks = sorted(data[reader].values())
        if ranks != list(range(1, n + 1)):
            problems.append((reader, ranks, n))
    return items, problems


def kendall_w(data, items, readers):
    """Kendall's W，含并列名次的 tie 校正。

    W = 12S / (m²(n³−n) − m ΣT_j)，T_j = Σ(t³−t)
    """
    m, n = len(readers), len(items)
    if m < 2 or n < 2:
        return None
    rank_sum = {i: sum(data[r].get(i, 0) for r in readers) for i in items}
    mean = sum(rank_sum.values()) / n
    S = sum((v - mean) ** 2 for v in rank_sum.values())

    tie_term = 0
    for r in readers:
        counts = Counter(data[r].get(i, 0) for i in items)
        tie_term += sum(t ** 3 - t for t in counts.values() if t > 1)

    denom = m * m * (n ** 3 - n) - m * tie_term
    if denom <= 0:
        return None
    return 12 * S / denom


def selftest():
    """四种已知情形，脚本算错任何一条就不得使用。"""
    ok = True

    def check(name, got, want, tol=1e-9):
        nonlocal ok
        good = got is not None and abs(got - want) <= tol
        print(f"  {'✓' if good else '✗'} {name}: W={got!r}（期望 {want}）")
        ok = ok and good

    # 1) 完美一致：三人同一排列 → W = 1
    perfect = {"A": {x: i + 1 for i, x in enumerate("abcde")},
               "B": {x: i + 1 for i, x in enumerate("abcde")},
               "C": {x: i + 1 for i, x in enumerate("abcde")}}
    check("完美一致", kendall_w(perfect, list("abcde"), list("ABC")), 1.0)

    # 2) 反向分裂：A 正序、B/C 倒序 → 排名和相同，S=0，W≈0。
    #    这说明 W 只测"一致程度"，**不携带方向信息**；方向必须由 --expect 判断。
    reverse = {"A": {x: i + 1 for i, x in enumerate("abcde")},
               "B": {x: 5 - i for i, x in enumerate("abcde")}}
    check("反向分裂（W 不区分方向）", kendall_w(reverse, list("abcde"), list("AB")), 0.0)

    # 3) 无共识：三个互不相同的排列 → W 明显低
    rng = random.Random(7)
    items = list("abcdef")
    weak = {}
    for r in "ABC":
        perm = items[:]
        rng.shuffle(perm)
        weak[r] = {x: i + 1 for i, x in enumerate(perm)}
    w = kendall_w(weak, items, list("ABC"))
    good = w is not None and w < 0.6
    print(f"  {'✓' if good else '✗'} 无共识样本: W={w:.3f}（期望 < 0.6）")
    ok = ok and good

    # 4) 并列名次：tie 校正后应落在 (0,1)
    tied = {"A": {"a": 1, "b": 1, "c": 3, "d": 4, "e": 4},
            "B": {"a": 1, "b": 2, "c": 2, "d": 4, "e": 5},
            "C": {"a": 1, "b": 2, "c": 3, "d": 3, "e": 5}}
    wt = kendall_w(tied, list("abcde"), list("ABC"))
    good = wt is not None and 0 < wt <= 1
    print(f"  {'✓' if good else '✗'} 并列名次（tie 校正）: W={wt:.3f}（期望 0<W≤1）")
    ok = ok and good

    # 5) 完整性校验：缺项必须被拒
    broken = {"A": {"a": 1, "b": 2, "c": 3, "d": 4, "e": 5},
              "B": {"a": 1, "b": 2, "c": 3, "d": 4}}
    _, problems = check_ranks(broken)
    good = len(problems) == 1
    print(f"  {'✓' if good else '✗'} 缺项拒收: 检出 {len(problems)} 位不合格（期望 1）")
    ok = ok and good

    print("\n自测" + ("通过 ✅" if ok else "失败 ❌"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="?", help="记录表 CSV")
    ap.add_argument("--expect", default="", help="预登记预测，如 base=1,cross_axis=5")
    ap.add_argument("--tol", type=int, default=0, help="两两一致的名次容差，默认 0")
    ap.add_argument("--selftest", action="store_true", help="跑内置自测，不读 CSV")
    args = ap.parse_args()

    if args.selftest:
        print("blind_rank 自测（四种已知情形 + 完整性校验）\n")
        return selftest()

    if not args.csv:
        print("[ERROR] 缺少 CSV；或用 --selftest", file=sys.stderr)
        return 2

    data = load(args.csv)
    items, problems = check_ranks(data)
    if problems:
        print("[ERROR] 记录表不合格：每位读者必须是 1..n 的完整排列。", file=sys.stderr)
        for reader, ranks, n in problems:
            print(f"  {reader}: rank={ranks}（期望 1..{n}）", file=sys.stderr)
        print("请读者重填，不得由作者代改。", file=sys.stderr)
        return 2

    w = kendall_w(data, items, sorted(data))
    if w is None:
        print("[ERROR] 至少需要 2 位读者 × 2 份材料", file=sys.stderr)
        return 2

    readers = sorted(data)
    print("=" * 64)
    print(f"盲评排序统计 ｜ 读者 {len(readers)} 人 ｜ 材料 {len(items)} 份")
    print("=" * 64)

    rank_sum = {i: sum(data[r].get(i, 0) for r in readers) for i in items}
    avg = {i: rank_sum[i] / len(readers) for i in items}
    print("\n【平均名次】（越小越靠前）")
    for i in sorted(items, key=lambda x: avg[x]):
        print(f"  {i:16}  {avg[i]:.2f}   各读者："
              + " ".join(f"{r}={data[r].get(i, '-')}" for r in readers))

    print("\n【两两读者一致率】（同一材料名次差 ≤ %d 记为一致）" % args.tol)
    for a, b in itertools.combinations(readers, 2):
        same = sum(1 for i in items
                   if abs(data[a].get(i, 0) - data[b].get(i, 0)) <= args.tol)
        print(f"  {a} ↔ {b}: {same / len(items):.0%}")

    print(f"\n【Kendall's W】 {w:.3f}")
    if w >= 0.6:
        print("  口径：≥0.6 —— 排序力可接受（本项目预登记阈值，非统计惯例）")
    elif w >= 0.3:
        print("  口径：0.3–0.6 —— 弱一致，只看趋势，不判死（预登记阈值）")
    else:
        print("  口径：<0.3 —— 读者间无共识，方案有效作废（预登记阈值）")

    if args.expect:
        print("\n【预登记预测核对】")
        pred = {}
        for pair in args.expect.split(","):
            if "=" in pair:
                k, v = pair.split("=")
                pred[k.strip()] = int(v)
        hit = 0
        for k, v in pred.items():
            ranks = [data[r].get(k) for r in readers if data[r].get(k) is not None]
            if not ranks:
                print(f"  {k:16} 预测第 {v} 名 → 记录表里没有这一项 ✗")
                continue
            mean = sum(ranks) / len(ranks)
            good = abs(mean - v) <= 0.5
            hit += 1 if good else 0
            print(f"  {k:16} 预测第 {v} 名 → 实际 {ranks}（均值 {mean:.2f}）{'✅' if good else '✗'}")
        print(f"  命中 {hit}/{len(pred)}")
        print("\n判定：", end="")
        if w >= 0.6 and hit == len(pred):
            print("尺子有排序力 → 铁律改为『斜率』形态（H2 方向）")
        elif w >= 0.6 and hit < len(pred):
            print("一致但与预测不符 → 反向证伪，铁律必须改")
        else:
            print("读者间无共识 → 『好看』不可排序，本方案作废（有效作废）")

    return 0


if __name__ == "__main__":
    sys.exit(main())
