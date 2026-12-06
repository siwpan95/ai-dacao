"""反馈样本筛选：feedback 双入口的唯一事实源（2026-12-06 复核修复）。

背景（复核 2.1）：`_stage_feedback`（pipeline 内）与 `peasy_service.add_feedback`
（`main.py feedback` CLI）曾是两条独立实现，且后者 `role="bad"` 只改写出 label、
不改筛选——等于把 top/audit 的好样本标成 bad，`preferences.jsonl` 若取它会教反 DPO。

本模块的纪律：
- **筛选与 label 同源**：选谁与标什么由同一个函数决定，不允许调用方各写一套；
- good 与 bad 的判据互斥：good 要求 `role in (accept, top)` 且 `p_good >= 0.8`；
  bad 要求 `role in (reject, negative)` 或 `role == audit` 且 `p_good <= 0.4`；
  **同一 role 不可能同时进两个集合**（audit 例外：仅当 p_good 低才进 bad）；
- 空池如实返回空列表，不拿别的东西凑数。
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List

GOOD_ROLES = ("accept", "top")
BAD_ROLES = ("reject", "negative")
GOOD_MIN = 0.8
BAD_MAX = 0.4


def _p_good(row: Dict[str, Any]) -> float:
    try:
        return float(row.get("p_good") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def select_feedback(rows: Iterable[Dict[str, Any]], role: str = "good",
                    limit: int = 0) -> List[Dict[str, Any]]:
    """按 role 选样本。limit=0 表示不截断（pipeline 全量回流）。

    role 只接受 good / bad；任何其它值抛 ValueError——不做「悄悄当 good」的兜底。
    """
    if role not in ("good", "bad"):
        raise ValueError(f"role 只支持 good/bad，收到：{role}")
    picked: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        current = str(row.get("role") or "")
        score = _p_good(row)
        if role == "good":
            ok = current in GOOD_ROLES and score >= GOOD_MIN
        else:
            ok = (current in BAD_ROLES and score <= BAD_MAX) or (
                current == "audit" and score <= BAD_MAX)
        if ok:
            picked.append(row)
    picked.sort(key=_p_good, reverse=(role == "good"))
    if limit and limit > 0:
        picked = picked[:limit]
    return picked


def label_of(role: str) -> str:
    """label 由 role 单一决定，禁止调用方另行覆盖。"""
    if role not in ("good", "bad"):
        raise ValueError(f"role 只支持 good/bad，收到：{role}")
    return role


__all__ = ["select_feedback", "label_of", "GOOD_ROLES", "BAD_ROLES", "GOOD_MIN", "BAD_MAX"]
