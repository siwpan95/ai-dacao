#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""brief.py —— 先出情报卡，再动笔（v6.3）

问题：331—342 反复出现同一件事——照着原稿的句读扩写，句子被原稿的短句
结构带跑，成稿句长 14—24，比文风卡中位 31.3 低三四成。

解法：不在原稿句读上扩写，先把原稿拆成"事实卡"，再用自己的长句重组。
本工具负责把原稿自动拆成卡，人工只需补"缺口"与"矛盾"两栏。

用法
    python3 tools/brief.py 343                 # 打印一张情报卡
    python3 tools/brief.py 343 --write         # 写入 brief/ch343.md
    python3 tools/brief.py 343 --prev 3        # 附带与前 3 章的重复句提示
"""
import os
import re
import sys
import glob
import argparse
import json

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from paths import D as _D
import metrics as M

HAN = re.compile(r'[\u4e00-\u9fff]')
NUM = M.NUM_TOKEN
VAGUE = ['不知道', '没有说', '想不起', '记不得', '说不清', '没有答', '不明', '未提', '没有见过']
# v6.2 扩写处方：铰链词（转折/动作/停顿）与身体词
HINGE = ['忽然', '却', '但', '才', '终于', '停', '断', '滑', '抖', '落', '碰', '抬', '按', '看', '听', '摸', '撕', '磨', '捏', '翻']
BODY = ['手', '指', '眼', '喉', '膝', '肩', '背', '腕', '舌', '牙', '气', '心', '脚']
DIRS = ['动作分解（把这一下拆成 3—5 个微动作）',
        '感官（光/声/触/温，挑两样写实）',
        '身体反应（呼吸、喉、手、膝，别写情绪词）',
        '潜台词（这一下他心里在算哪一笔账）']
# 通用动作句：人称/身份词起头 + 一串动作 + 动态助词收尾。不绑具体角色名，换书不用改。
ACT = re.compile(r'(他|她|它|那人|这人|老者|少年|弟子|执事|掌柜|先生|姑娘|\w{2,3}(?:子|儿|生|士|夫))[^。？！]{2,18}(了|着|下|起|开|住|回|过)')


def cfg():
    import json
    return json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))


def src_text_for(ch, src_dir):
    pat = re.compile(r'^#{0,3}\s*第\s*0*%d\s*章' % ch)
    for path in sorted(glob.glob(os.path.join(src_dir, '*.md'))):
        lines = open(path, encoding='utf-8-sig').read().split('\n')
        st = None
        for i, l in enumerate(lines):
            if pat.match(l.strip().lstrip('\ufeff')):
                st = i + 1
                break
        if st is None:
            continue
        out = []
        for l in lines[st:]:
            if re.match(r'^#{0,3}\s*第\s*0*\d+\s*章', l.strip()):
                break
            out.append(l)
        return '\n'.join(out)
    return ''


SCENE_HINT = ['时', '日', '夜', '晨', '午', '暮', '晚', '早', '天光', '灯', '申', '酉', '辰', '子', '卯', '刻']


def _scene_blocks(facts):
    """按“场景句”（时间/地点/光线，无人物主语）切块；过小的块并入前块。"""
    blocks, cur = [], []
    for s in facts:
        h = len(HAN.findall(s))
        scene = (h <= 26 and '他' not in s and '她' not in s
                 and any(w in s for w in SCENE_HINT))
        if scene and cur:
            blocks.append(cur)
            cur = [s]
        else:
            cur.append(s)
    if cur:
        blocks.append(cur)
    merged = []
    for b in blocks:
        if merged and len(HAN.findall(''.join(merged[-1]))) < 120:
            merged[-1] = merged[-1] + b
        else:
            merged.append(b)
    return merged or ([facts] if facts else [])


def _fit_units(blocks, lo, hi):
    """把块数收进 [lo, hi]；过多则合并最短相邻对，过少则按句数均分。"""
    def size(b):
        return len(HAN.findall(''.join(b)))
    while len(blocks) > hi and len(blocks) > 1:
        i = min(range(len(blocks) - 1), key=lambda k: size(blocks[k]) + size(blocks[k + 1]))
        blocks[i:i + 2] = [blocks[i] + blocks[i + 1]]
    if len(blocks) < lo and len(blocks) > 1:
        allf = [s for b in blocks for s in b]
        step = max(1, len(allf) // lo)
        cut = [allf[i:i + step] for i in range(0, len(allf), step)]
        blocks = cut[:lo]
    return blocks


def _skeleton_section(c, ch, facts, n):
    """v6.3：把原稿切成 3—6 个场景单元，给每单元字数/句长/段数配额。"""
    try:
        sb = json.load(open(os.path.join(ROOT, 'stylebook.json'), encoding='utf-8'))
    except Exception:
        sb = {}
    bt = sb.get('by_type') or {}
    dr = c.get('drafting') or {}
    lo = int(dr.get('unit_min', 3))
    hi = int(dr.get('unit_max', 6))
    umin = int(dr.get('unit_min_chars', 420))
    tgt = int(c.get('min_han', 3000))
    blocks = _fit_units(_scene_blocks(facts), lo, hi)
    if not blocks:
        return []
    sizes = [max(1, len(HAN.findall(''.join(b)))) for b in blocks]
    tot = float(sum(sizes))
    ws = [max(umin, int(round(tgt * s / tot))) for s in sizes]
    diff = tgt - sum(ws)
    k = 0
    while diff != 0 and ws:
        j = k % len(ws)
        if diff > 0:
            ws[j] += 1
            diff -= 1
        elif ws[j] > umin:
            ws[j] -= 1
            diff += 1
        k += 1
        if k > 5000:
            break
    txt_all = ''.join(facts)
    talkn = len(re.findall(r'他[说问答]|她[说问答]', txt_all))
    whole = 'dialogue' if talkn >= 10 else ''
    L = ['', '## 七、场景骨架单（v6.3：先切单元，再逐单元写足）', '',
         '> 本章目标 **%d** 字，按原稿占比分到 %d 个单元；整章分型 **%s**（他说/她说 %d 次），句长基线取该型。' % (
             tgt, len(blocks), whole or '按单元', talkn),
         '> 顺序：先照本表把每个单元写成**一句话骨架**（50—70 字），单元齐了再展开；展开时不跨单元写。', '',
         '| 单元 | 类型 | 写法 | 原稿字 | 目标字 | 句长≥ | 段数≈ | 必带数字 |',
         '|---|---|---|---|---|---|---|---|']
    for i, b in enumerate(blocks, 1):
        say = sum(1 for s in b if '说' in s) / float(len(b))
        act = sum(1 for s in b if ACT.search(s)) / float(len(b))
        if say >= 0.3:
            typ, mode, key = '对话场', '续集（反应—困境—决定）', 'dialogue'
        elif act >= 0.15:
            typ, mode, key = '动作场', '场景（目标—冲突—结果）', 'action'
        else:
            typ, mode, key = '静场', '续集（反应—困境—决定）', 'still'
        kb = whole or key
        base = float(bt.get(kb, {}).get('sentence', 22.0))
        para = float(bt.get(kb, {}).get('para', 55.0))
        paras = max(2, int(round(ws[i - 1] / para)))
        ns = []
        for s in b:
            for x in NUM.findall(s):
                if x not in ns:
                    ns.append(x)
        L.append('| %d | %s | %s | %d | **%d** | %.0f | %d | %s |' % (
            i, typ, mode, sizes[i - 1], ws[i - 1], base, paras,
            '、'.join(ns[:6]) if ns else '—'))
    L.append('')
    for i, b in enumerate(blocks, 1):
        L.append('- 单元 %d 进：%s ｜ 出：%s' % (i, b[0][:30], b[-1][:30]))
    return L


def _hinge_points(facts, k):
    """按铰链密度取前 k 个落点，保持原稿顺序。"""
    scored = []
    for idx, s in enumerate(facts):
        h = len(HAN.findall(s))
        if h < 6:
            continue
        if ('他' not in s and '她' not in s and not any(b in s for b in BODY)):
            continue
        sc = sum(2 for w in HINGE if w in s) + sum(1 for w in BODY if w in s) + (2 if NUM.search(s) else 0)
        scored.append((sc, idx, s))
    scored.sort(key=lambda x: (-x[0], x[1]))
    picked = scored[:k]
    picked.sort(key=lambda x: x[1])
    return [(idx, s) for _, idx, s in picked]


def _addon_section(c, ch, facts, n):
    """v6.3.1：薄原稿的扩写量分配清单。只加句子，不加平行段，不许并句凑字。"""
    dr = c.get('drafting') or {}
    tgt = int(c.get('min_han', 3000))
    gap = tgt - n
    thin = int(dr.get('thin_src', 1500))
    per = int(dr.get('addon_chars', 55))
    if gap <= 0:
        return ['', '## 八、扩写量分配（v6.3.1）', '', '> 原稿已够长，按七、的单元配额写即可。']
    if n >= thin:
        return ['', '## 八、扩写量分配（v6.3.1）', '',
                '> 原稿 %d 字，缺口 %d：按七、的单元配额分配即可，不必另立清单。' % (n, gap)]
    k = max(8, min(40, int(round(gap / float(per)))))
    pts = _hinge_points(facts, k)
    if not pts:
        return []
    per = int(round(gap / float(len(pts)))) + 1
    L = ['', '## 八、扩写量分配（原稿 %d 字，缺口 %d）' % (n, gap), '',
         '> 原稿不足 %d 字，缺口超过原稿：光靠单元配额会写成稀段，按下面清单逐条补。' % thin,
         '> 纪律：**只加句子，不加平行段；不许用并句拉句长**（并句把节奏拉平，373 因此 CV 0.41、短句 6.2%）。',
         '',
         '| # | 落点（原稿铰链） | 加什么 | 字数 |', '|---|---|---|---|']
    for i, (idx, s) in enumerate(pts, 1):
        L.append('| %d | 第%d条 %s | %s | %d |' % (i, idx + 1, s[:30], DIRS[(i - 1) % 4], per))
    L.append('')
    L.append('合计：%d 处 × 约 %d 字 ≈ %d 字（缺口 %d）' % (len(pts), per, len(pts) * per, gap))
    return L



def brief_data(ch):
    """v7.7：与情报卡同源的结构化输出（批量统计用）。

    不重复拼装 md，只把同一批读数组织成 dict：单元配额、扩写清单、必带数字、
    上一章断法。字段改动时，md 与 json 一起改。
    """
    c = cfg()
    src = src_text_for(ch, c.get('src_dir', _D('uploads')))
    if not src:
        return None
    raw = [x.strip().strip('（）()').strip() for x in src.split('\n') if x.strip()]
    n = len(HAN.findall('\n'.join(raw)))
    facts = [x for x in raw if len(HAN.findall(x)) >= 4]
    nums, seen = [], {}
    for line in facts:
        for x in NUM.findall(line):
            if x not in seen:
                seen[x] = line
                nums.append(x)

    dr = c.get('drafting') or {}
    lo, hi = int(dr.get('unit_min', 3)), int(dr.get('unit_max', 6))
    umin = int(dr.get('unit_min_chars', 420))
    tgt = int(c.get('min_han', 3000))
    blocks = _fit_units(_scene_blocks(facts), lo, hi)
    sizes = [max(1, len(HAN.findall(''.join(b)))) for b in blocks] or [1]
    tot = float(sum(sizes))
    ws = [max(umin, int(round(tgt * s / tot))) for s in sizes]
    diff = tgt - sum(ws)
    k = 0
    while diff != 0 and ws and k < 5000:
        j = k % len(ws)
        if diff > 0:
            ws[j] += 1
            diff -= 1
        elif ws[j] > umin:
            ws[j] -= 1
            diff += 1
        k += 1

    try:
        sb = json.load(open(os.path.join(ROOT, 'stylebook.json'), encoding='utf-8'))
        bt = sb.get('by_type') or {}
    except Exception:
        bt = {}

    units = []
    for i, b in enumerate(blocks, 1):
        say = sum(1 for s in b if '说' in s) / float(max(1, len(b)))
        act = sum(1 for s in b if ACT.search(s)) / float(max(1, len(b)))
        key = 'dialogue' if say >= 0.3 else ('action' if act >= 0.15 else 'still')
        ns = []
        for s in b:
            for x in NUM.findall(s):
                if x not in ns:
                    ns.append(x)
        units.append(dict(idx=i, type=key, src_chars=sizes[i - 1], target=ws[i - 1],
                          sentence=float(bt.get(key, {}).get('sentence', 22.0)),
                          paras=max(2, int(round(ws[i - 1] / float(bt.get(key, {}).get('para', 55.0))))),
                          nums=ns[:8], head=b[0][:30], tail=b[-1][:30]))

    addon = []
    thin = int(dr.get('thin_src', 1500))
    if n < thin and tgt - n > 0:
        kk = max(8, min(40, int(round((tgt - n) / float(dr.get('addon_chars', 55))))))
        pts = _hinge_points(facts, kk)
        if pts:
            per = int(round((tgt - n) / float(len(pts)))) + 1
            for i, (idx, s) in enumerate(pts, 1):
                addon.append(dict(n=i, line=s[:40], dir=DIRS[(i - 1) % 4], chars=per, src_idx=idx + 1))

    hint = _prev_hook_hint(c, ch)
    return dict(ch=ch, book=c.get('book', ''), profile=c.get('_profile', ''),
                src_chars=n, facts=len(facts), gap=max(0, tgt - n), target=tgt,
                nums=nums, units=units, addon=addon, prev_hint=hint[-1] if hint else '')



def _reader_section(c, ch, facts):
    """v8.2：补上七步写作程序的前两步（确定信息、分析读者）。

    芝本秀德《如何高效写作》：确定信息 → 分析读者 → 收集点子 → 写概要 → 草稿 → 推敲 → 修改。
    我们这套流水线是从「写概要」开始的，前两步一直空着——所以出现过高字数、句长达标、
    但这一章到底在说什么没人核对的情况。这里只留三个空，两分钟填完，不自动生成。
    """
    tail = ' '.join(facts[-8:]) if facts else ''
    eh = M.end_hook(tail) if tail else {'hook': '无', 'strength': 0, 'why': ''}
    L = ['', '## 十、本章的一句话与读者反应（动笔前填，两分钟）', '',
         '> 依据：芝本秀德《如何高效写作》七步程序的前两步。工具替不了这两件，只能是人的。', '',
         '1. **一句话**：这一章要说的是什么？用自己的话，不抄原稿：', '',
         '   ：', '',
         '2. **读者反应**：读者读完该有什么反应（追读／松口气／心揪／恍然）：', '',
         '   ：', '',
         '3. **断在哪里**：原稿末几句提示的钩子是「%s·%d」%s；可与 docs/22 的四类对照，'
         % (eh['hook'], eh['strength'], ('（%s）' % eh['why']) if eh.get('why') else ''),
         '   若与上一章同型，换一种断法。', '',
         '   ：']
    return L


def _prev_hook_hint(c, ch):
    """v7.5：拿上一章的断法提醒本章别连用同型（依据 docs/22）。"""
    d = c.get('draft_dir', _D('draft'))
    pre = c.get('chapter_prefix', 'ch')
    for i in range(ch - 1, max(0, ch - 4), -1):
        p = os.path.join(d, '%s%d.md' % (pre, i))
        if os.path.exists(p):
            eh = M.end_hook(open(p, encoding='utf-8').read())
            return ['', '> 上一章（ch%d）断法：钩子[%s·%d]（%s），%s。本章别用同型——同型连用三章读者免疫（docs/22）。'
                    % (i, eh['hook'], eh['strength'], eh.get('why') or '无依据词', eh['kind'])]
    return ['', '> 上一章草稿不在，断法未知；动笔前自己看一眼上一章末段。']


def build_brief(ch, prev=3):
    c = cfg()
    src = src_text_for(ch, c.get('src_dir', _D('uploads')))
    if not src:
        return None
    raw = [x.strip().strip('（）()').strip() for x in src.split('\n') if x.strip()]
    body = '\n'.join(raw)
    n = len(HAN.findall(body))

    facts = [x for x in raw if len(HAN.findall(x)) >= 4]
    nums, seen = [], {}
    for line in facts:
        for x in NUM.findall(line):
            if x not in seen:
                seen[x] = line
                nums.append(x)
    acts = [x for x in facts if ACT.search(x)]
    gaps = [x for x in facts if any(v in x for v in VAGUE)]

    prevs = []
    for i in range(max(1, ch - prev), ch):
        p = os.path.join(c.get('draft_dir', _D('draft')),
                         '%s%d.md' % (c.get('chapter_prefix', 'ch'), i))
        if os.path.exists(p):
            prevs.append((i, open(p, encoding='utf-8').read()))
    dup = []
    for s in [x for x in facts if len(HAN.findall(x)) >= 12]:
        for i, t in prevs:
            if re.sub(r'\s', '', s) in re.sub(r'\s', '', t):
                dup.append((i, s))
                break

    L = ['# 情报卡 · 第 %d 章' % ch, '',
         '> 由 `tools/brief.py` 自动生成，**人工只补「缺口」与「矛盾」两栏**。',
         '> 用法：先看这张卡，再动笔；不要在原稿句读上扩写。', '',
         '## 一、原稿体量', '',
         '| 项 | 值 |', '|---|---|',
         '| 原稿汉字 | %d |' % n,
         '| 原稿行（括号句） | %d |' % len(raw),
         '| 事实句 | %d |' % len(facts),
         '| 动作句 | %d |' % len(acts),
         '| 需扩写量 | 约 %d 字 |' % max(0, 3000 - n), '',
         '## 二、事实清单（按原稿顺序，一行一条）', '']
    for i, x in enumerate(facts[:80], 1):
        L.append('%d. %s' % (i, x))
    if len(facts) > 80:
        L.append('…（另有 %d 条，见原稿）' % (len(facts) - 80))
    L += ['', '## 三、数字清单（保真度依据，一个不许丢）', '',
          '> 每个数字都标了它在原稿哪一句里。写完逐条对照：成稿里这个数在不在、口径一不一样。',
          '']
    if nums:
        L += ['| # | 数字 | 原稿出处 |', '|---|---|---|']
        for i, x in enumerate(nums, 1):
            L.append('| %d | `%s` | %s |' % (i, x, seen[x][:50]))
    else:
        L.append('（本章无数字）')
    L += ['', '## 四、动作句（扩写的主要着手处）', '']
    for x in acts[:30]:
        L.append('- ' + x)
    L += ['', '## 五、缺口（原稿自己没给的，保持模糊，不许补）', '']
    for x in gaps:
        L.append('- `[信息缺口]` ' + x)
    if not gaps:
        L.append('- （原稿未明说"不知道"类；仍需人工看一遍：人名、地名、来路、数目）')
    L += ['', '## 六、与前文重复（≥12 字，出现即改措辞）', '']
    if dup:
        for i, s in dup:
            L.append('- ch%d 已有：%s' % (i, s))
    else:
        L.append('- 无')
    # v6.3 场景骨架单：先切单元，再逐单元写足（取代 v6.2 的『缺口分配』）
    L += _skeleton_section(c, ch, facts, n)
    L += _prev_hook_hint(c, ch)
    L += _reader_section(c, ch, facts)
    L += _addon_section(c, ch, facts, n)
    L += ['', '## 九、动笔顺序（骨架先行，写完不回头补）', '',
          '1. **先写骨架**：按七、的单元，一单元写一句话（50—70 字，含这一单元的账），单元齐了再展开。',
          '2. **一单元一次写足**：按目标字数与句长下限写到位；写完不在段与段之间回头垫段。',
          '3. **放大只发生在铰链**：动作、数字、停顿三处才放大；环境与旧事必须挂在铰链上，不许单独成段。',
          '4. **中途体检**：`python3 tools/firstpass.py %d`，看句长是否到位、有没有『平行垫段嫌疑』。' % ch,
          '5. **不许并句凑字**：句长不够就补句子；并句只降不升，会把节奏拉平（373 的教训）。']
    return '\n'.join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ch', type=int)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--prev', type=int, default=3)
    ap.add_argument('--json', action='store_true', help='输出结构化情报卡（批量统计用）')
    a = ap.parse_args()
    if a.json:
        d = brief_data(a.ch)
        if d is None:
            print('原稿里没有第 %d 章' % a.ch)
            return 2
        print(json.dumps(d, ensure_ascii=False, indent=1))
        return 0
    md = build_brief(a.ch, a.prev)
    if not md:
        print('原稿里没有第 %d 章（检查 src_dir 与章标题）' % a.ch)
        return 2
    if a.write:
        d = os.path.join(ROOT, 'brief')
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, 'ch%d.md' % a.ch)
        open(p, 'w', encoding='utf-8').write(md)
        print('已写入 %s' % p)
    else:
        print(md)
    return 0


if __name__ == '__main__':
    sys.exit(main())
