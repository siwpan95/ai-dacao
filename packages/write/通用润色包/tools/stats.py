#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stats.py —— 批量分析（v7.8）

数据来源两条：brief.brief_data()（原稿侧：缺口、单元配额、扩写点）与
metrics.analyze()（成稿侧：句长、CV、短句、钩子）。一条命令看一批的"压力分布"。

用法
    python3 tools/stats.py --start 361 --end 375
    python3 tools/stats.py --start 361 --end 375 --json out.json
    python3 tools/stats.py                 # 不给区间，扫 draft 目录现有的章

看什么
    原稿均值低、扩写点多的章 = 这一批的硬骨头；钩子同型连用 = 追读风险；
    成稿句长全部贴着下限 = 停在及格线（docs/23 说的那种退化）。
"""
import os
import sys
import json
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from paths import D as _D
import brief as B
import metrics as M
import stylebook as SB

TYPE_CN = {'action': '动作', 'dialogue': '对话', 'still': '静场'}


def scan_chapters(c):
    dd = c.get('draft_dir', _D('draft'))
    pre = c.get('chapter_prefix', 'ch')
    out = []
    if os.path.isdir(dd):
        for f in os.listdir(dd):
            if f.startswith(pre) and f.endswith('.md'):
                try:
                    out.append(int(f[len(pre):-3]))
                except ValueError:
                    pass
    return sorted(out)


def one(ch, c):
    """原稿与草稿各算各的：只有草稿（原稿已归档/删除）时也出成稿侧读数。"""
    bd = B.brief_data(ch)
    draftp = os.path.join(c.get('draft_dir', _D('draft')),
                          '%s%d.md' % (c.get('chapter_prefix', 'ch'), ch))
    if not bd and not os.path.exists(draftp):
        return None
    row = dict(ch=ch, src=None, gap=None, units=None, addon=0, thin=False,
               types={k: 0 for k in TYPE_CN})
    if bd:
        row.update(src=bd['src_chars'], gap=bd['gap'], units=len(bd['units']),
                   addon=len(bd['addon']), thin=bd['src_chars'] < 1500)
        for u in bd['units']:
            row['types'][u['type']] = row['types'].get(u['type'], 0) + 1
    p = draftp
    if os.path.exists(p):
        t = open(p, encoding='utf-8').read()
        m = M.analyze(t)
        eh = M.end_hook(t)
        row.update(done=True, n=m['n'], mean=round(m['mean'], 1), cv=round(m['cv'], 2),
                   short8=round(m['short8'], 1), hook=eh['hook'], strength=eh['strength'])
    else:
        row.update(done=False)
    return row


def summarize(rows):
    if not rows:
        return {}
    src = [r['src'] for r in rows if r.get('src')]
    done = [r for r in rows if r.get('done')]
    hooks = {}
    for r in done:
        hooks[r['hook']] = hooks.get(r['hook'], 0) + 1
    gaps = [r['gap'] for r in rows if r.get('gap') is not None]
    s = dict(n=len(rows), src_mean=round(sum(src) / float(len(src)), 0) if src else None,
             src_min=min(src) if src else None, src_max=max(src) if src else None,
             thin=sum(1 for r in rows if r.get('thin')),
             gap_mean=round(sum(gaps) / float(len(gaps)), 0) if gaps else None,
             addon_total=sum(r['addon'] for r in rows),
             types={k: sum(r['types'].get(k, 0) for r in rows) for k in TYPE_CN},
             done=len(done))
    if done:
        means = sorted(r['mean'] for r in done)
        cvs = sorted(r['cv'] for r in done)
        s['mean_median'] = means[len(means) // 2]
        s['cv_median'] = cvs[len(cvs) // 2]
        s['hooks'] = hooks
    return s



def advice(rows):
    """给三条可执行的建议，不给分数。

    判断依据只三条：扩写压力（缺口大且原稿薄）、钩子同型连用、句长贴下限。
    依据写在每条后面，便于反驳——建议是可以不听的，理由要能看见。
    """
    out = []
    # 一、硬骨头：扩写点最多 + 原稿最短
    hard = sorted([r for r in rows if not r.get('done')],
                  key=lambda r: (-(r['gap']), r['src']))[:3]
    if hard:
        out.append('先写 %s：缺口 %s 字，趁状态好啃（依据：缺口最大且原稿最薄）'
                   % ('、'.join('ch%d' % r['ch'] for r in hard),
                      '、'.join(str(r['gap']) for r in hard)))
    # 二、钩子连用
    done = [r for r in rows if r.get('done')]
    runs, i = [], 0
    while i < len(done):
        j = i
        while j + 1 < len(done) and done[j + 1]['hook'] == done[i]['hook']:
            j += 1
        if j - i + 1 >= 3:
            runs.append((done[i]['hook'], done[i]['ch'], done[j]['ch']))
        i = j + 1
    if runs:
        out.append('钩子同型：' + '；'.join('%s %d—%d' % r for r in runs)
                   + '（依据：同型连用三章读者免疫，docs/22）')
    # 三、句长贴下限
    if done:
        low = [r for r in done if r['mean'] < 23.0]
        if (len(done) == 1 and low) or len(low) >= max(2, len(done) // 2):
            out.append('%d/%d 章句长低于 23（贴着目标带下限 22），是“停在及格线”的形态'
                       '（依据：docs/23 第二节）' % (len(low), len(done)))
    if not out:
        out.append('这批没有明显压力点：原稿够长、钩子不连用、句长在中段。')
    return out


def render_md(rows, s, tips, cmp_lines=None, cmp_warns=None):
    L = ['# 批量统计', '',
         '| 章 | 原稿 | 缺口 | 单元 | 扩写点 | 成稿 | 句长 | CV | 短句% | 钩子 |',
         '|---|---|---|---|---|---|---|---|---|---|']
    for r in rows:
        if r.get('done'):
            L.append('| %d | %d | %d | %d | %d | %d | %.1f | %.2f | %.1f | %s·%d |' % (
                r['ch'], r['src'], r['gap'], r['units'], r['addon'], r['n'],
                r['mean'], r['cv'], r['short8'], r['hook'], r['strength']))
        else:
            L.append('| %d | %d | %d | %d | %d | — | — | — | — | — |' % (
                r['ch'], r['src'], r['gap'], r['units'], r['addon']))
    L += ['',
          '原稿 %d 章，均值 %d 字（%d—%d），薄原稿 %d 章，平均缺口 %d 字，扩写点合计 %d' % (
              s['n'], s['src_mean'], s['src_min'], s['src_max'], s['thin'],
              s['gap_mean'], s['addon_total']),
          '',
          '单元类型：动作 %d／对话 %d／静场 %d' % (
              s['types']['action'], s['types']['dialogue'], s['types']['still'])]
    if s.get('done'):
        L += ['', '成稿 %d 章：句长中位 %.1f，CV 中位 %.2f' % (
            s['done'], s['mean_median'], s['cv_median']),
              '', '钩子分布：' + '／'.join('%s %d' % (k, v) for k, v in
                                     sorted(s['hooks'].items(), key=lambda x: -x[1]))]
    L += ['', '## 建议', '']
    for x in tips:
        L.append('- ' + x)
    if cmp_lines:
        L += ['', '## 跨批对比', ''] + cmp_lines + ['']
        for w in (cmp_warns or []):
            L.append('- ' + w)
    return '\n'.join(L)



def compare(cur, prev):
    """跨批对比（v8.0）。判异只留三条，不做全套。

    依据：SPC 的判异规则（Nelson 8 条 / Western Electric 4 条）里，实践建议只启用
    一两条最稳的，全开会让误报叠加到 1.5%，现场疲劳后信号就没人看了——我们有过
    16 章误报的教训（v6.1）。这里只留：
      · 均值偏移：句长中位差 >10%（对应规则 2「连续点在中心线同侧」的精神）
      · 过于集中：CV 中位 <0.50 且短句中位 <8%（对应规则 7「全挤在 1σ 内」，常是并句）
      · 压力变化：薄原稿占比变动 >30 个百分点（扩写压力突然变大）
    """
    a, b = summarize(prev), summarize(cur)
    lines, warns = [], []
    def pct(x, y):
        return (y - x) / float(x) * 100 if x else 0

    rows = [
        ('章数', a['n'], b['n'], ''),
        ('原稿均值', a['src_mean'], b['src_mean'], '%+.0f%%' % pct(a['src_mean'], b['src_mean'])),
        ('薄原稿', a['thin'], b['thin'], '%+d' % (b['thin'] - a['thin'])),
        ('缺口均值', a['gap_mean'], b['gap_mean'], '%+.0f%%' % pct(a['gap_mean'], b['gap_mean'])),
        ('成稿章数', a.get('done', 0), b.get('done', 0), '%+d' % (b.get('done', 0) - a.get('done', 0))),
    ]
    if a.get('done') and b.get('done'):
        rows += [
            ('句长中位', a['mean_median'], b['mean_median'],
             '%+.0f%%' % pct(a['mean_median'], b['mean_median'])),
            ('CV 中位', a['cv_median'], b['cv_median'],
             '%+.0f%%' % pct(a['cv_median'], b['cv_median'])),
        ]
    L = ['| 指标 | 上一批 | 本批 | 变化 |', '|---|---|---|---|']
    for k, x, y, d in rows:
        L.append('| %s | %s | %s | %s |' % (k, x, y, d))
    lines += L

    if a.get('done') and b.get('done'):
        d = pct(a['mean_median'], b['mean_median'])
        if abs(d) > 10:
            warns.append('句长中位 %+.0f%%（%.1f → %.1f）：批次均值偏移，先查写法有没有变'
                         % (d, a['mean_median'], b['mean_median']))
        if b['cv_median'] < 0.50:
            warns.append('CV 中位 %.2f <0.50：句子过于均匀，疑似并句或改写（规则 7 的形态）'
                         % b['cv_median'])
    pa = a['thin'] / float(max(1, a['n'])) * 100
    pb = b['thin'] / float(max(1, b['n'])) * 100
    if abs(pb - pa) > 30:
        warns.append('薄原稿占比 %.0f%% → %.0f%%：扩写压力变了，配额要重算' % (pa, pb))
    if not warns:
        warns.append('两批没有明显偏移（句长、CV、压力都在上一批附近）。')
    return lines, warns


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', type=int)
    ap.add_argument('--end', type=int)
    ap.add_argument('--json')
    ap.add_argument('--md', help='同时写一份 md 到指定路径')
    ap.add_argument('--prev-start', type=int, help='上一批起始章')
    ap.add_argument('--prev-end', type=int, help='上一批结束章')
    a = ap.parse_args()
    c = B.cfg()

    if a.start and a.end:
        chs = list(range(a.start, a.end + 1))
    else:
        chs = scan_chapters(c)
    rows = [x for x in (one(ch, c) for ch in chs) if x]
    if not rows:
        print('没有可统计的章（原稿里找不到，或草稿目录为空）')
        return 2

    print('=== 批量统计 · %s（%s）===' % (c.get('book', ''), c.get('_profile', '')))
    print('| 章 | 原稿 | 缺口 | 单元 | 扩写点 | 成稿 | 句长 | CV | 短句% | 钩子 |')
    print('|---|---|---|---|---|---|---|---|---|---|')
    for r in rows:
        src_s = '—' if r.get('src') is None else str(r['src'])
        gap_s = '—' if r.get('gap') is None else str(r['gap'])
        uni_s = '—' if r.get('units') is None else str(r['units'])
        if r.get('done'):
            print('| %d | %s | %s | %s | %d | %d | %.1f | %.2f | %.1f | %s·%d |' % (
                r['ch'], src_s, gap_s, uni_s, r['addon'], r['n'],
                r['mean'], r['cv'], r['short8'], r['hook'], r['strength']))
        else:
            print('| %d | %s | %s | %s | %d | — | — | — | — | — |' % (
                r['ch'], src_s, gap_s, uni_s, r['addon']))

    s = summarize(rows)
    print('')
    if s.get('src_mean') is not None:
        print('原稿 %d 章，均值 %d 字（%d—%d），薄原稿 %d 章，平均缺口 %d 字，扩写点合计 %d' % (
            s['n'], s['src_mean'], s['src_min'], s['src_max'], s['thin'],
            s['gap_mean'], s['addon_total']))
    else:
        print('原稿不在（只统计成稿侧）：%d 章，成稿 %d 章' % (s['n'], s.get('done', 0)))
    print('单元类型：动作 %d／对话 %d／静场 %d' % (
        s['types']['action'], s['types']['dialogue'], s['types']['still']))
    if s.get('done'):
        print('成稿 %d 章：句长中位 %.1f，CV 中位 %.2f' % (s['done'], s['mean_median'], s['cv_median']))
        print('钩子分布：' + '／'.join('%s %d' % (k, v) for k, v in
                                   sorted(s['hooks'].items(), key=lambda x: -x[1])))
    tips = advice(rows)
    print('')
    print('建议：')
    for x in tips:
        print('  · ' + x)
    if a.json:
        json.dump(dict(rows=rows, summary=s, advice=tips), open(a.json, 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)
        print('已写入 %s' % a.json)
    cmp_lines, cmp_warns = [], []
    if a.prev_start and a.prev_end:
        prev_rows = [x for x in (one(ch, c) for ch in range(a.prev_start, a.prev_end + 1)) if x]
        if prev_rows:
            cmp_lines, cmp_warns = compare(rows, prev_rows)
            print('')
            print('=== 跨批对比 · %d—%d vs %d—%d ===' % (a.prev_start, a.prev_end, a.start, a.end))
            for l in cmp_lines:
                print(l)
            print('')
            for w in cmp_warns:
                print('  · ' + w)
        else:
            print('')
            print('上一批没有可统计的章，跳过对比。')
    if a.md:
        open(a.md, 'w', encoding='utf-8').write(render_md(rows, s, tips, cmp_lines, cmp_warns))
        print('已写入 %s' % a.md)
    return 0


if __name__ == '__main__':
    sys.exit(main())
