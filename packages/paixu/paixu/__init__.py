#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""paixu：按拼音排序文本行，剥离行首编号与标点。

公共 API::

    from paixu import SortOptions, sort_lines
    result = sort_lines(["3. 张三", "1. 李四"])

命令行::

    python -m paixu names.txt
    paixu names.txt            # 安装后

随机文案生成器在独立子包 ``paixu.textgen``，这里刻意不导入它 ——
它需要可选的 PyYAML，不该让「只排个名单」的人也背上这个依赖。
"""

from .core import LineRecord, SortOptions, sort_lines, sort_records
from .normalize import (
    normalize_line,
    strip_leading_punctuation,
    strip_number_prefix,
)
from .pinyin import pinyin_available
from .workspace import Workspace

__version__ = "1.44.0"

__all__ = [
    "LineRecord",
    "SortOptions",
    "sort_lines",
    "sort_records",
    "normalize_line",
    "strip_number_prefix",
    "strip_leading_punctuation",
    "pinyin_available",
    "Workspace",
    "__version__",
]
