"""L0 规范化：去噪、空白、标点口径。

三条纪律（都来自实证或既有口径）：

1. **默认不做 NFKC**。NFKC 会把全角 `（）` 转成半角 `()`，而本仓正文用全角括号做
   排版标记（`通用润色包/tools/count.py` 的 PASS 条件正是「全角括号数 == 0」）。
   默认开 NFKC 会把「要处理的标记」和「已经干净的正文」混为一谈。
2. **每处改动都记账**。`normalize()` 返回 `(text, changes)`，不是静默改字符串 ——
   否则出问题无法回溯是哪一步动了文本。
3. **口径以 `count.py` 为准**，本模块不另立标准。`measure()` 逐项复刻它的算法，
   由 `tools/test_normalize_parity.py` 拿真实文件对拍。
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# 不可见字符：零宽、BOM、方向控制、软连字符。逐类列出而不是用正则区间，
# 因为区间会误伤表情与少数民族文字。
INVISIBLE = (
    "\u200b", "\u200c", "\u200d", "\u200e", "\u200f", "\u2060", "\ufeff",
    "\u202a", "\u202b", "\u202c", "\u202d", "\u202e", "\u2066", "\u2067", "\u2068", "\u2069",
    "\u00ad",
)

HALF_TO_FULL = {
    ",": "，", ";": "；", ":": "：", "?": "？", "!": "！",
}

# 与 count.py 完全一致：汉字范围到 \u9fa5（不含扩展 A 区）
HAN = re.compile(r"[\u4e00-\u9fa5]")
HALF_PUNCT = re.compile(r"[,.?!;:]")
CONT_PUNCT = re.compile(r"[，。！？、；：]{2,}")
CHAPTER = re.compile(r"^第\s*\d+\s*章")

STAGE_ORDER = ("null", "invisible", "whitespace", "width", "punct", "nfkc", "homoglyph")


@dataclass
class Change:
    stage: str
    at: int
    before: str
    after: str

    def __str__(self) -> str:
        return f"{self.stage}@{self.at}: {self.before!r} -> {self.after!r}"


@dataclass
class Profile:
    """规范化档位。默认值就是「中文正文、保守」。

    nfkc / homoglyph 默认关：前者会改全角括号，后者与中文无关。
    """

    name: str = "zh_prose"
    strip_null: bool = True
    strip_invisible: bool = True
    collapse_whitespace: bool = True
    half_to_full_punct: bool = True
    nfkc: bool = False
    homoglyph: bool = False
    extra: dict = field(default_factory=dict)


PROFILES = {
    # 正文：去噪 + 空白规整 + 半角标点转全角，不动括号与字形
    "zh_prose": Profile(),
    # 原始：只去不可见字符（保留一切排版痕迹，用于「原文到底长什么样」的场景）
    "zh_raw": Profile(name="zh_raw", collapse_whitespace=False, half_to_full_punct=False),
    # 纯文本：额外做 NFKC（会改全角括号），供需要 ASCII 化的下游使用
    "ascii": Profile(name="ascii", nfkc=True),
}


def get_profile(value: str | Profile | None) -> Profile:
    if isinstance(value, Profile):
        return value
    if not value:
        return PROFILES["zh_prose"]
    if value not in PROFILES:
        raise KeyError(f"未知规范化档位：{value}（可选 {sorted(PROFILES)}）")
    return PROFILES[value]


def normalize(text: str, profile: str | Profile | None = None) -> tuple[str, list[Change]]:
    """按档位规范化；返回 (新文本, 改动清单)。"""
    spec = get_profile(profile)
    changes: list[Change] = []
    original = text

    if spec.strip_null and "\x00" in text:
        at = text.index("\x00")
        changes.append(Change("null", at, "\x00", ""))
        text = text.replace("\x00", "")

    if spec.strip_invisible:
        kept = []
        for index, char in enumerate(text):
            if char in INVISIBLE:
                changes.append(Change("invisible", index, char, ""))
                continue
            kept.append(char)
        text = "".join(kept)

    if spec.collapse_whitespace:
        # 行尾空白 + 连续空行（3 个以上压成 1 个空行）。不做全角空格转换 ——
        # 全角空格在中文排版里是首行缩进，转了会丢缩进信息。
        new = re.sub(r"[ \t]+\n", "\n", text)
        new = re.sub(r"\n{3,}", "\n\n", new)
        if new != text:
            changes.append(Change("whitespace", 0, "trailing/blank", "collapsed"))
            text = new

    if spec.half_to_full_punct:
        out = []
        for index, char in enumerate(text):
            mapped = HALF_TO_FULL.get(char)
            if mapped and _is_cjk_context(text, index):
                changes.append(Change("punct", index, char, mapped))
                out.append(mapped)
            else:
                out.append(char)
        text = "".join(out)

    if spec.nfkc:
        new = unicodedata.normalize("NFKC", text)
        if new != text:
            changes.append(Change("nfkc", 0, "compat", "folded"))
            text = new

    if spec.homoglyph:
        # 只映射最常见的西里尔/希腊冒充拉丁；中文场景几乎用不到，默认关
        table = str.maketrans({"а": "a", "е": "e", "о": "o", "р": "p", "с": "c",
                               "х": "x", "у": "y", "А": "A", "В": "B", "Е": "E",
                               "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P",
                               "С": "C", "Т": "T", "Х": "X"})
        new = text.translate(table)
        if new != text:
            changes.append(Change("homoglyph", 0, "cyrillic/greek", "latin"))
            text = new

    if text == original and not changes:
        return text, []
    return text, changes


def _is_cjk_context(text: str, index: int) -> bool:
    """半角标点只在中文语境里转全角。

    判据：前一个非空白字符是汉字/全角标点，或后一个非空白字符是汉字。
    这样 `1,000`、`a, b`、`12:30` 不会被误转，而 `他说,好` 会转。
    """
    for cursor in range(index - 1, -1, -1):
        char = text[cursor]
        if char.isspace():
            continue
        if HAN.match(char) or "\uff00" <= char <= "\uffef":
            return True
        break
    for cursor in range(index + 1, len(text)):
        char = text[cursor]
        if char.isspace():
            continue
        return bool(HAN.match(char))
    return False


def measure(text: str) -> dict:
    """逐项复刻 `通用润色包/tools/count.py` 的口径，供对拍。

    **不要在这里改口径**：它存在的意义就是「与既有标准一致」。
    要改先改 count.py，再把这里跟上，并跑 `tools/test_normalize_parity.py`。
    """
    han = len(HAN.findall(text))
    paren = text.count("\uff08") + text.count("\uff09")
    left_quote = text.count("\u201c")
    right_quote = text.count("\u201d")
    paragraphs = [line.strip() for line in text.split("\n") if line.strip()]

    half = 0
    for match in HALF_PUNCT.finditer(text):
        index = match.start()
        prev = text[index - 1] if index else ""
        nxt = text[index + 1] if index + 1 < len(text) else ""
        if match.group() == "." and prev.isdigit() and nxt.isdigit():
            continue
        if match.group() == ":" and prev.isdigit() and nxt.isdigit():
            continue
        half += 1

    return {
        "han": han,
        "paren": paren,
        "quote_l": left_quote,
        "quote_r": right_quote,
        "half": half,
        "cont": len(CONT_PUNCT.findall(text)),
        "paras": len(paragraphs),
        "titles": sum(1 for item in paragraphs if CHAPTER.match(item)),
    }


def is_clean(text: str, min_han: int = 0) -> bool:
    """与 count.py 的 PASS 条件一致：汉字够、无全角括号、引号配对、无半角标点。"""
    stats = measure(text)
    return (stats["han"] >= min_han and stats["paren"] == 0
            and stats["quote_l"] == stats["quote_r"] and stats["half"] == 0)
