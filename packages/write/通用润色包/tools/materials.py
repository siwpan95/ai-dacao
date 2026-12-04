#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""materials.py —— 素材库（v8.3）

公文写作的七步法里，第二步是「搜」：搜自己的电脑、搜单位旧材料、搜网上能启发思路的东西，
建个文件夹统统放进去；第三步才是「搭」框架。我们这套流水线一直从「搭」开始——
brief 的事实清单只从**本章原稿**里抽，没有去翻前文怎么写同一个物件、同一个场景。

这个工具补的就是「搜」：拿本章的物件与地点，去语料库里找前文的写法样本，
再把 docs 里相关的技法与教训一并列出来。素材占得越广，写的时候越省力。

用法
    python3 tools/materials.py 372
    python3 tools/materials.py 372 --write       # 写入 materials/ch372.md
    python3 tools/materials.py 372 --top 20      # 抽 20 个词

语料来源：config 的 corpus_dirs（默认 = draft_dir + src_dir）。
没有语料时只出「本章词表」，并提示先铺语料。
"""
import os
import re
import sys
import json
import glob
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from paths import D as _D
import brief as B

HAN = re.compile(r'[\u4e00-\u9fff]')
STOP = set('的了着是不在有个这那他她我你也就都和说又还只把被从对与及其之为以于而则但若因所以'
           '一二三四五六七八九十点上下里外前后中处样么呢吧啊很再已经过去来去会能要想得地'
           '第到看第向里外来对很太没无有样边头之其以于而则但若因所为又还只就都也很太不'
           '时年月日天上一二三四五六七八九十零两')
SENT = re.compile(r'[。？！]')


def cfg():
    return B.cfg()


def src_text(ch, c):
    return B.src_text_for(ch, c.get('src_dir', _D('uploads')))


def keywords(text, top=15, extra=None):
    """抽高频双字词：2-gram 去停用字，出现≥2 次。中文不装分词器时够用。"""
    body = ''.join(HAN.findall(text))
    cnt = {}
    for i in range(len(body) - 1):
        w = body[i:i + 2]
        if any(ch in STOP for ch in w):
            continue
        cnt[w] = cnt.get(w, 0) + 1
    items = [(w, n) for w, n in cnt.items() if n >= 2]
    items.sort(key=lambda x: (-x[1], x[0]))
    out = items[:top]
    if extra:
        # 人工补的词排在最前，按原文出现次数计
        seen = {w for w, _ in out}
        for w in extra:
            n = body.count(w)
            if w and w not in seen and n > 0:
                out.insert(0, (w, n))
    return out


def corpus_files(c, ch):
    """语料 = corpus_dirs 下的 md/txt，排除本章。"""
    dirs = c.get('corpus_dirs') or [c.get('draft_dir', _D('draft')),
                                    c.get('src_dir', _D('uploads'))]
    out = []
    for d in dirs:
        for p in glob.glob(os.path.join(d, '*.md')) + glob.glob(os.path.join(d, '*.txt')):
            if re.search(r'第\s*0*%d\s*章' % ch, os.path.basename(p)):
                continue
            out.append(p)
    return sorted(set(out))


def sentences(text):
    ps = [x.strip() for x in text.split('\n') if x.strip()]
    out = []
    for p in ps:
        if p.startswith('#'):
            continue
        for s in SENT.split(p):
            s = s.strip()
            if 8 <= len(HAN.findall(s)) <= 60:
                out.append(s)
    return out


def find_samples(words, files, per=2, cap=24):
    hits = {}
    for p in files:
        try:
            t = open(p, encoding='utf-8').read()
        except Exception:
            continue
        for s in sentences(t):
            for w in words:
                if w in s:
                    lst = hits.setdefault(w, [])
                    if s not in lst and len(lst) < per:
                        lst.append(s)
    # 只留有样本的，按样本数排
    return [(w, v) for w, v in hits.items() if v][:cap]


def doc_index(words):
    """docs 里命中这些词的条目（技法、教训）。"""
    out = []
    ddir = os.path.join(ROOT, 'docs')
    for fn in ('02-技法库.md', '06-实战教训.md'):
        p = os.path.join(ddir, fn)
        if not os.path.exists(p):
            continue
        title = ''
        for line in open(p, encoding='utf-8'):
            line = line.rstrip('\n')
            if line.startswith('#'):
                title = line.lstrip('#').strip()
                continue
            hit = [w for w in words if w in line]
            if hit:
                out.append((fn.split('-')[0], title, hit[:3], line.strip()[:40]))
    return out[:12]


def build(ch, top=15, extra=None):
    c = cfg()
    src = src_text(ch, c)
    if not src:
        return None
    words = [w for w, n in keywords(src, top, extra)]
    files = corpus_files(c, ch)
    samples = find_samples(words, files)
    idx = doc_index(words)
    L = ['# 素材卡 · 第 %d 章' % ch, '',
         '> 公文七步法的第二步是「搜」。这张卡只做「搜」：本章的物件去前文找写法，'
         '再翻一遍技法与教训。看到合用的，抄进草稿的对应单元，不要另起段。', '',
         '## 一、本章要查的物件与地点（自动抽的前 %d 个高频词）' % top, '',
         '　'.join('%s(%d)' % (w, n) for w, n in keywords(src, top, extra)) or '（无）', '',
         '## 二、前文怎么写同一个物件', '']
    if not files:
        L += ['（语料库为空：corpus_dirs 里没有别的稿子。先把已写的章节放进 draft/ 或 uploads/，'
              '这一节才有东西。）']
    elif not samples:
        L += ['（搜了 %d 个语料文件，没有命中。）' % len(files)]
    else:
        L += ['| 物件 | 前文写法 |', '|---|---|']
        for w, v in samples:
            L.append('| %s | %s |' % (w, '　／　'.join(x[:38] for x in v)))
    L += ['', '## 三、技法与教训索引（docs 里命中这些词的条目）', '']
    if idx:
        for tag, title, hit, line in idx:
            L.append('- [%s] %s —— 命中「%s」：%s' % (tag, title, '、'.join(hit), line))
    else:
        L += ['（无命中）']
    L += ['', '## 四、怎么用这张卡', '',
          '1. 二节的样本只作**语气与细节密度**的参照，不许整句搬（跨章 18 字重复 gate 会抓）。',
          '2. 三节的技法条目是提醒，不是要求；本章用不上就空着。',
          '3. 搜到的东西放不进骨架单的单元里，就说明这一章不需要它——占有素材不等于全用。']
    return '\n'.join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ch', type=int)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--top', type=int, default=15)
    ap.add_argument('--words', help='人工指定要查的词，逗号分隔，优先于自动抽取')
    a = ap.parse_args()
    extra = [x.strip() for x in a.words.split(',') if x.strip()] if a.words else None
    md = build(a.ch, a.top, extra)
    if not md:
        print('原稿里没有第 %d 章' % a.ch)
        return 2
    if a.write:
        d = os.path.join(ROOT, 'materials')
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, 'ch%d.md' % a.ch)
        open(p, 'w', encoding='utf-8').write(md)
        print('已写入 %s' % p)
    else:
        print(md)
    return 0


if __name__ == '__main__':
    sys.exit(main())
