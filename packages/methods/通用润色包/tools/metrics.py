#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""metrics.py —— 文本度量库（v4 新增）

把"看着像不像润过"拆成可算的数。所有 gate 检查共用这里的函数。

设计依据（2026-12 调研）：
  · 编辑学：节奏靠长短句交替，单一句式会"生硬机械"；重复信息互相削弱；
    视角要一致；描写要落在人物能感知的细节上。
  · 文体测量：人类散文句长 σ 大、burstiness 高；AI 文本句长集中在窄带。
    出版散文 TTR 约 0.45–0.57（1000 词窗口标准化）。
  · 中文实操：分号密度过高 = 把长句切成"账本行"；四字格与"这一样/一样"
    高频 = 模板腔；对话缺失 = 只剩叙述账。

用法（库）：
    from metrics import analyze
    m = analyze(text)
"""
import re
import math
from collections import Counter

HAN = re.compile(r'[\u4e00-\u9fff]')
SENT_END = re.compile(r'[。？！]')
NUM_TOKEN = re.compile(r'[0-9]+|[一二三四五六七八九十百千万亿零两〇]{2,}')

# 句式模板（AI 腔 / 账本腔的典型骨架）
PATTERNS = [
    (r'不是[^。？！]{1,12}，?而是', '不是X而是Y'),
    (r'没有[^。？！]{1,12}，?只是', '没有X只是Y'),
    (r'这不是[^。？！]{1,10}，?这是', '这不是X这是Y'),
    (r'[^。？！]{1,10}不是[^。？！]{1,10}，是[^。？！]{1,10}', '不是X，是Y'),
    (r'一样[^。？！]{0,6}一样', '一样…一样'),
    (r'他数[^。？！]{0,10}：', '他数X：'),
    (r'他记下[^。？！]{0,6}', '他记下'),
    (r'这一样[^。？！]{0,8}', '这一样'),
]

DIALOGUE_HINT = re.compile(r'(说，|说：|说。|道，|喊道|问道|答道|开口)')


def han(s):
    return len(HAN.findall(s))


def paras(text):
    return [x.strip() for x in text.split('\n') if x.strip()]


def sentences(para):
    return [s for s in SENT_END.split(para) if han(s) > 0]


def basic(text):
    ps = paras(text)
    body = ''.join(ps)
    ss = []
    for p in ps:
        ss += sentences(p)
    sl = [han(s) for s in ss]
    pl = [han(p) for p in ps]
    n = han(body)
    return dict(n=n, ps=ps, body=body, sl=sl, pl=pl, ss=ss)


def rhythm(sl, n):
    """节奏：方差、变异系数、层级混合、单调比"""
    if not sl:
        return {}
    m = sum(sl) / len(sl)
    sd = math.sqrt(sum((x - m) ** 2 for x in sl) / len(sl))
    cv = sd / m if m else 0
    tiers = [0, 0, 0, 0, 0]  # 极短<8 短8-15 中16-30 长31-45 极长>45
    for x in sl:
        if x < 8:
            tiers[0] += 1
        elif x < 16:
            tiers[1] += 1
        elif x <= 30:
            tiers[2] += 1
        elif x <= 45:
            tiers[3] += 1
        else:
            tiers[4] += 1
    mono = sum(1 for a, b in zip(sl, sl[1:]) if abs(a - b) <= 2)
    return dict(
        mean=m, sd=sd, cv=cv,
        short8=sum(1 for x in sl if x < 8) / len(sl) * 100,
        short10=sum(1 for x in sl if x < 10) / len(sl) * 100,
        long25=sum(1 for x in sl if x >= 25) / len(sl) * 100,
        long40=sum(1 for x in sl if x >= 40),
        tiers=tiers,
        tier_kinds=sum(1 for t in tiers if t > 0),
        mono=mono / max(1, len(sl) - 1) * 100,
    )


def lexical(body, win=1000):
    """词汇：滑动窗口 TTR、hapax、单字集中度、二元组熵"""
    hs = HAN.findall(body)
    if not hs:
        return {}
    # 滑动窗口 stTTR（窗口 win 字，步长 win/2）
    ttrs = []
    step = max(1, win // 2)
    for i in range(0, max(1, len(hs) - win + 1), step):
        seg = hs[i:i + win]
        if len(seg) < win // 2:
            continue
        ttrs.append(len(set(seg)) / len(seg))
    sttr = sum(ttrs) / len(ttrs) if ttrs else len(set(hs)) / len(hs)
    c = Counter(hs)
    hapax = sum(1 for _, v in c.items() if v == 1) / len(c)
    top_share = c.most_common(1)[0][1] / len(hs) * 100
    # 二元字组熵（字级）
    bg = Counter(zip(hs, hs[1:]))
    tot = sum(bg.values())
    ent = -sum((v / tot) * math.log2(v / tot) for v in bg.values()) if tot else 0
    return dict(sttr=sttr, hapax=hapax, top_share=top_share, top_char=c.most_common(3),
                bigram_entropy=ent)


def punct(text, n):
    body = ''.join(paras(text))
    semi = body.count('；')
    comma = body.count('，')
    excl = body.count('！') + body.count('？')
    per_k = lambda x: x / max(1, n) * 1000
    # 逗号串：连续逗号之间字数 > 25 视为长串
    long_clause = 0
    for seg in re.split(r'[。？！；]', body):
        parts = seg.split('，')
        for p in parts:
            if han(p) > 25:
                long_clause += 1
    return dict(semicolon=per_k(semi), comma=per_k(comma), excl=per_k(excl),
                long_clause=per_k(long_clause))


def dialogue(ps):
    d = sum(1 for p in ps if DIALOGUE_HINT.search(p))
    return d / max(1, len(ps)) * 100


def patterns(text, n):
    hits = []
    for pat, name in PATTERNS:
        c = len(re.findall(pat, text))
        if c:
            hits.append((name, c))
    total = sum(c for _, c in hits)
    return dict(pattern_total=total, pattern_per_k=total / max(1, n) * 1000, pattern_detail=hits)


def ngrams(body, k=4):
    hs = ''.join(HAN.findall(body))
    return Counter(hs[i:i + k] for i in range(len(hs) - k + 1))


def self_repeat(text, k=6, minc=3):
    """章内重复：k 字串出现 >= minc 次"""
    hs = ''.join(HAN.findall(text))
    c = Counter(hs[i:i + k] for i in range(len(hs) - k + 1))
    return [(g, v) for g, v in c.most_common(40) if v >= minc]


def durability(text):
    """版式体检：段末标点、超长段、段首雷同"""
    ps = paras(text)[1:]
    bad_end = [i + 2 for i, p in enumerate(ps) if p and p[-1] in '；，、']
    long_p = [(i + 2, han(p)) for i, p in enumerate(ps) if han(p) > 140]
    starts = Counter(p[:3] for p in ps if han(p) >= 6)
    same_start = [(s, v) for s, v in starts.most_common(5) if v >= 6]
    return dict(bad_end=bad_end, long_paras=long_p, same_start=same_start)


def analyze(text):
    b = basic(text)
    n = b['n']
    m = dict(n=n, n_s=len(b['sl']), n_p=len(b['pl']), ps=b['ps'], pl=b['pl'], body=b['body'], sl=b['sl'])
    m.update(rhythm(b['sl'], n))
    m.update(lexical(b['body']))
    m.update(punct(text, n))
    m['dialogue'] = dialogue(b['ps'])
    m.update(patterns(text, n))
    m['dur'] = durability(text)
    m['self_rep'] = self_repeat(text)
    m['_ngrams'] = ngrams(b['body'], 8)
    return m



def bigrams(t):
    s = re.sub(r'[^\u4e00-\u9fff]', '', t)
    return set(s[i:i + 2] for i in range(max(0, len(s) - 1)))


def pad_ratio(ps, src, para_min=55, cover_min=0.30):
    """平行垫段检测（v7.4）：段落与原稿的二元组覆盖率低于阈值、且段落够长。

    368 实测：真扩写覆盖率中位 0.59，事后灌水的垫段 0.12—0.28。
    返回 dict(n=嫌疑段数, paras=参与判断的段数, ratio=占比, items=[(序,cov,字数)])。
    """
    S = bigrams(src or '')
    if not S:
        return None
    sus = []
    for i, p in enumerate(ps, 1):
        h = len(HAN.findall(p))
        if h < para_min:
            continue
        g = bigrams(p)
        if not g:
            continue
        cov = len(g & S) / float(len(g))
        if cov < cover_min:
            sus.append((i, round(cov, 2), h))
    total = max(1, len([p for p in ps if len(HAN.findall(p)) >= para_min]))
    return dict(n=len(sus), paras=total, ratio=len(sus) / float(total), items=sus)


def numbers_in(text):
    """抽取数字字面量（保真度检查用）。

    v7.1 修正一处歧义：'十两笔' 会被正则抽成 '十两'，让 W-NEW 误报「新增多位数 十两」
    （373 实测）。这里对以「两」结尾的匹配看下一个字：若紧跟量词，把「两」还回去，
    只留「十」。只排除明显量词，不碰「两」作重量单位（银/钱/重）的情形。
    """
    QUANT = '笔个页行字处样块条片张枚道声步层格'
    out = set()
    for mt in NUM_TOKEN.finditer(text):
        s = mt.group(0)
        if len(s) > 1 and s.endswith('两'):
            nxt = text[mt.end():mt.end() + 1]
            if nxt in QUANT:
                s = s[:-1]
        if s:
            out.add(s)
    return out


if __name__ == '__main__':
    import sys, json
    t = open(sys.argv[1], encoding='utf-8').read()
    m = analyze(t)
    m.pop('_ngrams', None)
    print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v)
                      for k, v in m.items() if not isinstance(v, (list, dict))},
                     ensure_ascii=False, indent=1))


# ---------- v5-P1：章末断章 ----------
OPEN_MARK = ['还没', '没有', '没来得及', '等', '明日', '下一回', '？', '——', '…', '不知道', '没有答', '没有回', '哪里', '什么', '谁']



# v7.2 章末钩子分类。依据网文断章的四类常用钩子（悬念／时限／信息缺口／物留话未尽）
# 与「钩子要真诚、同型不可连用」两条纪律；强度只给 0—3，不做加权分数。
HOOK_RULES = [
    ('悬念', 3, ['？', '?', '哪里', '什么', '谁', '为什么', '怎么']),
    ('时限', 3, ['明天', '明日', '天亮', '今夜', '三日', '一日', '来得及', '赶不上']),
    ('缺口', 2, ['少', '缺', '空着', '剩下', '不见']),
]


def hook_type(tail_text, kind='其他', rules=None):
    """返回 (类型, 强度 0—3, 依据词)。类型只判一个，按优先级取第一个命中的。

    rules 可由 config.endhook.hook_rules 传入（list of dict 或 tuple），换书可改词表；
    不传则用内置 HOOK_RULES。
    """
    for item in (rules or HOOK_RULES):
        if isinstance(item, dict):
            name, st, words = item.get('name'), item.get('strength', 1), item.get('words', [])
        else:
            name, st, words = item
        hit = [w for w in words if w in tail_text]
        if hit:
            return name, st, hit[0]
    if kind == '话收':
        return '话未尽', 1, '话收'
    return '无', 0, ''


def end_hook(text, tail=200, rules=None):
    """章末三句体检：末3句句长、末句是否短句发力、末200字是否留口"""
    ps = paras(text)
    body = ''.join(ps)
    tail_text = body[-tail:]
    ss = [s for s in SENT_END.split(tail_text) if han(s) > 0]
    last3 = ss[-3:] if len(ss) >= 3 else ss
    lens = [han(s) for s in last3]
    last = lens[-1] if lens else 0
    # 收法判定
    tail_last = ss[-1] if ss else ''
    if re.search(r'(说|问|答|喊|应)[，,：]?$', tail_last) or '“' in tail_last:
        kind = '话收'
    elif re.search(r'(站着|走了|退了|坐下|转身|没有动|没有退|停住)', tail_last):
        kind = '动作收'
    elif re.search(r'(灯|油|灰|纸|案|门|沙|光|火|册)', tail_last):
        kind = '物收'
    else:
        kind = '其他'
    opens = [m for m in OPEN_MARK if m in tail_text]
    hook, strength, why = hook_type(tail_text, kind, rules)
    return dict(last3=lens, last=last, short_ok=last <= 12,
                kind=kind, opens=opens, open_ok=bool(opens),
                hook=hook, strength=strength, why=why)
