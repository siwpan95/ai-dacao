#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""semidup.py —— 语义重复检测（v5.6，提炼自「知识库炼金炉」）

gate.py 查的是**字面**重复（n-gram 硬匹配），查不出"同一件事换个说法写两遍"。
炼金炉的判据补这一块：

    核心命题一致 / 论证路径相同 / 结论可互相替代 / 信息增量 < 20% → 判为重复

小说里的对应物就是：同一个动作、同一个判断、同一句台词的意思，在相邻段落里
出现两回（不是有意的复沓，是无意的重复）。本工具按"去虚词后的字面骨架 + 长度
接近 + 非相邻"三条判，宁可漏，不可误杀——有意复沓（"他数了三遍。三遍都是一个数。"）
必须放过。

用法
    python3 tools/semidup.py 342              # 章内
    python3 tools/semidup.py 342 --prev 3     # 连带前 3 章
    python3 tools/semidup.py 342 --strict     # 命中即非零退出（进质量门用）
"""
import os
import re
import sys
import argparse
import itertools
from paths import D as _D

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def cfg():
    import json
    try:
        return json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))
    except Exception:
        return {}


def draft_dir():
    return cfg().get('draft_dir', _D('draft'))


HAN = re.compile(r'[\u4e00-\u9fff]')
SENT = re.compile(r'[^。！？\n]+[。！？]?')
# 虚词/功能字：比较骨架时去掉，免得"他/的/了"撑起假相似
FUNC = set('的了着地得是他她它我你们这那有在和与就都也还又很没不一个说道里上下出来去到把被让给对从向为以而且但却只才便再更最')
PAUSE = re.compile(r'[，、；：？！—…“”‘’（）()\s]')


def load(ch):
    p = os.path.join(draft_dir(), 'ch%d.md' % ch)
    if not os.path.exists(p):
        return None
    return open(p, encoding='utf-8').read()


def sents(text):
    out = []
    for line in text.split('\n'):
        s = re.sub(r'^#+\s*', '', line.strip())
        if not s:
            continue
        for x in SENT.findall(s):
            x = x.strip()
            h = len(HAN.findall(x))
            if h >= 10:
                out.append((h, x))
    return out


def skel(s):
    """去标点、去功能字，返回字符 2-gram 集合。"""
    t = PAUSE.sub('', s)
    t = ''.join(c for c in t if c not in FUNC and HAN.match(c))
    if len(t) < 8:
        return set()
    return {t[i:i + 2] for i in range(len(t) - 1)}


def jac(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def content(s):
    """内容字集合（去功能字），用于召回同义改写。"""
    t = PAUSE.sub('', s)
    return {c for c in t if c not in FUNC and HAN.match(c)}


def cover(a, b):
    """覆盖度＝交集/较小集。同义改写时两边内容字差别大，用 Jaccard 会漏。"""
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def score(s1, s2):
    """双通道：字面骨架（2-gram J）＋内容字覆盖。返回 (等级, 分1, 分2)。"""
    j = jac(skel(s1), skel(s2))
    c = cover(content(s1), content(s2))
    strong = (j >= 0.45) or (c >= 0.60 and j >= 0.10)
    weak = (c >= 0.45 and j >= 0.05)
    if strong:
        return '强', j, c
    if weak:
        return '弱', j, c
    return None, j, c


def pairs(seq, cross=None, thr=0.62, ratio=0.45, gap=1):
    """比较句子对的相似度。

    seq: [(len, sent)]，本章句子。
    cross: None = 章内两两比（要求索引相距 > gap，放过紧邻复沓）；
           给了另一章的 [(len, sent)] = 本章 vs 前章逐对比。
    返回 [(等级, 骨架j, 覆盖c, 本章句s1, 对方句s2, 本章索引i, 对方索引pj)]。
    """
    out = []
    if cross is None:
        it = itertools.combinations(enumerate(seq), 2)
        for (i, (h1, s1)), (j, (h2, s2)) in it:
            if j - i <= gap:
                continue
            if abs(h1 - h2) > max(h1, h2) * ratio:
                continue
            lvl, jj, c = score(s1, s2)
            if lvl:
                out.append((lvl, jj, c, s1, s2, i, j))
    else:
        for i, (h1, s1) in enumerate(seq):
            for pj, (h2, s2) in enumerate(cross):
                if abs(h1 - h2) > max(h1, h2) * ratio:
                    continue
                lvl, jj, c = score(s1, s2)
                if lvl:
                    out.append((lvl, jj, c, s1, s2, i, pj))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ch', type=int)
    ap.add_argument('--prev', type=int, default=0)
    ap.add_argument('--strict', action='store_true')
    ap.add_argument('--thr', type=float, default=0.62)
    ap.add_argument('--all', action='store_true', help='连"弱"级一起显示（噪音多）')
    a = ap.parse_args()
    t = load(a.ch)
    if t is None:
        print('没有 draft/ch%d.md' % a.ch)
        return 2

    cur = sents(t)
    N = max(1, len(cur))
    inside = sorted(pairs(cur, thr=a.thr), key=lambda x: -(x[1] + x[2]))
    cross = []
    for i in range(max(1, a.ch - a.prev), a.ch):
        p = load(i)
        if not p:
            continue
        # pairs(cur, cross=prev章) 返回 (等级,骨架j,覆盖c,本章句,前章句,本章idx,前章idx)
        for lvl, jj, c, s_cur, s_prev, idx_cur, idx_prev in sorted(
                pairs(cur, cross=sents(p), thr=a.thr), key=lambda x: -(x[1] + x[2])):
            # cross 存 (章号,等级,骨架j,覆盖c,前章句,本章句,本章位置,前章idx)
            cross.append((i, lvl, jj, c, s_prev, s_cur, idx_cur / N, idx_prev))

    strong = sum(1 for r in inside if r[0] == '强') + sum(1 for r in cross if r[1] == '强')
    show_weak = a.all
    print('第 %d 章 语义重复候选：章内 %d 组，跨章 %d 组（"强"共 %d 组）'
          % (a.ch, len(inside), len(cross), strong))
    print('')
    print('章内（同一件事说两遍，最该改）：')
    k = 0
    for lvl, j, c, s1, s2, _x, _y in inside:
        if lvl != '强' and not show_weak:
            continue
        print('  · [%s 骨架%.2f 覆盖%.2f] %s ｜ %s' % (lvl, j, c, s1[:34], s2[:34]))
        k += 1
        if k >= 12:
            break
    if k == 0:
        print('  无。')
    print('')
    print('跨章（开头位置的算回指，可留；靠后的算重复）：')
    k = 0
    for i, lvl, j, c, s_new, s_old, pos, _pj in cross:
        if lvl != '强' and not show_weak:
            continue
        tag = '回指' if pos < 0.18 else '重复'
        print('  · [%s·%s] ch%d「%s」→ 本章「%s」' % (lvl, tag, i, s_old[:30], s_new[:34]))
        k += 1
        if k >= 12:
            break
    if k == 0:
        print('  无。')
    n = len(inside) + len(cross)
    if n == 0:
        print('  无。句子各说各事。')
    else:
        print('')
        print('处理：保留信息量大的一条，另一条改措辞或并入；')
        print('      若是有意复沓（数三遍、念两遍），留着，不用改。')
        print('说明：这是召回器，不下判决。同义改写机器判不准，强项是"强"级，弱级自己看一眼。')
    if a.strict and strong:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
