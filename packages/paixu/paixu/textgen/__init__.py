#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""``paixu.textgen``：内容库驱动的随机文案生成。

公共 API::

    from paixu.textgen import load_content, validate, Renderer
    pack = load_content([Path("content")], output_dirs=[Path("output")])
    validate(pack)
    print(Renderer(pack, seed=42).render())

命令行::

    python -m paixu.textgen -n 5
    paixu-textgen -n 5

注意：本模块只依赖标准库 + 可选 PyYAML。``import paixu`` 不会连带导入它，
所以没装 PyYAML 的用户用 ``paixu`` 排序依然一切正常。
"""

from __future__ import annotations

from .loader import load_content, load_pack, load_text_dir, load_text_slot, merge_packs
from .models import (
    Entry,
    Modifier,
    Pack,
    SlotDef,
    Template,
    ordered_refs,
    ordered_slots,
    parse_refs,
    parse_slots,
)
from .renderer import Renderer, RenderError
from .sampler import weighted_choice
from .validator import ContentError, find_cycles, validate

__all__ = [
    "ContentError",
    "Entry",
    "Modifier",
    "Pack",
    "RenderError",
    "Renderer",
    "SlotDef",
    "Template",
    "find_cycles",
    "load_content",
    "load_pack",
    "load_text_dir",
    "load_text_slot",
    "merge_packs",
    "ordered_refs",
    "ordered_slots",
    "parse_refs",
    "parse_slots",
    "validate",
    "weighted_choice",
]
