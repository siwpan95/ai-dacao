#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stylebook.py —— 文风卡：把"这一本的味道"从感觉变成可 diff 的字段（v5.3-P0）

做法：拿已交付的成稿（默认最近 50 章）提取可观察特征，冻结成 stylebook.json，
     再渲染一份人读的 docs/文风卡.md。

为什么：AI 润色最容易"把风格磨平"——逐章看都对，连起来味道变了。有了档案，
      每章出件前与档案 diff 一次，偏差超带就告警（gate 已接入）。

用法
    python3 tools/stylebook.py --start 285 --end 340            # 生成/更新档案
    python3 tools/stylebook.py --start 285 --end 340 --write     # 写入正式位置
    python3 tools/stylebook.py --check 341                      # 单章 vs 档案 diff
"""
import os
import re
import sys
import json
import argparse
import statistics
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from paths import D as _D

import metrics as M
import deslop as DS
import voice as V

HAN = re.compile(r'[\u4e00-\u9fff]')
BOOK = os.path.join(ROOT, 'stylebook.json')
DOC = os.path.join(ROOT, 'docs', '文风卡.md')


def collect(paths):
    rows = []
    for p in paths:
        t = open(p, encoding='utf-8').read()
        m = M.analyze(t)
        ds = DS.analyze(t)
        vo = V.analyze(t)
        eh = M.end_hook(t)
        rows.append(dict(n=m['n'], mean=m['mean'], sd=m['sd'], cv=m['cv'],
                         avg_p=sum(m['pl']) / max(1, len(m['pl'])),
                         long25=m['long25'], short8=m['short8'],
                         semi=m['semicolon'], dlg=vo['ratio'], pat=m['pattern_per_k'],
                         slop=ds['per_k'], eh=eh))
    return rows


def med(xs):
    return round(statistics.median(xs), 1) if xs else 0


def build(rows):
    n = [r['n'] for r in rows]
    mean = [r['mean'] for r in rows]
    sd = [r['sd'] for r in rows]
    cv = [r['cv'] for r in rows]
    ap = [r['avg_p'] for r in rows]
    l25 = [r['long25'] for r in rows]
    s8 = [r['short8'] for r in rows]
    semi = [r['semi'] for r in rows]
    dlg = [r['dlg'] for r in rows]
    pat = [r['pat'] for r in rows]
    slop = [r['slop'] for r in rows]
    last = [r['eh']['last'] for r in rows if r['eh']]
    kinds = Counter(r['eh']['kind'] for r in rows if r['eh'])
    pct = lambda xs, p: round(sorted(xs)[int((len(xs) - 1) * p)], 1) if xs else 0
    return {
        "_说明": "本书文风档案（机读）。由 tools/stylebook.py 从已交付成稿提取，人工确认后冻结。gate 用它做 diff。",
        "sample": dict(chapters=len(rows), chars=sum(n), from_ch=min(n), to_ch=max(n)),
        "sentence": dict(median=med(mean), p25=pct(mean, .25), p75=pct(mean, .75),
                         sd_median=med(sd), cv_median=med(cv),
                         long25_median=med(l25), short8_median=med(s8)),
        "para": dict(median=med(ap), p25=pct(ap, .25), p75=pct(ap, .75)),
        "dialogue": dict(median=med(dlg), p25=pct(dlg, .25), p75=pct(dlg, .75),
                         note="冷叙事，观察型章节可低至 0；不设下限"),
        "punct": dict(semicolon_median=med(semi), note="本书特征：分号密度高，勿按常规压"),
        "fingerprint": dict(median=med(slop), p75=pct(slop, .75), limit=35),
        "ending": dict(last_median=med(last), kinds=dict(kinds),
                       note="物收/动作收为主，末句宜短"),
        "pattern_per_k": dict(median=med(pat)),
        "tolerance": dict(mean_dev=25, cv_dev=30, dlg_dev=40, semi_dev=35, slop_dev=30),
    }


def render(sb):
    S = sb['sentence']; P = sb['para']; D = sb['dialogue']
    L = ['# 文风卡（人读版）', '',
         '> 由 `tools/stylebook.py` 从 %d 章（%d—%d，共 %d 汉字）实测生成。' % (
             sb['sample']['chapters'], sb['sample']['from_ch'], sb['sample']['to_ch'],
             sb['sample']['chars']),
         '> 用途：新开一批前贴进启动提示词；出件后由 gate 与本章数据 diff。', '',
         '## 一、句子', '',
         '| 项 | 中位 | 区间（p25—p75） |', '|---|---|---|',
         '| 句长 | %.1f 字 | %.1f—%.1f |' % (S['median'], S['p25'], S['p75']),
         '| 句长标准差 σ | %.1f | — |' % S['sd_median'],
         '| 变异系数 CV | %.2f | — |' % S['cv_median'],
         '| ≥25 字长句占比 | %.1f%% | — |' % S['long25_median'],
         '| <8 字短句占比 | %.1f%% | — |' % S['short8_median'], '',
         '**一条判断**：σ ≥12 是本项目的底线（朱雀口径：AI 约 5—8，人工 ≥12）。'
         '句长中位可以低到 19，但 σ 不能掉。', '',
         '## 二、段落与标点', '',
         '| 项 | 中位 |', '|---|---|',
         '| 段长 | %.1f 字 |' % P['median'],
         '| 分号密度 | %.0f /千字 |' % sb['punct']['semicolon_median'], '',
         '分号密度高是本书特征（用分号承担括号的功能），**不要按常规压到 40 以下**；'
         '超过 65/千字才算账本腔。', '',
         '## 三、对话', '',
         '| 项 | 中位 | 区间 |', '|---|---|---|',
         '| 对话段占比 | %.1f%% | %.1f—%.1f%% |' % (D['median'], D['p25'], D['p75']), '',
         '观察型章节可低至 0，**不设下限**；要防的是"所有角色一个腔调"，不是"话少"。', '',
         '## 四、指纹与收笔', '',
         '| 项 | 值 |', '|---|---|',
         '| 指纹分中位 | %.1f /千字（线 35） |' % sb['fingerprint']['median'],
         '| 末句中位 | %.1f 字 |' % sb['ending']['last_median'],
         '| 收法分布 | %s |' % '、'.join('%s%d次' % (k, v) for k, v in sb['ending']['kinds'].items()), '',
         '## 五、偏差容忍带（gate 用）', '',
         '| 项 | 允许偏差 |', '|---|---|',
         '| 句长中位 | ±%d%% |' % sb['tolerance']['mean_dev'],
         '| CV | ±%d%% |' % sb['tolerance']['cv_dev'],
         '| 对话占比 | ±%d%%（只查上限，不查下限） |' % sb['tolerance']['dlg_dev'],
         '| 分号密度 | ±%d%% |' % sb['tolerance']['semi_dev'],
         '| 指纹分 | ±%d%% |' % sb['tolerance']['slop_dev'], '',
         '## 六、怎么用', '',
         '1. 写之前：把本文「一、二、三」三张表贴进启动提示词（`templates/新对话启动提示词.md`）。',
         '2. 写完：`python3 tools/gate.py --start X --end Y` —— 会多打一行「文风卡 diff」。',
         '3. 偏差超带：先看是哪一项；句长掉 → 句子被写碎了；σ 掉 → 句子被写匀了；'
         '指纹涨 → 账本腔回来了。三项的改法各不相同。', '']
    return '\n'.join(L)


def type_of(r, sb=None):
    """章型判定。v7.1：有 by_type 时用「最近类中心」；否则回退 v6.1 阈值法。

    阈值法的问题（374 实测）：para 51 差 9 字进不了静场档，被判动作场，
    再拿动作基线 29.5 去量 21.0，报 -29%——尺子用错了，不是文章错了。
    最近类中心是分类器的常规做法（nearest centroid），三个特征标准化后比距离，
    取最近的一类；特征只用句长、段长、分号，不做加权（语体研究里这三项已足够区分）。
    """
    if r.get('talk', 0) >= 10:
        return 'dialogue'
    BY = (sb or {}).get('by_type') or {}
    if BY and r.get('mean'):
        best, bd = None, None
        for k, v in BY.items():
            d = (abs(r.get('mean', 0) - v.get('sentence', 0)) / max(1.0, v.get('sentence', 1))
                 + abs(r.get('para', 0) - v.get('para', 0)) / max(1.0, v.get('para', 1))
                 + abs(r.get('semi', 0) - v.get('semi', 0)) / max(1.0, v.get('semi', 1)))
            if bd is None or d < bd:
                best, bd = k, d
        if best:
            return best
    talk = r.get('talk', 0)
    semi = r.get('semi', 0)
    para = r.get('para', 50)
    if talk >= 10 or semi >= 45:
        return 'dialogue'
    if para > 60:
        return 'still'
    return 'action'


def diff(rows, sb):
    """本章 vs 档案。v6.1：有 by_type 时按章型取基线。"""
    T = sb['tolerance']; BY = sb.get('by_type') or {}
    out = []
    for r in rows:
        typ = type_of(r, sb) if BY else None
        base = BY.get(typ) if typ else None
        S = {'median': base['sentence'] if base else sb['sentence']['median'],
             'cv_median': sb['sentence']['cv_median']}
        semi_med = base['semi'] if base else sb['punct']['semicolon_median']
        tag = ('[%s]' % {'action': '动作', 'dialogue': '对话', 'still': '静场'}[typ]) if typ else ''
        d = []
        dm = (r['mean'] - S['median']) / S['median'] * 100 if S['median'] else 0
        if abs(dm) > T['mean_dev']:
            d.append('%s句长%.1f vs %.1f（%+.0f%%）' % (tag, r['mean'], S['median'], dm))
        dc = (r['cv'] - S['cv_median']) / S['cv_median'] * 100 if S['cv_median'] else 0
        if abs(dc) > T['cv_dev']:
            d.append('CV%.2f vs %.2f（%+.0f%%）' % (r['cv'], S['cv_median'], dc))
        ds = (r['semi'] - semi_med) / semi_med * 100 if semi_med else 0
        if abs(ds) > T['semi_dev']:
            d.append('%s分号%.0f vs %.0f（%+.0f%%）' % (tag, r['semi'], semi_med, ds))
        dp = (r['slop'] - sb['fingerprint']['median']) / sb['fingerprint']['median'] * 100
        if abs(dp) > T['slop_dev']:
            d.append('指纹%.1f vs %.1f（%+.0f%%）' % (r['slop'], sb['fingerprint']['median'], dp))
        out.append(d)
    return out


def load():
    if not os.path.exists(BOOK):
        return None
    return json.load(open(BOOK, encoding='utf-8'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', type=int)
    ap.add_argument('--end', type=int)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--check', type=int)
    a = ap.parse_args()
    c = json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))
    d = c.get('draft_dir', _D('draft'))
    pre = c.get('chapter_prefix', 'ch')

    if a.check:
        sb = load()
        if not sb:
            print('还没有档案，先跑 --start 285 --end 340 --write'); return 2
        p = os.path.join(d, '%s%d.md' % (pre, a.check))
        if not os.path.exists(p):
            print('缺草稿 %s' % p); return 2
        rows = collect([p])
        ds = diff(rows, sb)
        print('ch%d 文风卡 diff：%s' % (a.check, '；'.join(ds[0]) if ds[0] else '在带内'))
        return 0

    if not a.start:
        print('用法：--start 285 --end 340 --write  |  --check 341'); return 2
    paths = [os.path.join(d, '%s%d.md' % (pre, i)) for i in range(a.start, (a.end or a.start) + 1)]
    paths = [p for p in paths if os.path.exists(p)]
    rows = collect(paths)
    sb = build(rows)
    print('样本 %d 章 %d 汉字' % (sb['sample']['chapters'], sb['sample']['chars']))
    print('句长中位 %.1f（%.1f—%.1f） σ %.1f CV %.2f' % (
        sb['sentence']['median'], sb['sentence']['p25'], sb['sentence']['p75'],
        sb['sentence']['sd_median'], sb['sentence']['cv_median']))
    print('段长中位 %.1f 分号 %.0f/千字 对话中位 %.1f%% 指纹中位 %.1f' % (
        sb['para']['median'], sb['punct']['semicolon_median'],
        sb['dialogue']['median'], sb['fingerprint']['median']))
    if a.write:
        json.dump(sb, open(BOOK, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        open(DOC, 'w', encoding='utf-8').write(render(sb))
        print('已写入 %s 与 %s' % (BOOK, DOC))
    else:
        print('（只打印，未写盘；加 --write 落盘）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
