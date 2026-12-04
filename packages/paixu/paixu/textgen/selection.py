#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按指纹选子集：让「整组」的分布靠近目标，而不是逐句打分。

为什么不能逐句打分：单句的分布统计量（字种、虚词率）几乎全是噪声；
真正要对齐的是**组级**的句长直方图与标点比例。所以这里做的是分层配额：
先按目标指纹的句长直方图分配名额，再在每个桶里随机取 —— 简单、可解释、
不会把某一类句子挤掉。

这也是 DSIR（重要性重采样）的简化版：DSIR 在 n-gram 特征上算目标/候选的
概率比，再按权重抽样；我们用「长度桶 + 标点」这个低维特征做同样的对齐，
因为指纹本身就只存这些统计量。子集选完再用 `--fingerprint-compare` 验距离。
"""

from __future__ import annotations

import random
from typing import Any, Dict, List, Sequence, Tuple

from .fingerprint import BUCKETS, distance, measure


def _bucket(text: str) -> int:
    size = len(text)
    for position, (low, high) in enumerate(BUCKETS):
        if low <= size < high:
            return position
    return len(BUCKETS) - 1


def _allocate(target_hist: Sequence[float], total: int) -> List[int]:
    """最大余数法分配名额，保证总和 = total。"""
    shares = list(target_hist) if target_hist else [1 / len(BUCKETS)] * len(BUCKETS)
    raw = [share * total for share in shares]
    quotas = [int(value) for value in raw]
    remainder = total - sum(quotas)
    order = sorted(range(len(raw)), key=lambda position: raw[position] - quotas[position], reverse=True)
    for position in order[:remainder]:
        quotas[position] += 1
    return quotas


def select(
    texts: Sequence[str],
    target_features: Dict[str, Any],
    count: int,
    *,
    seed: int = 0,
) -> Tuple[List[str], Dict[str, Any]]:
    """从候选里选 ``count`` 条，使句长直方图贴近目标。"""
    if count <= 0 or not texts:
        return [], {"before": len(texts), "after": 0}
    buckets: Dict[int, List[str]] = {position: [] for position in range(len(BUCKETS))}
    for text in texts:
        buckets[_bucket(text)].append(text)
    rnd = random.Random(seed)
    for rows in buckets.values():
        rnd.shuffle(rows)
    quotas = _allocate(target_features.get("length_hist") or [], count)

    chosen: List[str] = []
    deficit = 0
    for position, quota in enumerate(quotas):
        take = min(quota, len(buckets[position]))
        chosen.extend(buckets[position][:take])
        deficit += quota - take
    # 名额没填满：从还有剩余的桶里按「离目标最近的桶」补
    if deficit:
        leftovers = [
            (position, text)
            for position, rows in buckets.items()
            for text in rows[quotas[position] :]
        ]
        rnd.shuffle(leftovers)
        chosen.extend(text for _position, text in leftovers[:deficit])

    before = measure(texts)
    after = measure(chosen) if chosen else {}
    before_score, _ = distance(before, target_features)
    after_score, _ = distance(after, target_features)
    return chosen, {
        "before": len(texts),
        "after": len(chosen),
        "distance_before": before_score,
        "distance_after": after_score,
        "hist_before": before.get("length_hist"),
        "hist_after": after.get("length_hist"),
        "hist_target": target_features.get("length_hist"),
    }


def summarize(info: Dict[str, Any]) -> str:
    return (
        f"指纹选样: {info['before']} → {info['after']} 条，"
        f"分布距离 {info['distance_before']:.3f} → {info['distance_after']:.3f}"
    )
