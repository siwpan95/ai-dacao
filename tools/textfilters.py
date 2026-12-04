"""文本候选的机械筛：括号/引号配对、不以连接符结尾、非章节标题。

`build_dataset.py` 与 `build_gold_candidates.py` 共用。放在单独模块而不是各写一份，
是因为这两处的口径必须一致——训练集用「能进金标的标准」抽样本，才不会出现
「训练样本本身就不合格」的情况。
"""
from __future__ import annotations

import re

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

# 非叙事文件：目录是「正文」，内容却是施工规格 / 台账 / 模板 / 报告。
# 实测 `蜀山/正文/` 的 98 个文件里混着 `_正文施工规格-V3-卷三.md`、`回填台账-卷一.md`、
# `机制台账.md` —— 它们的句子被当成叙事抽进训练集与金标。
# 判定标准只有一条：这条文本会不会出现在读者看到的小说里？
NON_NARRATIVE_MARKERS = (
    "施工规格", "施工单", "台账", "模板", "索引", "报告", "清单", "说明",
    "登记表", "分类表", "审计", "复盘", "指南", "规范", "字段", "契约",
)


def is_narrative_name(path) -> bool:
    """按文件名判断是否为叙事正文。不读内容，只看名字里的用途标记。"""
    name = path.stem
    if name.startswith("_"):
        return False
    return not any(marker in name for marker in NON_NARRATIVE_MARKERS)

# 行内标记：`---# 第 25 章`、`| 表格 |`、`**加粗**`、```代码块``` 都不该进语料。
# 实测里这些是骨架原型第 3 条 `）（---# 第 25 章 背面夜里` 的来源。
_INLINE_MARKERS = ("**", "|", "```", "---", "___", "<!--", "-->")
_CHAPTER = re.compile(r"第\s*[0-9一二三四五六七八九十百千]+\s*[章节回卷]")


def is_narrative_line(line: str) -> bool:
    """行级过滤：判断一行是否为叙事正文。

    与 `acceptable()` 分工：那个管「句子本身的形状」（括号配对、结尾、句末标点），
    这个管「这一行是不是正文」，两者都要过。
    """
    text = line.strip()
    if not text:
        return False
    if text.startswith(("#", "|", ">", "-", "*", "+", "`", "\t")):
        return False
    if any(marker in text for marker in _INLINE_MARKERS):
        return False
    if _CHAPTER.search(text) and len(text) < 40:
        # 「第 25 章」出现在短行里基本是标题；长句里出现可能是正文叙述，放过
        return False
    # 表格行的特征是多个竖线或制表符，已在上面覆盖；这里再挡一类全角序号
    if text[0] in "①②③④⑤⑥⑦⑧⑨⑩":
        return False
    return True
