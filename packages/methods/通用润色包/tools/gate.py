#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gate.py —— 质量门 v5：把复核从人工搬到代码

三层判定
  HARD  一票否决（不达标 exit 1，build 拒绝出件）
        字数 / 六条风格红线 / 全角括号 / 段末标点 / 超长段
  SOFT  健康度告警（默认只记 WARN，--strict 时升为 HARD）
        句长变异系数 CV、短句占比、单调比、词汇窗口 TTR、最高频字占比、
        二元组熵、分号密度、句式模板密度、跨章整句重复、跨章 4-gram 重合、保真度
  INFO  只报告不下判（对话占比、段落层级、重复清单、批次漂移）

用法
  python3 tools/gate.py --start 321 --end 330
  python3 tools/gate.py --start 321 --end 330 --strict
  python3 tools/gate.py ch330.md ch331.md            # 指定文件
  python3 tools/gate.py --start 321 --end 330 --md /tmp/gate.md --json /tmp/gate.json
退出码：0 全过（含 SOFT 未升硬）；1 有 HARD 失败；2 参数或文件错误。

与 build.py 的关系：build 调 gate.run()，HARD 不过整批拒绝；SOFT 打印在出件前。
"""
import os
import re
import sys
import json
import glob
import argparse
import statistics
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from paths import D as _D

import metrics as M
import deslop as DS
import stylebook as SB

DEF_HARD = {
    'min_han': 3000,
    'avg_sentence': 16,
    'long_ratio': 15,
    'avg_para': 45,
    'max_short_run': 2,
    'tpl_per_k': 3,
    'long_sent_per_500': 1,
    'max_para_han': 160,
    'forbid_fullwidth_paren': True,
}

DEF_SOFT = {
    'cv_min': 0.40,            # 句长变异系数（burstiness）
    'short8_min': 8.0,         # <8 字句占比
    'mono_max': 20.0,          # 相邻句长差<=2 的占比
    'sttr_min': 0.20,          # 1000 字窗口 TTR（中文单字口径）
    'top_share_max': 7.0,      # 最高频单字占比 %
    'bigram_entropy_min': 10.0,
    'semicolon_max': 65.0,     # 分号 / 千字
    'pattern_max_per_k': 8.0,  # 句式模板 / 千字
    'xchapter_sent_max': 3,    # 与其它章重复的 >=18 字整句条数
    'xchapter_ngram_max': 15.0, # 与其它章 8-gram 重合率 %（连续 8 字相同才算套用）
    'fidelity_min': 0.85,      # 原稿数字保留率
}

TPL = ['他数', '他记下', '他记', '三样', '两样', '四样', '五样', '七样',
       '为什么', '因为', '所以', '他不知道', '他不知道的是']


def cfg():
    try:
        with open(os.path.join(ROOT, 'config.json'), encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def thresholds():
    c = cfg()
    hard = dict(DEF_HARD); hard.update(c.get('style', {}) or {})
    hard.update({k: v for k, v in (c.get('hard', {}) or {}).items() if not k.startswith('_')})
    soft = dict(DEF_SOFT); soft.update({k: v for k, v in (c.get('quality', {}) or {}).items() if not k.startswith('_')})
    return hard, soft


# ---------- 单章 ----------

def one(path, hard, soft):
    text = open(path, encoding='utf-8').read()
    m = M.analyze(text)
    ps = m['ps']
    body = m['body']
    n = m['n']

    hard_fail = []
    warn = []

    # HARD：字数
    if n < hard['min_han']:
        hard_fail.append('汉字%d<%d' % (n, hard['min_han']))
    # HARD：六红线
    if m['mean'] < hard['avg_sentence']:
        hard_fail.append('句长%.1f<%d' % (m['mean'], hard['avg_sentence']))
    if m['long25'] < hard['long_ratio']:
        hard_fail.append('长句%.1f%%<%d%%' % (m['long25'], hard['long_ratio']))
    avg_p = sum(m['pl']) / max(1, len(m['pl']))
    if avg_p < hard['avg_para']:
        hard_fail.append('段长%.1f<%d' % (avg_p, hard['avg_para']))
    run = mx = 0
    for x in m['pl']:
        if x <= 8:
            run += 1; mx = max(mx, run)
        else:
            run = 0
    if mx > hard['max_short_run']:
        hard_fail.append('连续短段%d段>%d' % (mx, hard['max_short_run']))
    tpln = sum(1 for p in ps if M.han(p) <= 8 and any(p.startswith(x) for x in TPL))
    tpl = tpln / max(1, n) * 1000
    if tpl > hard['tpl_per_k']:
        hard_fail.append('模板词%.1f/千字>%d' % (tpl, hard['tpl_per_k']))
    need_big = max(1, int(n // 500 * hard['long_sent_per_500']) if hard['long_sent_per_500'] else 1)
    if m['long40'] < need_big:
        hard_fail.append('40字长句%d处<%d处' % (m['long40'], need_big))
    # HARD：括号
    paren = body.count('（') + body.count('）')
    if hard['forbid_fullwidth_paren'] and paren:
        hard_fail.append('全角括号%d' % paren)
    # HARD：版式
    d = m['dur']
    if d['bad_end']:
        hard_fail.append('段末标点异常行%s' % d['bad_end'][:5])
    over = [x for x in d['long_paras'] if x[1] > hard['max_para_han']]
    if over:
        hard_fail.append('超长段%s' % over[:3])

    # SOFT
    flat = (m['cv'] < 0.50 and m['short8'] < soft['short8_min'])
    if flat:
        warn.append('节奏平坦：CV%.2f、短句%.1f%%（并句或改写拉平；人类写作 CV 下限 0.50，见 docs/21）'
                    % (m['cv'], m['short8']))
    else:
        if m['cv'] < soft['cv_min']:
            warn.append('CV%.2f<%.2f（节奏偏匀）' % (m['cv'], soft['cv_min']))
        if m['short8'] < soft['short8_min']:
            warn.append('短句%.1f%%<%.1f%%（缺短促）' % (m['short8'], soft['short8_min']))
    if m['mono'] > soft['mono_max']:
        warn.append('单调比%.1f%%>%.1f%%' % (m['mono'], soft['mono_max']))
    if m['sttr'] < soft['sttr_min']:
        warn.append('TTR%.3f<%.2f' % (m['sttr'], soft['sttr_min']))
    if m['top_share'] > soft['top_share_max']:
        warn.append('最高频字%.1f%%>%.1f%%' % (m['top_share'], soft['top_share_max']))
    if m['bigram_entropy'] < soft['bigram_entropy_min']:
        warn.append('二元熵%.2f<%.1f' % (m['bigram_entropy'], soft['bigram_entropy_min']))
    if m['semicolon'] > soft['semicolon_max']:
        warn.append('分号%.0f/千字>%.0f' % (m['semicolon'], soft['semicolon_max']))
    if m['pattern_per_k'] > soft['pattern_max_per_k']:
        warn.append('句式模板%.1f/千字>%.0f' % (m['pattern_per_k'], soft['pattern_max_per_k']))
    # v5.3：文风卡 diff（SOFT 组）
    ds = DS.analyze(text)
    _sb = SB.load()
    if _sb:
        _talk = len(re.findall(r'[他她]说[，：]', text))
        for x in SB.diff([dict(mean=m['mean'], cv=m['cv'], semi=m['semicolon'],
                               slop=ds['per_k'], talk=_talk, para=avg_p)], _sb)[0]:
            warn.append('文风偏离：' + x)

    # v5-P0：AI 指纹（SOFT 组）
    if ds['per_k'] > float((cfg().get('deslop') or {}).get('score_per_k_max', 35)):
        warn.append('指纹分%.1f/千字>%.0f' % (ds['per_k'], float((cfg().get('deslop') or {}).get('score_per_k_max', 35))))
    if sum(k for _, k in ds['a_hits']) > 0:
        warn.append('A级AI词%d处' % sum(k for _, k in ds['a_hits']))
    if ds['e_hits']:
        warn.append('章末升华词')

    if m['n_p'] and m['dialogue'] < 2:
        pass  # 冷叙事允许零对话，只报告

    # v6.1：目标带（控制限）。不达只报差距，不判死。
    notes = []
    _tg = cfg().get('target') or {}
    if _tg:
        for key, label, cur in (('sentence', '句长', m['mean']),
                                ('long25', '长句%', m['long25']),
                                ('para', '段长', avg_p),
                                ('cv', 'CV', m['cv'])):
            band = _tg.get(key)
            if not band:
                continue
            lo, hi = band
            if cur < lo:
                notes.append('目标带：%s%.1f 低于下限%.1f（差%.1f）' % (label, cur, lo, lo - cur))
            elif cur > hi:
                notes.append('目标带：%s%.1f 高于上限%.1f' % (label, cur, hi))

    # v7.4 反向指标配对：长而平 = 并句痕迹（不是“句长优秀”）
    if _tg.get('sentence') and _tg.get('cv'):
        _hi = _tg['sentence'][1]
        _cvlo = _tg['cv'][0]
        if m['mean'] > _hi and m['cv'] < _cvlo:
            warn.append('并句痕迹：句长%.1f>上限%.0f，CV%.2f<下限%.2f（长而平，疑似并句拉长）'
                        % (m['mean'], _hi, m['cv'], _cvlo))

    eh = M.end_hook(text, rules=(cfg().get('endhook') or {}).get('hook_rules'))

    return dict(path=path, ch=chapter_no(path), endhook=eh, n=n, n_s=m['n_s'], n_p=m['n_p'],
                mean=round(m['mean'], 1), sd=round(m['sd'], 1), cv=round(m['cv'], 2),
                long25=round(m['long25'], 1), avg_p=round(avg_p, 1),
                short8=round(m['short8'], 1), mono=round(m['mono'], 1),
                sttr=round(m['sttr'], 3), top_share=round(m['top_share'], 1),
                bent=round(m['bigram_entropy'], 2), semi=round(m['semicolon']),
                dlg=round(m['dialogue'], 1), pat=round(m['pattern_per_k'], 1),
                tiers=m['tiers'], hard=hard_fail, warn=warn, notes=notes, deslop=ds['per_k'],
                text=text, m=m)


def chapter_no(path):
    b = os.path.basename(path)
    m = re.search(r'(\d+)', b)
    return int(m.group(1)) if m else 0


# ---------- 跨章 ----------

def cross(rows, soft):
    """跨章整句重复 + 4-gram 重合率"""
    sent = {}
    for r in rows:
        for s in re.split(r'[。；！？\n]', r['text']):
            k = re.sub(r'\s', '', s)
            if M.han(s) >= 18:
                sent.setdefault(k, set()).add(r['ch'])
    dup = {k: v for k, v in sent.items() if len(v) > 1}

    grams = {}
    for r in rows:
        grams[r['ch']] = r['m']['_ngrams']
    for r in rows:
        mine = grams[r['ch']]
        hit = 0
        tot = sum(mine.values()) or 1
        for g, c in mine.items():
            if any(g in grams[o] for o in grams if o != r['ch']):
                hit += c
        r['xngram'] = round(hit / tot * 100, 2)
        if r['xngram'] > soft['xchapter_ngram_max']:
            r['warn'].append('跨章8gram重合%.1f%%>%.1f%%' % (r['xngram'], soft['xchapter_ngram_max']))

    for r in rows:
        mine = [k for k, v in dup.items() if r['ch'] in v]
        r['xdup'] = len(mine)
        if len(mine) > soft['xchapter_sent_max']:
            r['warn'].append('跨章整句重复%d条>%d' % (len(mine), soft['xchapter_sent_max']))
    return dup


# ---------- 保真度 ----------

def src_text_for(ch, src_dir):
    """从原稿 md 里截出第 ch 章原文（识别 # 第 N 章）"""
    pat = re.compile(r'^#{0,3}\s*第\s*0*%d\s*章' % ch)
    for path in sorted(glob.glob(os.path.join(src_dir, '*.md'))):
        lines = open(path, encoding='utf-8-sig').read().split('\n')
        start = None
        for i, l in enumerate(lines):
            if pat.match(l.strip().lstrip('\ufeff')):
                start = i + 1
                break
        if start is None:
            continue
        out = []
        for l in lines[start:]:
            if re.match(r'^#{0,3}\s*第\s*0*\d+\s*章', l.strip()):
                break
            out.append(l)
        return '\n'.join(out)
    return ''


