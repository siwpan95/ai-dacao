#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""skills.py —— skill 触发体检（v5.7）

按 Agent Skills 的三层渐进披露（L1 元数据常驻 / L2 正文按需 / L3 资源延迟）
检查本机每个 SKILL.md 的 description 写得能不能被触发。

只管一件事：**这段描述，模型看了知不知道什么时候该叫我。**

用法
    python3 tools/skills.py                 # 体检全部
    python3 tools/skills.py --dir <目录>     # 指定目录
    python3 tools/skills.py --only 蜀山润色
"""
import os
import re
import sys
import glob
import argparse
from paths import D as _D

# 本包自己的 SKILL.md 也要能体检（2026-12-05）。
# 原 DIRS 只有沙箱路径，本机全是空的 —— 结果连自己的技能都看不见。
PACKAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRS = ['/root/.skills', _D('skills'), PACKAGE]
HAN = re.compile(r'[\u4e00-\u9fff]')


def parse(path):
    try:
        t = open(path, encoding='utf-8-sig').read()
    except Exception:
        return None
    m = re.match(r'^---\s*\n(.*?)\n---', t, re.S)
    meta = {}
    if m:
        lines = m.group(1).split('\n')
        i = 0
        while i < len(lines):
            line = lines[i]
            if ':' not in line or line.startswith((' ', '\t', '#')):
                i += 1
                continue
            k, v = line.split(':', 1)
            k, v = k.strip(), v.strip()
            # YAML 块标量：> 折叠 / | 保留，收后续缩进行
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
    body = t[m.end():] if m else t
    return {'meta': meta, 'body': body, 'lines': body.count('\n') + 1,
            'dir': os.path.dirname(path)}


def check(d):
    meta, body = d['meta'], d['body']
    desc = meta.get('description', '')
    n = len(HAN.findall(desc)) or len(desc.split())
    r = {'n': n, 'issues': [], 'score': 100}

    if not desc:
        r['issues'].append(('F', '没有 description —— 永远不会被触发'))
        r['score'] = 0
        return r
    if n < 30:
        r['issues'].append(('W', '描述太短（%d 字），覆盖不到触发场景' % n))
        r['score'] -= 20
    if n > 260:
        r['issues'].append(('W', '描述过长（%d 字），挤占 L1 预算' % n))
        r['score'] -= 10

    # 祈使式：当…时使用 / 使用此技能当
    if not re.search(r'(当.{0,40}时(使用|用)|Use this skill when|适用于)', desc):
        r['issues'].append(('W', '缺祈使式触发句（"当……时使用"）'))
        r['score'] -= 15
    # 负向边界
    if not re.search(r'(不适用|不要用于|不用于|excluding|not for)', desc):
        r['issues'].append(('W', '缺负向边界（"不适用于……"），容易误触发'))
        r['score'] -= 10
    # 显式触发词
    quotes = re.findall(r'[「“"]([^」”"]{2,20})[」”"]', desc)
    if len(quotes) < 2:
        r['issues'].append(('I', '引号里的触发词少（%d 个），用户换说法可能命中不了' % len(quotes)))
        r['score'] -= 5
    # 正文体量
    if d['lines'] > 500:
        r['issues'].append(('W', '正文 %d 行，超过 500 行建议拆到 references/' % d['lines']))
        r['score'] -= 10
    # L3 资源
    has_ref = any(os.path.exists(os.path.join(d['dir'], x)) for x in ('references', 'scripts', 'assets'))
    if not has_ref:
        r['issues'].append(('I', '无 L3 资源目录（脚本/参考按需加载可省上下文）'))
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', action='append')
    ap.add_argument('--only')
    a = ap.parse_args()
    dirs = a.dir or DIRS
    rows, seen = [], set()
    for dr in dirs:
        # 一级（包根 SKILL.md）与二级（skills/<name>/SKILL.md）都要扫
        found = sorted(glob.glob(os.path.join(dr, 'SKILL.md')))
        found += sorted(glob.glob(os.path.join(dr, '*', 'SKILL.md')))
        for p in found:
            d = parse(p)
            if not d:
                continue
            name = d['meta'].get('name') or os.path.basename(os.path.dirname(p))
            if a.only and a.only not in name:
                continue
            if name in seen:
                continue
            seen.add(name)
            rows.append((name, p, d, check(d)))
    if not rows:
        print('没找到 SKILL.md')
        return 1
    print('%-26s %5s %5s %6s  %s' % ('skill', '字数', '行数', '分', '主要问题'))
    print('-' * 88)
    for name, p, d, r in rows:
        first = r['issues'][0][1] if r['issues'] else 'OK'
        print('%-26s %5d %5d %6d  %s' % (name[:24], r['n'], d['lines'], r['score'], first[:44]))
        if d['meta'].get('trigger'):
            print('%-26s   trigger: %s' % ('', d['meta']['trigger'][:60]))
    print('')
    print('说明：分只反映"能不能被触发"，不反映内容好坏。F=致命 W=该改 I=提示')
    return 0


if __name__ == '__main__':
    sys.exit(main())
