#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""style.py —— 风格红线检测：防止润色漂移成"电报体/账本体"

六项硬指标（默认值即 2026-12-01 起执行的红线，可由 config.json 的 style 段覆盖）：
  1 平均句长 >= 16 字
  2 25 字以上长句占比 >= 15%
  3 平均段长 >= 45 字
  4 8 字以内短段不得连续 3 段及以上
  5 独立成段的自问自答模板词 <= 3 次/千字
  6 每 500 字至少 1 处 >= 40 字长句（长句铺写）

用法：
    python3 tools/style.py draft/ch301.md draft/ch302.md
退出码：0 全通过；1 有不合格。
build.py 已内嵌调用：任一章 FAIL，整批拒绝出件（--force 可强出，不推荐）。
"""
import re
import os
import sys
import json

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

DEF = {
    'min_han': 3000,
    'avg_sentence': 16,
    'long_ratio': 15,
    'avg_para': 45,
    'max_short_run': 2,
    'tpl_per_k': 3,
    'long_sent_per_500': 1,
}

# 模板词：独立成段（<=8 字）且以这些词开头，视为"自问自答式填充"
TPL = ['他数', '他记下', '他记', '三样', '两样', '四样', '五样', '七样',
       '为什么', '因为', '所以', '他不知道', '他不知道的是']


def _load():
    p = os.path.join(ROOT, 'config.json')
    c = {}
    if os.path.exists(p):
        try:
            with open(p, encoding='utf-8') as f:
                c = json.load(f).get('style', {}) or {}
        except Exception:
            c = {}
    v = dict(DEF)
    for k in DEF:
        if k in c and isinstance(c[k], (int, float)):
            v[k] = c[k]
    return v


CFG = _load()


def han(s):
    return len(re.findall(r'[\u4e00-\u9fa5]', s))


def measure(path):
    t = open(path, encoding='utf-8-sig').read()
    lines = [x.strip() for x in t.split('\n') if x.strip()]
    body = ''.join(lines)
    n = han(body)
    sents = [s for s in re.split(r'[。？！]', body) if han(s) > 0]
    sl = [han(s) for s in sents]
    pl = [han(p) for p in lines]

    avg_s = sum(sl) / max(1, len(sl))
    long_ratio = sum(1 for x in sl if x >= 25) / max(1, len(sl)) * 100
    avg_p = sum(pl) / max(1, len(pl))

    run = mx = 0
    for p in pl:
        if p <= 8:
            run += 1
            mx = max(mx, run)
        else:
            run = 0

    tpln = sum(1 for p, ln in zip(lines, pl) if ln <= 8 and any(p.startswith(w) for w in TPL))
    tpl_d = tpln / max(1, n) * 1000

    big = sum(1 for x in sl if x >= 40)
    need_big = max(1, int(n // 500 * CFG['long_sent_per_500']) if CFG['long_sent_per_500'] else 1)

    return dict(n=n, n_s=len(sl), n_p=len(pl), avg_s=avg_s, avg_p=avg_p,
                long_ratio=long_ratio, max_short=mx, tpl=tpl_d, big=big, need_big=need_big)


def check(path):
    m = measure(path)
    fails = []
    if m['n'] < CFG['min_han']:
        fails.append('汉字%d<%d' % (m['n'], CFG['min_han']))
    if m['avg_s'] < CFG['avg_sentence']:
        fails.append('平均句长%.1f<%d' % (m['avg_s'], CFG['avg_sentence']))
    if m['long_ratio'] < CFG['long_ratio']:
        fails.append('长句占比%.1f%%<%d%%' % (m['long_ratio'], CFG['long_ratio']))
    if m['avg_p'] < CFG['avg_para']:
        fails.append('平均段长%.1f<%d' % (m['avg_p'], CFG['avg_para']))
    if m['max_short'] > CFG['max_short_run']:
        fails.append('连续短段%d段>%d' % (m['max_short'], CFG['max_short_run']))
    if m['tpl'] > CFG['tpl_per_k']:
        fails.append('模板词%.1f/千字>%d' % (m['tpl'], CFG['tpl_per_k']))
    if m['big'] < m['need_big']:
        fails.append('40字长句%d处<%d处' % (m['big'], m['need_big']))

    tag = 'PASS' if not fails else 'FAIL'
    print('%10s %s 汉字%5d 句%4d 段%4d 句长%5.1f 段长%5.1f 长句%5.1f%% 连短%d 模板%4.1f'
          % (os.path.basename(path), tag, m['n'], m['n_s'], m['n_p'],
             m['avg_s'], m['avg_p'], m['long_ratio'], m['max_short'], m['tpl']))
    for f in fails:
        print('    · ' + f)
    return not fails


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    ok = all([check(p) for p in sys.argv[1:]])
    print('全部通过' if ok else '有不合格章节')
    sys.exit(0 if ok else 1)