VAGUE_Q = ['几个', '三十几个', '十几', '二十几', '几十', '几遍', '几处', '若干', '好些', '一些']


def fidelity(rows, soft, src_dir):
    """数字保真：不只看保留率，给问题码（借参考文献核验的分类法，v5.9）。

        E-MISS  原稿有、成稿无 —— 掉数，最严重
        W-NEW   成稿有、原稿无的多位数 —— 疑似编造，须人核
        W-VAGUE 原稿"三十几个"成稿写死成确数 —— 把模糊补实了
    """
    for r in rows:
        src = src_text_for(r['ch'], src_dir)
        if not src:
            r['fid'] = None
            continue
        # 先把原稿的模糊量结构（"三十几个""十几处"）抹掉再抽数字：
        # numbers_in 会把"三十几个"抽成确数"三十"，若留在 a 里会被当成
        # "必须保留的确数"误报 E-MISS 并拉低保真度。模糊是否被补实由
        # 下面 W-VAGUE 单独判，两件事分开，别混。
        fuzzy_pat = r'[一二三四五六七八九十百千零〇两\d]+几'
        a = M.numbers_in(re.sub(fuzzy_pat, '', src))
        body = re.sub(r'^#*\s*第\s*0*\d+\s*章[^\n]*', '', r['text'], count=1)
        b = M.numbers_in(re.sub(fuzzy_pat, '', body))
        if not a:
            r['fid'] = None
            continue
        keep = len(a & b) / len(a)
        r['fid'] = round(keep, 3)

        miss = sorted(a - b)
        if miss:
            r['warn'].append('E-MISS 数字缺失 %d 个：%s'
                             % (len(miss), '、'.join(miss[:10])))
        new = sorted(x for x in (b - a) if len(x) >= 2)
        if new:
            r['warn'].append('W-NEW 成稿新增多位数：%s（原稿无，须核是否编造）'
                             % '、'.join(new[:10]))
        va = sum(src.count(x) for x in VAGUE_Q)
        vb = sum(r['text'].count(x) for x in VAGUE_Q)
        if va and vb < va * 0.5:
            r['warn'].append('W-VAGUE 原稿模糊量（%d 处）成稿被具体化（%d 处）' % (va, vb))
        if keep < soft['fidelity_min']:
            r['warn'].append('保真度%.2f<%.2f（原稿数字丢了）' % (keep, soft['fidelity_min']))




