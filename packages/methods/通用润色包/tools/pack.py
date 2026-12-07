#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pack.py —— 打包（v7.5）

以前每次打包都在命令行里临时写一段 zipfile，容易漏掉 __pycache__ 过滤，
也容易把 brief/、ear/ 这些运行产物装进去。这一步固化成脚本。

用法
    python3 tools/pack.py                 # 版本号从 README 读，输出到工作区
    python3 tools/pack.py --txt           # 同时生成 .zip.txt（知识库只收 txt）
    python3 tools/pack.py --out-dir /tmp  # 换个输出目录

约定
    包名：通用润色包-v{版本}-{YYYYMMDD}.zip
    排除：__pycache__/、brief/、ear/、*.pyc、*.bak、.git/、config.json（生成物，含本机路径）
"""
import os
import re
import sys
import time
import zipfile
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SKIP_DIRS = {'__pycache__', '.git', 'brief', 'ear'}
SKIP_EXT = ('.pyc', '.bak')
# config.json 是 profile.py use 的生成物，含本机绝对路径，打进去只会误导
SKIP_FILES = {'config.json'}


def read_version():
    p = os.path.join(ROOT, 'README.md')
    if not os.path.isfile(p):
        return '0.0'
    head = open(p, encoding='utf-8').read(2000)
    m = re.search(r'版本\s*v?(\d+\.\d+(?:\.\d+)?)', head)
    return m.group(1) if m else '0.0'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--version')
    ap.add_argument('--out-dir', default=os.path.dirname(ROOT))
    ap.add_argument('--txt', action='store_true')
    ap.add_argument('--date', help='包名日期 YYYYMMDD，默认取系统时间（UTC 会差几小时）')
    a = ap.parse_args()

    ver = a.version or read_version()
    day = a.date or time.strftime('%Y%m%d')
    if a.date and len(a.date) == 8 and a.date.isdigit():
        day = a.date
    name = '通用润色包-v%s-%s.zip' % (ver, day)
    out = os.path.join(a.out_dir, name)

    n = 0
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for dp, dn, fn in os.walk(ROOT):
            dn[:] = [d for d in dn if d not in SKIP_DIRS]
            for f in fn:
                if f in SKIP_FILES or f.endswith(SKIP_EXT):
                    continue
                p = os.path.join(dp, f)
                arc = os.path.join(os.path.basename(ROOT), os.path.relpath(p, ROOT))
                z.write(p, arc)
                n += 1

    size = round(os.path.getsize(out) / 1024.0, 1)
    print('%s' % out)
    print('  %d 个文件，%.1f KB，版本 %s' % (n, size, ver))

    if a.txt:
        tp = out + '.txt'
        with open(out, 'rb') as s, open(tp, 'wb') as d:
            d.write(s.read())
        print('  %s（下载后去掉 .txt 再解压）' % tp)
    return 0


if __name__ == '__main__':
    sys.exit(main())
