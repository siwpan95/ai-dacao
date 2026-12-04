#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""加权抽样：``weight`` 出现的相对频率。"""

from __future__ import annotations

import random
from typing import Sequence, TypeVar

T = TypeVar("T")


def weighted_choice(items: Sequence[T], rng: random.Random) -> T:
    """按 ``item.weight`` 加权随机取一个；权重非正的项不参与。

    没有可用权重（全为 0）时退化为等概率 —— 宁可粗糙，也不要抛异常
    打断一整批生成。
    """
    usable = [item for item in items if getattr(item, "weight", 0) > 0]
    if not usable:
        if not items:
            raise LookupError("候选为空，无法抽样")
        return rng.choice(list(items))
    total = sum(item.weight for item in usable)
    point = rng.uniform(0, total)
    upto = 0.0
    for item in usable:
        upto += item.weight
        if point <= upto:
            return item
    return usable[-1]
