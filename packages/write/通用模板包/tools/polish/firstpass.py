#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""firstpass.py —— 首稿中途体检（v6.3）
通用模板包 v3.20 反哺版：默认路径改由 config 提供，零硬编码绝对路径。

问题：368、369 都是“先把原稿拉成 1700 字，再回头灌水”，结果句长卡在
18—20，灌进去的多是平行垫段（谈事之外的环境、旧事、泛论），不是铰链内放大。
等到 gate 报 FAIL 时，已经是“写完再救”，代价最大。

本工具在写作中途就能看出来：
  1. 字数进度（还差多少）
  2. 句长 / 长句% / 段长 vs 本章分型基线（stylebook.by_type）
  3. 平行垫段嫌疑：段落与原稿的二元组覆盖率低于 drafting.parallel_cover_min
     且段长 >= drafting.parallel_para_min —— 这种段多半是“垫”出来的，不是写出来的。

用法
    python3 tools/firstpass.py 370
    python3 tools/firstpass.py 370 --quiet     # 只输出结论
    python3 tools/firstpass.py 370 --unit 2    # 只看第 2 个场景单元（按段序均分）

退出码：0 = 可以进 gate；1 = 句长或字数未到（继续写/并句）；2 = 文件不存在
"""
import os
import re
import sys
import json
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import metrics as M
import brief as B
import stylebook as SB

HAN = M.HAN


def bigrams(t):
    s = re.sub(r'[^\u4e00-\u9fff]', '', t)
    return set(s[i:i + 2] for i in range(max(0, len(s) - 1)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ch', type=int)
    ap.add_argument('--quiet', action='store_true')
    ap.add_argument('--unit', type=int, default=0)
    a = ap.parse_args()

    c = B.cfg()
    dr = c.get('drafting') or {}
    path = os.path.join(c.get('draft_dir', ''),
                        '%s%d.md' % (c.get('chapter_prefix', 'ch'), a.ch))
    if not os.path.exists(path):
        print('没有 %s' % path)
        return 2
    text = open(path, encoding='utf-8').read()
    body = '\n'.join([x for x in text.split('\n') if x.strip()][1:])

    m = M.analyze(body)
    n = m['n']
    sb = json.load(open(os.path.join(ROOT, 'stylebook.json'), encoding='utf-8'))
    bt = sb.get('by_type') or {}
    n_p = max(1, m.get('n_p', 1))
    paraavg = n / float(n_p)
    typ = SB.type_of({'talk': len(re.findall(r'他[说问答]|她[说问答]', body)),
                      'semi': m.get('semicolon', 0), 'para': paraavg,
                      'mean': m.get('mean', 0)}, sb)
    base = bt.get(typ) or {}
    t_sent = float(base.get('sentence', 22.0))
    t_long = float(base.get('long25', 42.0))
    t_para = float(base.get('para', 55.0))
    target = int(c.get('min_han', 3000))
    ratio_alert = float(dr.get('firstpass_alert_ratio', 0.7))
    cover_min = float(dr.get('parallel_cover_min', 0.12))
    para_min = float(dr.get('parallel_para_min', 55))

    src = B.src_text_for(a.ch, c.get('src_dir', '')) or ''
    sgram = bigrams(src)

    ps = m['ps']
    if a.unit:
        lo = int(round(len(ps) * (a.unit - 1) / 3.0))
        hi = int(round(len(ps) * a.unit / 3.0))
        ps = ps[lo:hi]

    sus = []
    for i, p in enumerate(ps, 1):
        h = len(HAN.findall(p))
        if h < para_min or not sgram:
            continue
        g = bigrams(p)
        if not g:
            continue
        cov = len(g & sgram) / float(len(g))
        if cov < cover_min:
            sus.append((i, cov, h, p[:24]))

    sent = m.get('mean', 0) or 0
    longr = m.get('long25', 0) or 0
    ok_n = n >= target
    ok_s = sent >= t_sent * 0.95
    ok_l = longr >= t_long * 0.9
    ok_p = (t_para * 0.75) <= paraavg <= (t_para * 1.35)

    pct = 100.0 * n / target
    print('=== 首稿体检 · 第 %d 章（%s）===' % (a.ch, path))
    print('字数 %d / %d（%.0f%%）%s' % (n, target, pct, '✓' if ok_n else '✗ 还差 %d' % (target - n)))
    print('句长 %.1f  目标≥%.0f  %s' % (sent, t_sent, '✓' if ok_s else '✗ 差 %.1f' % (t_sent - sent)))
    print('长句%% %.1f  目标≥%.0f  %s' % (longr, t_long, '✓' if ok_l else '✗'))
    print('段长 %.1f  目标 %.0f—%.0f  %s' % (paraavg, t_para * 0.75, t_para * 1.35,
                                             '✓' if ok_p else '✗'))
    if sus:
        print('平行垫段嫌疑 %d 段（覆盖率<%.2f 且≥%.0f 字）' % (len(sus), cover_min, para_min))
        for i, cov, h, s in sus[:8]:
            print('  #%d 覆盖%.2f %d字：%s…' % (i, cov, h, s))
    else:
        print('平行垫段嫌疑 0 段')

    if not a.quiet:
        print('')
    if ok_s and ok_l and ok_n:
        print('结论：可以进 gate。')
        return 0
    if not ok_s:
        print('结论：句长不够——把相邻两句并成一句（加“，”或“；”），别再添新段。')
    elif not ok_n:
        print('结论：字数不够——继续在铰链处写，一个单元写完再进下一个。')
    else:
        print('结论：长句偏少——把段里最短的两句合成一句 30 字以上。')
    return 1


if __name__ == '__main__':
    sys.exit(main())
