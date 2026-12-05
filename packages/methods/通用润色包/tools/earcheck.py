#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""earcheck.py —— 耳校（v5.5）

借 ima-podcast 的路子：稿子光用眼睛看，看不出"像不像人话"；
念一遍，读不顺的地方立刻露出来。

本工具做两件事：
1. 把成稿清洗成"朗读稿"（去 markdown、去括号注释、段间空行、长句切分），
   可直接喂给 TTS / 播客；
2. 报三类"念不顺"：
   - 一口气读不完：单句 ≥55 字且无停顿标点；
   - 念不出气口：连续 ≥4 句、每句 <10 字（碎句连发）；
   - 绕口：同段内同一个字出现 ≥3 次做主语/开头（可选提示）。

用法
    python3 tools/earcheck.py 341          # 只体检，打印报告
    python3 tools/earcheck.py 341 --write  # 另写 ear/ch341.txt 朗读稿
"""
import os
import re
import sys
import argparse
from paths import D as _D

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def draft_dir():
    import json
    try:
        c = json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))
        return c.get('draft_dir', _D('draft'))
    except Exception:
        return _D('draft')


HAN = re.compile(r'[\u4e00-\u9fff]')
PAUSE = re.compile(r'[，、；：？！—…]')
SENT = re.compile(r'[^。？！]+[。？！]?')


def load(ch):
    p = os.path.join(draft_dir(), 'ch%d.md' % ch)
    if not os.path.exists(p):
        return None
    return open(p, encoding='utf-8').read()


def clean(text):
    """去标题标记、去括号注释、去 markdown 符号，返回纯正文段落。"""
    paras = []
    for line in text.split('\n'):
        s = line.strip()
        if not s:
            continue
        s = re.sub(r'^#+\s*', '', s)
        s = s.replace('**', '').replace('*', '').replace('>', '')
        s = re.sub(r'[（(][^）)]{0,40}[）)]', '', s)   # 括号注释不念
        s = s.strip()
        if len(HAN.findall(s)) >= 2:
            paras.append(s)
    return paras


def check(paras):
    long_no_pause, runs, cur = [], [], []
    for p in paras:
        for s in SENT.findall(p):
            s = s.strip()
            h = len(HAN.findall(s))
            if h == 0:
                continue
            # 一口气读不完：≥55 汉字且停顿标点少于 2 处
            if h >= 55 and len(PAUSE.findall(s)) < 2:
                long_no_pause.append(s)
            if h < 10:
                cur.append(s)
            else:
                if len(cur) >= 4:
                    runs.append(list(cur))
                cur = []
    if len(cur) >= 4:
        runs.append(list(cur))
    return long_no_pause, runs


def reading_script(paras):
    """朗读稿：一句一段，长句在逗号处已自然断开，段间留空行给 TTS 换气。"""
    out = []
    for p in paras:
        for s in SENT.findall(p):
            s = s.strip()
            if len(HAN.findall(s)) >= 2:
                out.append(s)
    return '\n'.join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ch', type=int)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args()
    t = load(a.ch)
    if t is None:
        print('没有 draft/ch%d.md' % a.ch)
        return 2
    paras = clean(t)
    lp, runs = check(paras)
    han = sum(len(HAN.findall(p)) for p in paras)
    print('第 %d 章 耳校：正文 %d 汉字 / %d 段' % (a.ch, han, len(paras)))
    print('')
    print('一口气读不完（≥55 字且无气口）：%d 处' % len(lp))
    for s in lp[:8]:
        print('  · %s' % (s[:70] + ('…' if len(s) > 70 else '')))
    print('')
    print('碎句连发（≥4 句、每句<10 字）：%d 处' % len(runs))
    for r in runs[:6]:
        print('  · %s' % ''.join(r)[:70])
    print('')
    if not lp and not runs:
        print('结论：念得顺，可直接进 TTS。')
    else:
        print('结论：先把上面几处改到有气口，再进 TTS；改法是在第二个动作前加"，"。')
    if a.write:
        d = os.path.join(ROOT, 'ear')
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, 'ch%d.txt' % a.ch)
        open(p, 'w', encoding='utf-8').write(reading_script(paras))
        print('')
        print('朗读稿已写：%s（可直接接 ima-podcast 单人口播，明宇/小雨音色）' % p)
    return 0


if __name__ == '__main__':
    sys.exit(main())