def pad_check(rows, c):
    """v7.4 垫段率：字数达标但靠加段凑。与原稿二元组覆盖率<阈值的长段占比>25% 即报。"""
    dr = c.get('drafting') or {}
    pmin = float(dr.get('parallel_para_min', 55))
    cmin = float(dr.get('parallel_cover_min', 0.30))
    mhan = int(c.get('min_han', 3000))
    sdir = c.get('src_dir', _D('uploads'))
    for r in rows:
        if r['n'] < mhan:
            continue
        src = src_text_for(r['ch'], sdir)
        if not src:
            continue
        body = re.sub(r'^#*\s*第\s*0*\d+\s*章[^\n]*', '', r['text'], count=1)
        pad = M.pad_ratio(M.paras(body), src, para_min=pmin, cover_min=cmin)
        if pad and pad['ratio'] > 0.25:
            r['warn'].append('垫段率 %d/%d=%.0f%%（与原稿覆盖率<%.2f，字数靠加段凑的）'
                             % (pad['n'], pad['paras'], pad['ratio'] * 100, cmin))


# ---------- 报告 ----------



def fmt_summary(rows):
    """批次诊断汇总：把 WARN 归类计数，看哪几类反复出现。"""
    cnt = {}
    for r in rows:
        for w in r.get('warn', []):
            key = re.split(r'[：:（(]', w)[0].strip()[:18]
            key = re.sub(r'[\d.]+', '#', key).strip()
            cnt.setdefault(key, set()).add(r['ch'])
    if not cnt:
        return '### 诊断汇总\n\n无告警。'
    L = ['### 诊断汇总', '', '| 告警 | 章数 | 章节 |', '|---|---|---|']
    for k, v in sorted(cnt.items(), key=lambda x: (-len(x[1]), x[0])):
        L.append('| %s | %d | %s |' % (k, len(v), '、'.join(str(x) for x in sorted(v))))
    return '\n'.join(L)


