#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""deslop.py —— AI 指纹检测（v5-P0）

六级判定，全部 SOFT（不阻断出件），只为把"AI 腔"变成可数的东西：
  A 硬指纹词    出现即计（真人语料几乎不出现）
  B 密度指纹    分组计数，超每千字阈值告警
  C 句式模板    正则，按毒级加权
  D 篇章模式    段首定义句连发、排比连发、书面连词、形容词串
  E 章末升华    只查章末 200 字

词表分两栏：通用栏（外部调研）＋本书栏（这本稿子自己的账本腔：
他数X：、这一样、一遍X两遍X）。本书栏是重点——我们的 AI 味不在
"映入眼帘"，在"记账腔"。

用法
    python3 tools/deslop.py /sandbox/workspace/draft/ch340.md
    python3 tools/deslop.py --start 331 --end 340
    python3 tools/deslop.py --start 331 --end 340 --md /tmp/slop.md
退出码：0 无告警；1 有告警；2 参数错误。
"""
import os
import re
import sys
import json
import argparse
from paths import D as _D

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

HAN = re.compile(r'[\u4e00-\u9fff]')
SENT = re.compile(r'[。？！]')


def han(s):
    return len(HAN.findall(s))


def cfg():
    try:
        with open(os.path.join(ROOT, 'config.json'), encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


A_WORDS = [
    '眼中闪过', '眼底闪过', '眸中闪过', '眸里闪过', '眸光', '眸色一沉', '眼底一暗',
    '瞳孔微缩', '瞳孔一缩', '瞳孔骤缩', '嘴角勾起', '唇角微勾', '嘴角微扬', '嘴角微微上扬',
    '目光如炬', '眼神锐利', '目光锐利', '神色复杂', '脸色一变', '面色一变', '眉眼低垂',
    '指节泛白', '指节发白', '喉结滚动',
    '深吸一口气', '倒吸一口凉气', '攥紧拳头', '死死攥紧', '指尖微颤', '指尖泛白', '指尖摩挲',
    '心脏漏跳一拍', '后背发凉', '心头一沉', '浑身一僵', '全身紧绷', '一字一顿',
    '心中一动', '心头一震', '心中一凛', '心下了然', '心底泛起', '心中暗道', '心中涌起',
    '心底涌起', '欲言又止', '五味杂陈', '百感交集', '张了张嘴',
    '不容置疑', '不容置喙', '不易察觉', '显而易见', '毫无疑问', '不可否认',
    '前所未有', '意义深远', '意味深长', '耐人寻味', '深不可测', '映入眼帘',
    '时间仿佛静止', '时间仿佛凝固', '空气瞬间安静', '空气凝固', '一室寂静',
    '然而事情远没有这么简单', '不知过了多久', '空气中弥漫着',
    '眼眸', '眸子', '薄唇', '纤长的手指', '取而代之的是', '淬了毒', '散发着',
    '话锋一转', '行云流水', '殊不知', '冥冥之中', '仿佛预示着', '多年以后',
    '之所以', '这意味着', '正是因为',
]

B_GROUPS = {
    '弱化副词': (['缓缓', '微微', '轻轻', '淡淡', '默默', '紧紧', '悄悄'], 3.0),
    '转折突然': (['悄然', '骤然', '陡然', '蓦地', '蓦然', '猛然', '忽而', '霎时', '刹那间', '突然', '忽然', '猛地', '瞬间'], 5.0),
    '比喻开场': (['仿佛', '宛如', '犹如', '宛若', '如同', '好似', '恍若', '恰似'], 2.0),
    '万能量词': (['一丝', '一抹', '几分', '些许', '一股', '一缕'], 2.0),
    '被动三件套': (['不由得', '不禁', '下意识', '不由自主', '情不自禁'], 2.0),
    '书面模糊': (['某种意义上', '难以言喻', '无法形容', '说不清道不明'], 1.0),
}
B_ACTION_WORDS = ['点了点头', '摇了摇头', '笑了笑', '叹了口气']
B_ACTION_MAX = 8

C_PATTERNS = [
    ('不是A是B', r'不是[^。？！；]{1,12}[，,]?(而)?是', 5),
    ('带着状语', r'[，,]带着[^。？！]{0,15}', 4),
    ('他知道这', r'[他她]知道[，,][这那]', 4),
    ('仿佛一般', r'(仿佛|犹如|宛若)[^。]{0,20}一般', 3),
    ('像是', r'[，,]像(是|在)', 2),
    ('一边一边', r'一边[^。]{0,10}一边', 2),
    ('第一次第二次', r'第一次[^。]{0,12}第二次', 2),
    ('命运齿轮', r'(命运|宿命)[^。]{0,6}(齿轮|棋局|獠牙|安排)', 3),
    # v5.9 补：跨文体公认的"AI 腔"，来自公众号写作铁律（AI 浓度须 <5% 的禁用句型）
    ('真正的X是', r'真正的[^。？！，,]{1,10}(是|不是)', 4),
    ('你是不是也', r'你是不是也', 3),
    ('很多人都', r'很多人都', 3),
    ('这不仅更是', r'这不仅[^。]{0,12}(更是|也是)', 3),
]

# 本书栏内置默认（v5.3-A4 起可被 config.json 的 deslop.book_patterns 覆盖；
# 换书只改 config，不动代码——这是"换书只改 config.json"承诺的补全）
DEFAULT_BOOK_PATTERNS = [
    ('他数X：', r'他数[^。？！]{0,10}[：:]', 3),
    ('这一样', r'这一样', 2),
    ('他记下', r'他记下', 2),
    ('他认下', r'他认下', 1),
    ('他推开', r'他推开', 1),
    ('数进栏', r'数(落)?进(了)?栏', 2),
    ('一遍两遍', r'一遍[^。]{0,6}两遍', 2),
]


def book_patterns(q):
    """本书栏：优先 config 的 deslop.book_patterns（[{name,pattern,weight}]），缺省回退内置。"""
    arr = q.get('book_patterns')
    if isinstance(arr, list) and arr:
        out = []
        for it in arr:
            try:
                out.append((it['name'], it['pattern'], float(it.get('weight', 1))))
            except (KeyError, TypeError, ValueError):
                continue
        if out:
            return out
    return DEFAULT_BOOK_PATTERNS

D_CONNECT = ['于是乎', '与此同时', '从而', '因而', '诚然', '可谓']
# E 级拆两组（v5.3-A6）：strong 命中 1 次即告警；weak 是本书常用收束词，
# 单次可能正常（如"他知道，明天还要重抄"），≥2 次才告警。评分权重不变（保护 35 阈值校准）。
E_STRONG = ['终于明白', '这才意识到', '才刚刚开始', '命运的齿轮', '预示着', '不知道的是',
            '冥冥之中', '多年以后', '从今以后', '一切都不同了', '再也不会一样']
E_WEAK = ['这一切', '他知道', '心中涌起']
E_WORDS = E_STRONG + E_WEAK


def analyze(text, c=None):
    c = c or cfg()
    q = (c.get('deslop') or {})
    n = han(text)
    paras = [x for x in text.split('\n') if x.strip()]
    body = '\n'.join(paras)
    res = dict(n=n, a_hits=[], b_groups={}, b_action=0, c_hits=[], book_hits=[],
               d_hits=[], e_hits=[])
    per_k = lambda x: x / max(1, n) * 1000

    for w in A_WORDS:
        k = body.count(w)
        if k:
            res['a_hits'].append((w, k))

    for name, (words, th) in B_GROUPS.items():
        k = sum(body.count(w) for w in words)
        # A3：分组 scale——config 的 deslop.b_scale_overrides[name] 优先，缺省回退全局 b_scale
        g_scale = float((q.get('b_scale_overrides') or {}).get(name, q.get('b_scale', 1)))
        if k:
            res['b_groups'][name] = dict(count=k, per_k=round(per_k(k), 2), th=th,
                                         over=per_k(k) > th * g_scale)
    res['b_action'] = sum(body.count(w) for w in B_ACTION_WORDS)

    for name, pat, w in C_PATTERNS:
        k = len(re.findall(pat, body))
        if k:
            res['c_hits'].append(dict(name=name, count=k, per_k=round(per_k(k), 2), weight=w))

    for name, pat, w in book_patterns(q):
        k = len(re.findall(pat, body))
        if k:
            res['book_hits'].append(dict(name=name, count=k, per_k=round(per_k(k), 2), weight=w))

    def defstart(p):
        t = p.strip().lstrip('　 ')
        return bool(re.match(r'^[^，。]{1,8}是', t))
    run = mx = 0
    for p in paras[1:]:
        if defstart(p):
            run += 1; mx = max(mx, run)
        else:
            run = 0
    if mx >= 3:
        res['d_hits'].append(('段首定义句%d连发' % mx, mx))

    k = sum(body.count(w) for w in D_CONNECT)
    if k and per_k(k) > 1:
        res['d_hits'].append(('书面连词%.1f/千字' % per_k(k), k))

    sents = [han(s) for s in SENT.split(body) if han(s) > 0]
    run = mx2 = 1
    for a, b in zip(sents, sents[1:]):
        if abs(a - b) <= 1:
            run += 1; mx2 = max(mx2, run)
        else:
            run = 1
    if mx2 >= 6:
        res['d_hits'].append(('同长句%d连发' % mx2, mx2))

    adj = sum(1 for s in SENT.split(body) if s.count('的') >= 4)
    if adj:
        res['d_hits'].append(('的≥4的句子%d处' % adj, adj))

    tail = body[-200:]
    for w in E_WORDS:
        k = tail.count(w)
        if k:
            res['e_hits'].append((w, k))

    score = 0
    score += sum(k for _, k in res['a_hits']) * 10
    score += sum(v['count'] for v in res['b_groups'].values() if v['over']) * 2
    score += sum(h['count'] * h['weight'] for h in res['c_hits'])
    score += sum(h['count'] * h['weight'] for h in res['book_hits'])
    score += sum(v for _, v in res['d_hits']) * 2
    score += sum(k for _, k in res['e_hits']) * 8
    res['score'] = score
    res['per_k'] = round(score / max(1, n) * 1000, 1)
    return res


def verdict(r, c=None):
    c = c or cfg()
    q = (c.get('deslop') or {})
    a_max = int(q.get('a_max', 0))
    score_max = float(q.get('score_per_k_max', 20))
    issues = []
    if sum(k for _, k in r['a_hits']) > a_max:
        issues.append('A级词%d处' % sum(k for _, k in r['a_hits']))
    over = [k for k, v in r['b_groups'].items() if v['over']]
    if over:
        issues.append('B级超阈值：' + '、'.join(over))
    if r['b_action'] > B_ACTION_MAX:
        issues.append('万能动作%d次>%d' % (r['b_action'], B_ACTION_MAX))
    if r['e_hits']:
        strong = [(w, k) for w, k in r['e_hits'] if w in E_STRONG]
        weak_n = sum(k for w, k in r['e_hits'] if w in E_WEAK)
        if strong or weak_n >= 2:
            issues.append('章末升华词 strong×%d weak×%d' % (
                sum(k for _, k in strong), weak_n))
    if r['per_k'] > score_max:
        issues.append('指纹分%.1f/千字>%.0f' % (r['per_k'], score_max))
    return ('WARN' if issues else 'OK'), issues


def fmt(r, name):
    tag, issues = verdict(r)
    A = sum(k for _, k in r['a_hits'])
    C = sum(h['count'] for h in r['c_hits'])
    BK = sum(h['count'] for h in r['book_hits'])
    print('%-10s %-4s 汉字%5d A%2d C%3d 本书%3d 指纹分%5.1f/千字' % (
        name, tag, r['n'], A, C, BK, r['per_k']))
    for x in issues:
        print('    · ' + x)
    if r['a_hits']:
        print('    A: ' + '、'.join('%s×%d' % (w, k) for w, k in r['a_hits'][:8]))
    top = sorted(r['c_hits'], key=lambda x: -x['count'])[:3]
    if top:
        print('    C: ' + '、'.join('%s×%d' % (h['name'], h['count']) for h in top))
    if r['book_hits']:
        print('    本书: ' + '、'.join('%s×%d' % (h['name'], h['count'])
                                     for h in sorted(r['book_hits'], key=lambda x: -x['count'])[:4]))


def baseline(paths, c=None):
    """A3 校准模式：输出 B 级各组/万能动作/C 级/本书栏的 per_k 分布（p50/p90/max），
    供分组阈值校准用。用法：python3 tools/deslop.py --start 285 --end 340 --baseline"""
    c = c or cfg()
    rows = []
    for p in paths:
        t = open(p, encoding='utf-8').read()
        r = analyze(t, c)
        n = max(1, r['n'])
        row = {'path': os.path.basename(p), 'n': r['n'], 'per_k': r['per_k'],
               'a': sum(k for _, k in r['a_hits'])}
        for g, v in r['b_groups'].items():
            row['B:' + g] = v['per_k']
        row['B:万能动作'] = round(r['b_action'] / n * 1000, 2)
        for h in r['c_hits']:
            row['C:' + h['name']] = round(row.get('C:' + h['name'], 0) + h['count'] / n * 1000, 2)
        bk = sum(h['count'] for h in r['book_hits'])
        row['本书栏'] = round(bk / n * 1000, 2)
        rows.append(row)
    keys = ['per_k', 'a', 'B:万能动作', '本书栏'] + ['B:' + g for g in B_GROUPS] \
        + sorted({k for r in rows for k in r if k.startswith('C:')})
    print('校准基线（%d 章，per_k）' % len(rows))
    print('%-14s %8s %8s %8s %8s' % ('指标', 'p50', 'p90', 'max', '非零章'))
    for k in keys:
        vals = sorted(r.get(k, 0) for r in rows)
        nz = sum(1 for v in vals if v > 0)
        p50 = vals[len(vals) // 2]
        p90 = vals[int(len(vals) * 0.9)] if len(vals) > 1 else vals[0]
        print('%-14s %8.2f %8.2f %8.2f %8d' % (k, p50, p90, vals[-1], nz))
    print('建议组阈值 = max(外部初值, p90×1.2)，写入 config deslop.b_scale_overrides')
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('files', nargs='*')
    ap.add_argument('--start', type=int)
    ap.add_argument('--end', type=int)
    ap.add_argument('--md')
    ap.add_argument('--baseline', action='store_true',
                    help='A3 校准模式：输出 B/C/本书栏 per_k 分布')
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
        print('没有可检查的草稿')
        return 2
    if a.baseline:
        baseline(paths, c)
        return 0
    rows = []
    for p in paths:
        t = open(p, encoding='utf-8').read()
        r = analyze(t, c)
        r['path'] = p
        rows.append(r)
        fmt(r, os.path.basename(p).replace('.md', ''))
    bad = [r for r in rows if verdict(r, c)[0] == 'WARN']
    print('汇总：%d 章，WARN %d 章' % (len(rows), len(bad)))
    if a.md:
        with open(a.md, 'w', encoding='utf-8') as f:
            f.write('# AI 指纹报告 v5\n\n| 章 | 汉字 | A级 | C级 | 本书栏 | 指纹分/千字 | 判定 |\n|---|---|---|---|---|---|---|\n')
            for r in rows:
                tag, iss = verdict(r, c)
                f.write('| %s | %d | %d | %d | %d | %.1f | %s |\n' % (
                    os.path.basename(r['path']), r['n'],
                    sum(k for _, k in r['a_hits']),
                    sum(h['count'] for h in r['c_hits']),
                    sum(h['count'] for h in r['book_hits']), r['per_k'], tag))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
