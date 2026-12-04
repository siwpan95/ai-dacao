#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""粉碎机：把完整文本切成可用词条。

「切碎」听着简单，难的是**切完还能不能当词用**。中文没有词边界，纯按标点切会得到
「结果甲方说还是要第一版」这种整句，按固定长度切会得到「二十」「州刺」这类碎片
（上一版抽古籍词表踩过）。所以这里做三层：

1. **句级切分**：句末标点断句（。！？；换行）；
2. **短语级切分**：句内逗号、破折号、冒号再切一刀，并对超长片段做二次切分；
3. **可用性过滤**：长度区间、汉字占比、虚词首尾、模板残留、与库存去重。

参照的是 cut-up 技法的经验（Burroughs/Gysin）：切割会**提高熵**、打散固定搭配，
所以碎片组合更出乎意料；但熵太高就是噪声 —— 过滤层就是那道「别切到没法读」的闸。
"""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

# 句末与句内边界
SENTENCE_END = re.compile(r"[。！？；!?;\n]+")
PHRASE_END = re.compile(r"[，、—：:,]+")
# 只保留汉字/数字/字母（括号引号等标点一律剥掉）
CLEAN = re.compile(r"[^\u4e00-\u9fff0-9A-Za-z]+")
HANZI = re.compile(r"[\u4e00-\u9fff]")

# 虚词：片段以它们开头或结尾就不像「词」
WEAK_HEADS = set("的了着过和与或及而但因为所以如果就是不是这那我你他她它们")
WEAK_TAILS = set("的了着过和与或及而但因为所以如果就是这那我你他她它们吗呢吧啊呀")

# 长度区间：短于 3 字大多是虚词组合，长于 16 字是整句而不是词条
MIN_LEN = 3
MAX_LEN = 16
# 汉字占比下限：允许「3.5 倍速」这种混排，但不收纯英文/纯数字
MIN_HANZI_RATIO = 0.5


def clean(text: str) -> str:
    """剥掉标点与空白，只留汉字/数字/字母。"""
    return CLEAN.sub("", text)


def usable(fragment: str) -> bool:
    """一个候选片段能不能当词条用。"""
    if not (MIN_LEN <= len(fragment) <= MAX_LEN):
        return False
    if fragment[0] in WEAK_HEADS or fragment[-1] in WEAK_TAILS:
        return False
    hanzi = len(HANZI.findall(fragment))
    if hanzi / len(fragment) < MIN_HANZI_RATIO:
        return False
    if "{" in fragment or "}" in fragment or "$" in fragment:
        return False  # 模板残留 / 引用语法，切进来只会制造嵌套错误
    return True


def split_sentences(text: str) -> List[str]:
    return [part for part in SENTENCE_END.split(text) if part.strip()]


def split_phrases(sentence: str) -> List[str]:
    """句内再切；超长部分按半长回退切一刀，避免整句进库。"""
    pieces: List[str] = []
    for chunk in PHRASE_END.split(sentence):
        chunk = clean(chunk)
        if not chunk:
            continue
        if len(chunk) <= MAX_LEN:
            pieces.append(chunk)
            continue
        # 超长：对半切，直到每段都不超上限
        step = MAX_LEN
        for start in range(0, len(chunk), step):
            pieces.append(chunk[start : start + step])
    return pieces


def extract(texts: Iterable[str]) -> Counter:
    """从若干文本里切出可用片段，返回词频。"""
    counter: Counter = Counter()
    for text in texts:
        for sentence in split_sentences(text):
            for fragment in split_phrases(sentence):
                if usable(fragment):
                    counter[fragment] += 1
    return counter


def to_weight(freq: int, top: int) -> int:
    """频次 → 1..9 权重（与抽古籍词表同一套映射，保持两个来源可比）。"""
    if top <= 1 or freq <= 1:
        return 1
    ratio = math.log(freq) / math.log(top)
    return max(1, min(9, round(ratio * 9)))


def merge_into(
    candidates: Counter,
    existing: Set[str],
    *,
    limit: int = 200,
    min_freq: int = 1,
) -> List[Tuple[str, int]]:
    """把候选片段与库存去重，返回要落盘的那批（按频次降序）。"""
    fresh = [(text, freq) for text, freq in candidates.items() if text not in existing and freq >= min_freq]
    fresh.sort(key=lambda item: (-item[1], item[0]))
    return fresh[:limit]


def read_lexicon(path: Path) -> Dict[str, int]:
    """读 paixu 词表：``3. 打工人`` → {打工人: 3}；裸行按权重 1。"""
    result: Dict[str, int] = {}
    if not path.is_file():
        return result
    for line in path.read_text("utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        weight_text, _, word = line.partition(". ")
        if word and weight_text.strip().isdigit():
            result[word.strip()] = int(weight_text.strip())
        else:
            result[line] = 1
    return result


def write_lexicon(path: Path, words: Dict[str, int]) -> None:
    """写 paixu 词表（按拼音排序交给 paixu，这里按权重降序即可读）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{weight}. {word}" for word, weight in sorted(words.items(), key=lambda kv: (-kv[1], kv[0]))]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def feed_fragments(
    feed_dir: Path,
    slot: str,
    candidates: Counter,
    *,
    limit: int,
    stats: Optional[Dict[str, int]] = None,
) -> Tuple[int, int]:
    """把新片段并入 ``feed_dir/<slot>.txt``，返回 ``(新增条数, 合并后总数)``。

    ``stats`` 可选：填 ``new_candidates``（去重后共有多少条可入库）与 ``fed``
    （本次实际写入多少）。``limit`` 截断时两者不等 —— 调用方据此提示「还有多少没进」，
    否则超限的部分会静默消失。
    """
    target = feed_dir / f"{slot}.txt"
    existing = read_lexicon(target)
    fresh = merge_into(candidates, set(existing), limit=limit)
    if stats is not None:
        everything = merge_into(candidates, set(existing), limit=max(1, len(candidates)))
        stats["new_candidates"] = len(everything)
        stats["fed"] = len(fresh)
    if not fresh:
        return 0, len(existing)
    top = max(freq for _text, freq in fresh)
    for text, freq in fresh:
        # 同一片段重复出现时取较大权重，不叠加
        existing[text] = max(existing.get(text, 1), to_weight(freq, top))
    write_lexicon(target, existing)
    return len(fresh), len(existing)


def split_text_to_words(text: str) -> List[str]:
    """调试用：单条文本切成片段列表。"""
    return [frag for sentence in split_sentences(text) for frag in split_phrases(sentence) if usable(frag)]


def summarize(candidates: Counter, added: int, total: int, cycle: int) -> str:
    """每圈一行摘要，直接打给用户。"""
    return (
        f"第 {cycle} 圈：切出候选 {len(candidates)} 个，新增 {added} 条，"
        f"库存 {total} 条"
    )


def saturation_reached(history: Sequence[int], threshold: int, window: int) -> bool:
    """连续 ``window`` 圈净新增都低于 ``threshold`` → 判饱和。

    这是「压力开关」的关闭侧：新增枯竭说明这套素材已经被榨干，再转圈只是重排
    （彭罗斯阶梯的陷阱）。参照 saturating-gating 的做法：只看净新增，不看总量。
    """
    if window <= 0 or len(history) < window:
        return False
    return all(added < threshold for added in history[-window:])
