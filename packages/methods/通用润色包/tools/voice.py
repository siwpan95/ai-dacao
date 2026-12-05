#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""voice.py —— 对话声纹体（v5-P1）

不只统计"有多少对话"，而是看对话能不能分辨人：
  1 对话行数与占比（冷叙事可以很低，低不等于病）
  2 说话标签的分布（说/道/问/答/喊/应）——标签单一 = 声音单一
  3 问答比（问句/对话行）——全是陈述的对白，读起来像独白
  4 每个角色的台词条数（按"X说"提取 2—3 字人名）
  5 台词长度方差——同一个角色句子一样长，就是纸片人

用法
    python3 tools/voice.py /sandbox/workspace/draft/ch340.md
    python3 tools/voice.py --start 331 --end 340
退出码：恒为 0（INFO 层，不阻断）。除非 --strict 且触发阈值。
"""
import os
import re
import sys
import json
import argparse
import statistics
from paths import D as _D

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HAN = re.compile(r'[\u4e00-\u9fff]')

TAGS = ['说', '道', '问', '答', '喊', '应', '开口', '念']
SPEAK = re.compile(r'([\u4e00-\u9fff]{2,3})(说|问|答|喊|应)[，,：:]')


def han(s):
    return len(HAN.findall(s))


def cfg():
    try:
        with open(os.path.join(ROOT, 'config.json'), encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def analyze(text):
    paras = [x.strip() for x in text.split('\n') if x.strip()][1:] or [text]
    n = han(text)
    dlg = [p for p in paras if ('说，' in p or '说：' in p or '道，' in p
                               or '喊道' in p or '问道' in p or '答' in p
                               or '“' in p)]
    tagc = {}
    for t in TAGS:
        k = text.count(t)
        if k:
            tagc[t] = k
    speakers = {}
    BAD = set('门槛 上边 下边 左边 右边 里头 外头 中间 上头 下头 没有 一 二 三'.split())
    for m in SPEAK.finditer(text):
        sp = m.group(1)
        sp = re.sub(r'^(他|她|那|这)', '', sp) or sp
        if len(sp) < 2 or sp in BAD or sp.startswith('的') or sp.endswith('的'):
            continue
        speakers[sp] = speakers.get(sp, 0) + 1
    qs = text.count('？') + text.count('?')
    lens = [han(p) for p in dlg]
    return dict(n=n, n_p=len(paras), n_dlg=len(dlg),
                ratio=round(len(dlg) / max(1, len(paras)) * 100, 1),
                tags=tagc, qa_ratio=round(qs / max(1, len(dlg)), 2),
                n_q=qs, speakers=dict(sorted(speakers.items(), key=lambda x: -x[1])[:6]),
                dlg_len_mean=round(statistics.mean(lens), 1) if lens else 0,
                dlg_len_sd=round(statistics.pstdev(lens), 1) if len(lens) > 1 else 0)


def fmt(name, r, strict=False, cfg_=None):
    q = (cfg_ or {}).get('voice') or {}
    min_sd = float(q.get('dlg_len_sd_min', 6))
    issues = []
    if r['n_dlg'] >= 5 and r['dlg_len_sd'] < min_sd:
        issues.append('台词长度过于统一(σ%.1f<%s)' % (r['dlg_len_sd'], min_sd))
    if r['n_dlg'] >= 8 and len(r['tags']) == 1:
        issues.append('标签只有"%s"' % list(r['tags'])[0])
    tag = 'WARN' if issues else 'OK'
    print('%-10s %-4s 对话行%2d/%2d(%4.1f%%) 标签%s 问答比%.2f 台词长%.1f±%.1f' % (
        name, tag, r['n_dlg'], r['n_p'], r['ratio'],
        '/'.join('%s%d' % (k, v) for k, v in r['tags'].items()) or '无',
        r['qa_ratio'], r['dlg_len_mean'], r['dlg_len_sd']))
    if r['speakers']:
        print('    说话人: ' + '、'.join('%s×%d' % (k, v) for k, v in r['speakers'].items()))
    for x in issues:
        print('    · ' + x)
    return tag


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('files', nargs='*')
    ap.add_argument('--start', type=int)
    ap.add_argument('--end', type=int)
    ap.add_argument('--strict', action='store_true')
    a = ap.parse_args()
    c = cfg()
    if a.start:
        end = a.end or a.start
        d = c.get('draft_dir', _D('draft'))
        pre = c.get('chapter_prefix', 'ch')
        paths = [os.path.join(d, '%s%d.md' % (pre, i)) for i in range(a.start, end + 1)]
    else:
        paths = a.files
    paths = [p for p in paths if os.path.exists(p)]
    if not paths:
        print('没有可检查的草稿'); return 2
    bad = 0
    for p in paths:
        t = open(p, encoding='utf-8').read()
        r = analyze(t)
        if fmt(os.path.basename(p).replace('.md', ''), r, a.strict, c) == 'WARN':
            bad += 1
    print('汇总：%d 章，WARN %d 章（INFO 层，不阻断出件）' % (len(paths), bad))
    return 1 if (a.strict and bad) else 0


if __name__ == '__main__':
    sys.exit(main())
