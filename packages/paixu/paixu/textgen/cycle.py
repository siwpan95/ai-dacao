#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自动循环：生成 → 切碎 → 回灌 → 再生成。

这是「脚本自动机（原始版）」的引擎。它的形状是一个闭环：

    input → paixu → output/内容库 → 脚本 → 粉碎机 → input → …

**它必须有两个停止条件，否则就是彭罗斯阶梯** —— 看着一直在上升，其实原地打转：

1. **压力开关（关）**：库存到 ``target`` 就停。这是「够用了」的判据。
2. **饱和停止**：连续 ``window`` 圈净新增低于 ``threshold`` 就停。这是「榨干了」的判据。

只按 ① 会无限生成（库存永远能涨一两条），只按 ② 会跑到天荒地老（低质量碎片也能凑数）。
两者配对，才是可停的自动机。

调研依据（docs/plans/2026-12-03-automaton-loop.md §6）：
- 递归自生成会**模型坍塌**（Nature 2024：熵减、尾部丢失、方差漂移）→
  所以每圈只**新增**碎片、绝不替换已有库存，原始素材永远保留；
- 饱和门控（saturating gating）用「净新增 < 阈值」判停，而不是总量；
- cut-up 技法说明切割提高熵，但熵过高即噪声 → 过滤层（splitter.usable）是必需的。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

from . import splitter


@dataclass
class CycleReport:
    """一圈的结果；``stop`` 只在最后一圈上非空。"""

    cycle: int
    generated: int
    candidates: int
    added: int
    total: int
    stop: str = ""      # "" | "target" | "saturated" | "cycles"

    def line(self) -> str:
        tail = ""
        if self.stop == "target":
            tail = "（库存达标，停）"
        elif self.stop == "saturated":
            tail = "（新增枯竭，停）"
        elif self.stop == "cycles":
            tail = "（圈数用完）"
        return (
            f"第 {self.cycle} 圈：生成 {self.generated} 条，切出候选 {self.candidates} 个，"
            f"新增 {self.added} 条，库存 {self.total} 条{tail}"
        )


def run_cycles(
    build: Callable[[int], Tuple[object, object]],
    *,
    cycles: int,
    count: int,
    feed_dir: Path,
    slot: str,
    target: int = 0,
    saturation: bool = True,
    threshold: int = 2,
    window: int = 2,
    limit: int = 200,
    on_cycle: Optional[Callable[[CycleReport, list], None]] = None,
) -> List[CycleReport]:
    """跑循环；``build(cycle)`` 每次返回 ``(pack, renderer)``，且必须重新加载内容。

    两个「必须」：

    - **必须重新加载**：上一圈落盘的碎片只有重新读盘后才进得了候选池；
    - **必须换随机序列**：同一个 seed 每圈重置，第 2 圈起会抽出一模一样的句子，
      循环就静止了（比原地打转更糟：完全不动）。种子按圈递增，整轮仍可复现。
    """
    reports: List[CycleReport] = []
    added_history: List[int] = []

    for index in range(1, max(1, cycles) + 1):
        pack, renderer = build(index)
        items = renderer.batch_items(count)  # type: ignore[attr-defined]
        texts = [item["text"] for item in items]

        candidates = splitter.extract(texts)
        added, total = splitter.feed_fragments(feed_dir, slot, candidates, limit=limit)
        report = CycleReport(
            cycle=index,
            generated=len(items),
            candidates=len(candidates),
            added=added,
            total=total,
        )
        added_history.append(added)
        if on_cycle is not None:
            on_cycle(report, items)
        reports.append(report)

        if target and total >= target:
            report.stop = "target"
            break
        if saturation and splitter.saturation_reached(added_history, threshold, window):
            report.stop = "saturated"
            break
        if index == cycles:
            report.stop = "cycles"

    return reports


def summarize(reports: Sequence[CycleReport]) -> List[str]:
    """循环结束后的总结行。"""
    if not reports:
        return ["没有跑任何一圈"]
    last = reports[-1]
    reasons = {
        "target": "库存达标",
        "saturated": "新增枯竭",
        "cycles": "圈数用完",
    }
    reason = reasons.get(last.stop, "未知")
    return [
        f"循环结束：{len(reports)} 圈，库存 {last.total} 条，原因：{reason}",
        "提示：库存是**只增不减**的（原始素材永远保留）；碎片入库前已按长度/虚词/去重过滤。",
    ]
