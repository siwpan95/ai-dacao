"""文本候选的机械筛：括号/引号配对、不以连接符结尾、非章节标题。

`build_dataset.py` 与 `build_gold_candidates.py` 共用。放在单独模块而不是各写一份，
是因为这两处的口径必须一致——训练集用「能进金标的标准」抽样本，才不会出现
「训练样本本身就不合格」的情况。
"""
from __future__ import annotations

PAIRS = [("（", "）"), ("「", "」"), ("“", "”"), ("《", "》"), ("(", ")")]
BAD_TAIL = ("，", "、", "：", "；", "…", "—", "（", "「", "“")
SKIP_HEAD = ("第", "序", "楔子", "尾声", "作者", "——", "*")


def acceptable(text: str) -> bool:
    if any(text.count(left) != text.count(right) for left, right in PAIRS):
        return False
    if text.endswith(BAD_TAIL) or text.startswith(SKIP_HEAD):
        return False
    if text.count("。") + text.count("！") + text.count("？") == 0:
        return False
    return True