def fmt_hooks(rows):
    """批次报告：章末钩子类型分布与强度分布。"""
    cnt = Counter((r.get('endhook') or {}).get('hook', '无') for r in rows)
    st = Counter(int((r.get('endhook') or {}).get('strength', 0) or 0) for r in rows)
    L = ['### 章末钩子', '', '| 类型 | 章数 |', '|---|---|']
    for k, v in cnt.most_common():
        L.append('| %s | %d |' % (k, v))
    L.append('')
    L.append('强度：强 %d／中 %d／弱 %d／无 %d' % (st.get(3, 0), st.get(2, 0), st.get(1, 0), st.get(0, 0)))
    return '\n'.join(L)


def fmt_table(rows):
    L = ['| 章 | 汉字 | 句长 | 句长σ | 段长 | CV | 短句% | 长句% | 分号/千 | 模板/千 | 指纹/千 | 判定 |',
         '|---|---|---|---|---|---|---|---|---|---|---|---|']
    for r in rows:
        verdict = 'FAIL' if r['hard'] else ('WARN' if r['warn'] else 'PASS')
        L.append('| %d | %d | %.1f | %.1f | %.1f | %.2f | %.1f | %.1f | %d | %.1f | %.1f | %s |' % (
            r['ch'], r['n'], r['mean'], r.get('sd', 0), r['avg_p'], r['cv'], r['short8'],
            r['long25'], r['semi'], r['pat'], r.get('deslop', 0), verdict))
    return '\n'.join(L)


