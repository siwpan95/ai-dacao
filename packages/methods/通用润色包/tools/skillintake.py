#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""skillintake.py —— 外来 skill 接入评估（v5.8）

别人的 skill 拿进来，先不问"它好不好"，只问两件事：
1. 它把哪件事的纪律写死了（内核）；
2. 本包哪一环缺这个（对接点）。

用法
    python3 tools/skillintake.py --dir /sandbox/workspace/skills
    python3 tools/skillintake.py --zip ~/upload/skills.zip     # 先解到临时目录再扫
    python3 tools/skillintake.py --dir ... --out docs/intake.md
"""
import os
import re
import sys
import glob
import json
import zipfile
import argparse
import tempfile

HAN = re.compile(r'[\u4e00-\u9fff]')

# 能力 → 关键词；命中即认为该 skill 覆盖这项
CAPS = {
    '去重/查重': ['去重', '重复', 'duplicate', 'dedup', '雷同'],
    '溯源/核验': ['溯源', '核验', '真伪', 'verify', 'reference', 'citation', '出处'],
    '结构/大纲': ['大纲', 'outline', '结构', '骨架', 'chapter', '目录'],
    '精读/拆解': ['精读', '拆解', '深读', 'deep read', 'close reading', '解析'],
    '出版/排版': ['排版', '出版', 'publish', 'docx', 'word', '版心', '目录页'],
    '标题/钩子': ['标题', '钩子', 'hook', '爆款', '开头', '转化率'],
    '审校/合规': ['审校', '审查', '合规', '风险', 'review', '条款'],
    '知识整理': ['知识库', '整理', '标签', '分类', '归档', '索引'],
    '写作方法论': ['写作', '润色', '文体', '风格', 'voice', 'tone'],
    '质量门/评估': ['质量', '评分', '评估', 'rubric', 'checklist', '阈值'],
}

# 本包已有的环节，用来判断"缺不缺"
OWN = {
    '去重/查重': 'tools/semidup.py（语义重复召回）',
    '溯源/核验': 'brief.py 数字出处表',
    '结构/大纲': 'brief.py 事实清单',
    '精读/拆解': 'brief.py（原稿拆事实）',
    '出版/排版': 'build.py docx',
    '标题/钩子': 'docs/02 技法十五（断章）',
    '审校/合规': '—— 无',
    '知识整理': '—— 弱（只做入库命名）',
    '写作方法论': 'stylebook + docs/02',
    '质量门/评估': 'gate.py',
}


def parse(path):
    t = open(path, encoding='utf-8-sig', errors='ignore').read()
    m = re.match(r'^---\s*\n(.*?)\n---', t, re.S)
    meta, body = {}, t
    if m:
        lines = m.group(1).split('\n')
        i = 0
        while i < len(lines):
            line = lines[i]
            if ':' in line and not line.startswith((' ', '\t')):
                k, v = line.split(':', 1)
                k, v = k.strip(), v.strip()
                if v in ('>', '|', '>-', '|-'):
                    buf = []
                    i += 1
                    while i < len(lines) and (lines[i].startswith((' ', '\t')) or not lines[i].strip()):
                        buf.append(lines[i].strip())
                        i += 1
                    meta[k] = ' '.join(x for x in buf if x).strip()
                    continue
                meta[k] = v.strip('"\'')
            i += 1
        body = t[m.end():]
    heads = re.findall(r'^#{2,3}\s+(.{2,40})$', body, re.M)
    return meta, body, heads


def caps_of(text):
    low = text.lower()
    hit = []
    for cap, kws in CAPS.items():
        if any(k.lower() in low for k in kws):
            hit.append(cap)
    return hit


def scan(root):
    out = []
    for p in sorted(glob.glob(os.path.join(root, '**', 'SKILL.md'), recursive=True)):
        meta, body, heads = parse(p)
        d = os.path.dirname(p)
        scripts = []
        for sd in ('scripts', 'tools', 'bin'):
            scripts += [os.path.basename(x) for x in glob.glob(os.path.join(d, sd, '*'))
                        if os.path.isfile(x)]
        name = meta.get('name') or os.path.basename(d)
        desc = meta.get('description', '')
        text = desc + ' ' + body[:4000]
        out.append({
            'name': name, 'file': p, 'desc': desc,
            'trigger': meta.get('trigger', ''),
            'heads': heads[:10], 'scripts': scripts[:12],
            'caps': caps_of(text),
            'lines': body.count('\n') + 1,
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir')
    ap.add_argument('--zip')
    ap.add_argument('--out')
    a = ap.parse_args()
    root = a.dir
    tmp = None
    if a.zip:
        tmp = tempfile.mkdtemp()
        with zipfile.ZipFile(a.zip) as z:
            z.extractall(tmp)
        root = tmp
    if not root:
        print('给 --dir 或 --zip')
        return 2
    rows = scan(root)
    if not rows:
        print('没扫到 SKILL.md')
        return 1

    L = ['# 外来 skill 接入评估', '',
         '> 由 `tools/skillintake.py` 生成。只回答两件事：它写死了什么纪律；本包缺不缺。', '']
    for r in rows:
        L.append('## %s' % r['name'])
        L.append('')
        L.append('`%s` ／ %d 行' % (r['file'], r['lines']))
        L.append('')
        if r['desc']:
            L.append('**描述**：%s' % r['desc'][:180])
            L.append('')
        if r['trigger']:
            L.append('**触发**：%s' % r['trigger'][:120])
            L.append('')
        if r['heads']:
            L.append('**正文骨架**：%s' % ' ／ '.join(r['heads'][:8]))
            L.append('')
        if r['scripts']:
            L.append('**脚本**：%s' % '、'.join(r['scripts']))
            L.append('')
        if r['caps']:
            L.append('| 能力 | 本包现状 | 是否值得接 |')
            L.append('|---|---|---|')
            for c in r['caps']:
                own = OWN.get(c, '——')
                verdict = '已有，不接' if own != '—— 无' and not own.startswith('—— 弱') else '**空档，可接**'
                L.append('| %s | %s | %s |' % (c, own, verdict))
            L.append('')
        else:
            L.append('未识别出与本包相关的能力。')
            L.append('')
    md = '\n'.join(L)
    if a.out:
        open(a.out, 'w', encoding='utf-8').write(md)
        print('已写入 %s（%d 个 skill）' % (a.out, len(rows)))
    else:
        print(md)
    if tmp:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
