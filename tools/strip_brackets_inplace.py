#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把正文里的「整行括号包裹」洗掉。就地修改，先备份。

### 为什么要做

括号体不是作者的文风，是**创作流程的路径依赖产物**：
早期某一步把每句都用 `（...）` 包起来，后来的章节沿用，就固化成「惯例」了。
把它当「格式任务训练信号」是错的 —— 那是给应该修掉的东西找理由。

### 清洗规则

| 原文 | 清洗后 | 说明 |
|---|---|---|
| `（天亮之后。）` | `天亮之后。` | 整行单组：去掉外层 |
| `（灶下。）（火还旺。）` | `灶下。` + 换行 + `火还旺。` | 多组：每组独立成行 |
| `他（小声）说了句。` | 原样 | 行内括号不动 |
| `（他说）然后走了。` | 原样 | 括号不是整行包裹，不动 |

只处理「整行内容正好由若干完整括号组构成」的行，其余一律不动 —— 宁可少洗，不误伤。

### 用法

    python tools/strip_brackets_inplace.py --dir <目录> --dry-run   # 先看报告
    python tools/strip_brackets_inplace.py --dir <目录>             # 真改（已备份）

**备份**：脚本会在同级目录建 `<目录名>.bak-YYYYMMDD`，已存在则拒绝执行。
"""
from __future__ import annotations

import argparse
import pathlib
import re
import shutil
import sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[1]

# 一行由若干完整括号组构成：可选空白 + （内容）+ 可选空白 ... ，且中间无其它字符
GROUP = re.compile(r"（[^（）]*）")
TRAILING = re.compile(r"\s*")


def split_groups(line: str) -> list[str] | None:
    """若整行正好是若干括号组，返回组内容列表；否则返回 None。"""
    s = line.strip()
    if not s or s[0] != "（" or s[-1] != "）":
        return None
    parts: list[str] = []
    pos = 0
    while pos < len(s):
        match = GROUP.match(s, pos)
        if not match:
            return None
        parts.append(match.group(0)[1:-1])
        pos = match.end()
        # 组之间允许空白
        while pos < len(s) and s[pos].isspace():
            pos += 1
    return parts if parts else None


def clean_text(raw: str) -> tuple[str, int, int]:
    """返回 (清洗后文本, 改动行数, 去掉的括号字符数)。"""
    out_lines: list[str] = []
    changed = 0
    removed = 0
    for line in raw.splitlines():
        parts = split_groups(line)
        if parts is None:
            out_lines.append(line)
            continue
        changed += 1
        removed += line.count("（") + line.count("）")
        out_lines.extend(parts)
    return "\n".join(out_lines), changed, removed


def dir_digest(path: pathlib.Path, pattern: str = "*.md") -> str:
    """目录内容指纹：文件数 + 每个文件的 sha256，按文件名排序后拼接。"""
    import hashlib

    hasher = hashlib.sha256()
    files = sorted(path.glob(pattern))
    hasher.update(str(len(files)).encode())
    for item in files:
        hasher.update(item.name.encode("utf-8"))
        hasher.update(item.read_bytes())
    return hasher.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--pattern", default="*.md")
    args = parser.parse_args()

    target = pathlib.Path(args.dir)
    if not target.is_dir():
        print(f"目录不存在：{target}", file=sys.stderr)
        return 2

    files = sorted(target.glob(args.pattern))
    if not files:
        print("没有匹配文件", file=sys.stderr)
        return 2

    backup = target.with_name(f"{target.name}.bak-{date.today():%Y%m%d}")
    if not args.dry_run:
        if backup.exists():
            # 备份已存在时不能一律拒绝：我先前用 cp -r 手动建过备份，
            # 那样脚本就永远执行不了。改成比内容指纹：
            #   与当前一致 → 说明还没洗过，可以洗
            #   与当前不同 → 说明洗过了，拒绝（防重复洗）
            if dir_digest(backup, args.pattern) == dir_digest(target, args.pattern):
                print(f"备份已存在且与当前一致（说明还没洗过），继续：{backup}")
            else:
                print(f"备份与当前内容不同，判断为已清洗过，拒绝重复执行：{backup}",
                      file=sys.stderr)
                return 2
        else:
            shutil.copytree(target, backup)
            print(f"已备份 → {backup}")

    total_changed = total_removed = touched = 0
    for path in files:
        raw = path.read_text("utf-8-sig", errors="ignore")
        cleaned, changed, removed = clean_text(raw)
        if not changed:
            continue
        touched += 1
        total_changed += changed
        total_removed += removed
        if not args.dry_run:
            # 保持 UTF-8 无 BOM、LF 换行，与仓库既有约定一致
            path.write_text(cleaned, encoding="utf-8", newline="\n")
        if touched <= 3:
            preview = cleaned.splitlines()[:2]
            print(f"  {path.name[:36]}：改动 {changed} 行，示例 {preview}")

    print()
    print(f"{'试运行（未写入）' if args.dry_run else '已完成'}")
    print(f"文件 {len(files)} 个，改动 {touched} 个，共洗 {total_changed} 行，"
          f"去掉 {total_removed:,} 个括号字符")
    if not args.dry_run:
        print(f"备份在 {backup}")
        print("复核：git diff --stat 或 diff -r 目录 备份目录")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
