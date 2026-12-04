#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""示例链路第一步：把 lists/ 的词表用 paixu 排一遍，写到 output/。

为什么要有这个脚本：`paixu` 的交互模式要求 stdin 是终端（它怕抢走管道输入），
所以「批量排一个目录」在脚本/CI 里得直接调 API。这里就是那十行胶水。

用法::

    python examples/textgen/sort_lists.py
    python -m paixu.textgen --output-dir examples/textgen/output
"""

from __future__ import annotations

import sys
from pathlib import Path

from paixu.core import SortOptions, sort_lines

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "lists"
TARGET = HERE / "output"


def main() -> int:
    if not SOURCE.is_dir():
        print(f"找不到词表目录: {SOURCE}", file=sys.stderr)
        return 1
    TARGET.mkdir(exist_ok=True)

    files = sorted(SOURCE.glob("*.txt"))
    if not files:
        print(f"{SOURCE} 里没有 .txt 词表", file=sys.stderr)
        return 1

    for path in files:
        lines = path.read_text("utf-8-sig").splitlines()
        ordered = sort_lines(lines, SortOptions())
        (TARGET / path.name).write_text("\n".join(ordered) + "\n", encoding="utf-8")
        print(f"{path.name}: {len(ordered)} 条 -> output/{path.name}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