def batch_drift(rows, soft, c=None):
    """批次漂移：本批句长中位数 vs 上一批（前 10 章），跌幅 >20% 告警"""
    c = c or cfg()
    if not rows:
        return None
    draft = c.get('draft_dir', _D('draft'))
    pre = c.get('chapter_prefix', 'ch')
    start = min(r['ch'] for r in rows)
    prev = []
    for i in range(max(1, start - 10), start):
        f = os.path.join(draft, '%s%d.md' % (pre, i))
        if os.path.exists(f):
            prev.append(M.analyze(open(f, encoding='utf-8').read())['mean'])
    if len(prev) < 3:
        return None
    cur = statistics.median([r['mean'] for r in rows])
    base = statistics.median(prev)
    drop = (base - cur) / base * 100 if base else 0
    return dict(cur=round(cur, 1), base=round(base, 1), drop=round(drop, 1),
                warn=drop > float(soft.get('drift_max', 20)))


def run(paths, strict=False, md=None, json_out=None, quiet=False):
    hard, soft = thresholds()
    c = cfg()
    rows = [one(p, hard, soft) for p in paths]
    rows = [r for r in rows if r['n'] > 0]
    dup = cross(rows, soft) if len(rows) > 1 else {}
    drift = batch_drift(rows, soft)
    fidelity(rows, soft, c.get('src_dir', _D('uploads')))
    pad_check(rows, c)

    fails = [r for r in rows if r['hard']]
    warns = [r for r in rows if r['warn']]

    if not quiet:
        print('=== 质量门 v5（HARD %d 项 + SOFT %d 项 + AI指纹）===' % (len(hard), len(soft)))
        for r in rows:
            tag = 'FAIL' if r['hard'] else ('WARN' if r['warn'] else 'PASS')
            print('  ch%-4d %-4s 汉字%5d 句长%5.1f σ%5.1f 段长%5.1f CV%.2f 短句%4.1f%% 长句%5.1f%% 分号%3d 模板%4.1f 指纹%5.1f' % (
                r['ch'], tag, r['n'], r['mean'], r.get('sd', 0), r['avg_p'], r['cv'], r['short8'], r['long25'], r['semi'], r['pat'], r.get('deslop', 0)))
            for x in r['hard']:
                print('    ✗ ' + x)
            for x in r['warn']:
                print('    · ' + x)
            for x in r.get('notes', []):
                print('    ◈ ' + x)
            eh = r.get('endhook') or {}
            if eh:
                st = int(eh.get('strength', 0) or 0)
                hk = eh.get('hook') or '无'
                tag = {0: '无钩', 1: '弱', 2: '中', 3: '强'}.get(st, '')
                print('    ◇ 章末：末3句%s，%s，钩子[%s·%s]%s，%s' % (
                    '/'.join(str(x) for x in eh['last3']), eh['kind'], hk, tag,
                    ('（' + eh['why'] + '）') if eh.get('why') else '',
                    ('留口：' + '、'.join(eh['opens'][:3])) if eh['open_ok']
                    else ('留口：钩子' if st >= 2 else '不留口')))
        if drift:
            print('  批次漂移：本批句长中位 %.1f，上一批 %.1f，变动 %.1f%%%s' % (
                drift['cur'], drift['base'], -drift['drop'],
                '  ← 跌幅超阈值，写法在变' if drift['warn'] else ''))
        hooks = [(r['ch'], (r.get('endhook') or {}).get('hook', '无')) for r in rows]
        runs, i = [], 0
        while i < len(hooks):
            j = i
            while j + 1 < len(hooks) and hooks[j + 1][1] == hooks[i][1]:
                j += 1
            if j - i + 1 >= 3:
                runs.append((hooks[i][1], hooks[i][0], hooks[j][0]))
            i = j + 1
        if runs:
            print('  章末钩子连用：' + '；'.join(
                ('%s %d—%d 章' % (h, a, b)) if h != '无' else ('连续无钩 %d—%d 章' % (a, b))
                for h, a, b in runs) + '  ← 同型连用读者免疫，换一种断法')
        if dup:
            print('  跨章 >=18 字整句重复：%d 组' % len(dup))
            for k, v in sorted(dup.items(), key=lambda x: -len(x[1]))[:8]:
                print('    %s  %s' % (sorted(v), k[:44]))
        print('汇总：HARD 失败 %d 章；SOFT 告警 %d 章；共 %d 章' % (len(fails), len(warns), len(rows)))

    if md or json_out:
        os.makedirs(os.path.dirname(md or json_out), exist_ok=True)
    if md:
        with open(md, 'w', encoding='utf-8') as f:
            f.write('# 质量门报告 v4\n\n')
            f.write(fmt_table(rows) + '\n\n')
            f.write(fmt_hooks(rows) + '\n\n')
            f.write(fmt_summary(rows) + '\n\n')
            if dup:
                f.write('## 跨章重复（>=18 字整句）\n\n')
                for k, v in sorted(dup.items(), key=lambda x: -len(x[1])):
                    f.write('- %s %s\n' % (sorted(v), k))
            f.write('\n## 逐章告警\n\n')
            for r in rows:
                if r['hard'] or r['warn']:
                    f.write('### ch%d\n' % r['ch'])
                    for x in r['hard']:
                        f.write('- FAIL %s\n' % x)
                    for x in r['warn']:
                        f.write('- WARN %s\n' % x)
    if json_out:
        slim = []
        for r in rows:
            d = {k: v for k, v in r.items() if k not in ('text', 'm')}
            eh = r.get('endhook') or {}
            d['hook'] = eh.get('hook')
            d['hook_strength'] = eh.get('strength')
            slim.append(d)
        with open(json_out, 'w', encoding='utf-8') as f:
            json.dump(dict(thresholds=dict(hard=hard, soft=soft), rows=slim,
                           cross_dup={','.join(map(str, sorted(v))): k for k, v in dup.items()}, drift=drift),
                      f, ensure_ascii=False, indent=1)

    if fails:
        return 1
    if strict and warns:
        return 1
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('files', nargs='*')
    ap.add_argument('--start', type=int)
    ap.add_argument('--end', type=int)
    ap.add_argument('--strict', action='store_true')
    ap.add_argument('--md')
    ap.add_argument('--json')
    ap.add_argument('--quiet', action='store_true')
    a = ap.parse_args()

    c = cfg()
    draft = c.get('draft_dir', _D('draft'))
    pre = c.get('chapter_prefix', 'ch')
    if a.start:
        end = a.end or a.start
        paths = [os.path.join(draft, '%s%d.md' % (pre, i)) for i in range(a.start, end + 1)]
    else:
        paths = a.files
    paths = [p for p in paths if os.path.exists(p)]
    if not paths:
        print('没有可检查的草稿'); return 2

    # v8.4-r3+：deliver.py 从 config.report_dir 找 gate-*.json。以前不传 --json
    # 就不落报告，deliver 必然"没找到"——这里给一个默认落点：
    #   --start/--end → gate-<start>-<end>.json；文件模式 → gate-<首章>-<末章>.json。
    # 显式传 --json 时完全尊重用户路径，不覆盖。
    if not a.json:
        rep = c.get('report_dir') or _D('reports')
        os.makedirs(rep, exist_ok=True)
        chs = []
        for p in paths:
            base = os.path.basename(p)
            stem = os.path.splitext(base)[0]
            digits = stem[len(pre):] if pre and stem.startswith(pre) else stem
            if digits.isdigit():
                chs.append(int(digits))
        tag = ('%d-%d' % (a.start, a.end or a.start)) if a.start else (
            '%d-%d' % (min(chs), max(chs)) if chs else 'adhoc')
        a.json = os.path.join(rep, 'gate-%s.json' % tag)
    return run(paths, strict=a.strict, md=a.md, json_out=a.json)


if __name__ == '__main__':
    sys.exit(main())
