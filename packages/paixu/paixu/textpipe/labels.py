"""契约 2/3：内部标签集与外部映射表。

**为什么单独一个模块**：标签是跨层、跨仓的公共约定。散在 annotate.py 里，
F4 写适配器时就得从实现细节里猜标签含义；集中在这里，谁都能查、谁都能测。

**一条已经改过的错误**：最初用 `n` 兜底。那等于把「未知」伪装成「名词」——
评测时准确率虚高，错误类型被掩盖，F4 的外部对比也会失真。
兜底必须是 `UNK`，且评测要单独统计它的比例。
"""
from __future__ import annotations

# ---------------------------- POS ----------------------------
# 12 个实类 + 1 个兜底。兜底不参与「正确率」的分母讨论，但要单独报比例。
POS_TAGS = ("n", "v", "a", "d", "p", "c", "u", "m", "q", "r", "w", "UNK")

POS_MEANING = {
    "n": "名词", "v": "动词", "a": "形容词", "d": "副词",
    "p": "介词", "c": "连词", "u": "助词", "m": "数词",
    "q": "量词", "r": "代词", "w": "标点", "UNK": "未命中",
}

# ---------------------------- chunk ----------------------------
CHUNK_TAGS = ("NP", "VP", "PP", "DP", "NUMP", "O")

CHUNK_MEANING = {
    "NP": "名词短语", "VP": "动词短语", "PP": "介词短语",
    "DP": "「X 的」定语短语", "NUMP": "数量短语", "O": "未构成短语",
}

# 旧名 → 新名。读入时转换，写出时只用新名（契约 2）
CHUNK_ALIASES = {
    "prep_phrase": "PP",
    "de_phrase": "DP",
    "numeral": "NUMP",
    "noun_phrase": "NP",
    "verb_phrase": "VP",
}

# ---------------------------- 外部映射（单向：外部 → 内部）---------------------------
# HanLP 常见标签（CTB / PKU 混用），未列出的归 UNK
HANLP_POS = {
    "NN": "n", "NR": "n", "NS": "n", "NT": "n", "NZ": "n", "NG": "n",
    "VV": "v", "VA": "v", "VC": "v", "VE": "v", "VG": "v",
    "JJ": "a", "AD": "d", "P": "p", "CC": "c", "CS": "c",
    "DEC": "u", "DEG": "u", "DEV": "u", "AS": "u", "SP": "u", "MSP": "u",
    "CD": "m", "OD": "m", "M": "q",
    "PN": "r", "DT": "r", "PU": "w",
}

# LTP（863）标签
LTP_POS = {
    "n": "n", "nh": "n", "ns": "n", "ni": "n", "nl": "n", "nz": "n",
    "v": "v", "a": "a", "z": "a", "d": "d", "p": "p", "c": "c", "u": "u",
    "m": "m", "q": "q", "r": "r", "wp": "w",
}


# Universal POS（Stanza / UD 体系）。**这是唯一可商用的模型**：
# Stanza 代码与 zh-hans 模型都是 Apache-2.0（HuggingFace 模型卡明写），
# 与 HanLP（中文模型仅供研究）、LTP（商用需付费）不同。
UPOS_POS = {
    "NOUN": "n", "PROPN": "n", "VERB": "v", "AUX": "v", "ADJ": "a", "ADV": "d",
    "ADP": "p", "CCONJ": "c", "SCONJ": "c", "PART": "u", "NUM": "m",
    "PRON": "r", "DET": "r", "PUNCT": "w", "SYM": "w",
    "X": "UNK", "INTJ": "UNK",
}


def normalize_pos(tag: str) -> str:
    """把任意来源的标签收进内部 POS 集；不认识就 UNK。"""
    if not tag:
        return "UNK"
    key = tag.strip()
    if key in POS_TAGS:
        return key
    return (HANLP_POS.get(key) or LTP_POS.get(key + "") or UPOS_POS.get(key)
            or UPOS_POS.get(key.upper()) or "UNK")


def normalize_chunk(tag: str) -> str:
    """把任意来源的 chunk 标签收进内部集；不认识就 O。"""
    if not tag:
        return "O"
    key = tag.strip()
    if key in CHUNK_TAGS:
        return key
    alias = CHUNK_ALIASES.get(key)
    if alias:
        return alias
    upper = key.upper()
    if upper in CHUNK_TAGS:
        return upper
    return "O"


def describe() -> dict:
    return {
        "pos": {"tags": POS_TAGS, "meaning": POS_MEANING},
        "chunk": {"tags": CHUNK_TAGS, "meaning": CHUNK_MEANING, "aliases": CHUNK_ALIASES},
        "maps": {"hanlp": HANLP_POS, "ltp": LTP_POS, "upos": UPOS_POS},
    }
