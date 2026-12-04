#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""内容审核：把禁词表挡在词条层和渲染层两道闸上。

规模决定算法（调研结论）：词表几百条以内，合并成一个预编译正则做**一次扫描**
就够 —— O(文案长度)，不需要 Aho-Corasick；上千条词、每秒上万次匹配才值得引
自动机，那时再说。这里刻意不引第三方库，也不内置任何真实敏感词库：
词库的合规责任归使用者，仓库只提供格式与机制。

匹配是**子串**语义，不做分词、不做变形还原（谐音、拆字、拼音首字母都不管）——
这类对抗是另一个问题域，硬塞进模板引擎只会给人假的安全感。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Set

from .models import Pack

# 目录里当作词表读的后缀
WORD_SUFFIXES = {".txt", ".text", ".md", ""}


class BanList:
    """禁词表：一行一词，``#`` 起注释。

    匹配用「长词优先」的合并正则：``赌博`` 与 ``赌`` 同时在表里时，先命中长的，
    报错信息也更好读。
    """

    def __init__(self, words: Iterable[str] = ()) -> None:
        cleaned = {word.strip() for word in words if word and word.strip()}
        self.words: Set[str] = cleaned
        self._pattern: Optional[re.Pattern[str]] = None
        if cleaned:
            ordered = sorted(cleaned, key=len, reverse=True)
            self._pattern = re.compile("|".join(re.escape(word) for word in ordered))

    def __bool__(self) -> bool:
        return bool(self.words)

    def __len__(self) -> int:
        return len(self.words)

    def hits(self, text: str) -> List[str]:
        """返回文本里命中的禁词（去重、保持出现顺序）。"""
        if self._pattern is None or not text:
            return []
        seen: List[str] = []
        for match in self._pattern.finditer(text):
            if match.group(0) not in seen:
                seen.append(match.group(0))
        return seen

    @classmethod
    def from_paths(cls, paths: Sequence[Path]) -> "BanList":
        """从若干文件或目录载入；目录递归读 ``.txt`` / ``.text`` / ``.md``。"""
        words: List[str] = []
        for path in paths:
            for file in _iter_word_files(Path(path)):
                words.extend(_read_words(file))
        return cls(words)


def _iter_word_files(root: Path) -> Iterable[Path]:
    if root.is_file():
        yield root
        return
    if not root.is_dir():
        return
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() in WORD_SUFFIXES:
            yield path


def _read_words(path: Path) -> List[str]:
    try:
        text = path.read_text("utf-8-sig")
    except (OSError, UnicodeError):
        return []
    words = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        words.append(line)
    return words


def audit_pack(pack: Pack, banned: BanList) -> List[str]:
    """静态审核：词条、模板、修饰词里出现禁词就报，一次列全。

    放在 ``--validate`` 一侧，因为「文案库里埋了一个不能出的词」是内容问题，
    不是渲染问题 —— 等到抽中那一条才发现就太晚了。
    """
    if not banned:
        return []
    problems: List[str] = []
    for slot_name, slot in pack.slots.items():
        for entry in slot.entries:
            hits = banned.hits(entry.text)
            if hits:
                problems.append(
                    f"槽位 {slot_name} 的词条命中禁词 {'、'.join(hits)}: {entry.text}"
                    f"（{entry.source or '未知来源'}）"
                )
    for template in pack.templates:
        hits = banned.hits(template.text)
        if hits:
            problems.append(f"[{template.id}] 模板命中禁词 {'、'.join(hits)}")
    for modifier in pack.modifiers:
        for entry in modifier.entries:
            hits = banned.hits(entry.text)
            if hits:
                problems.append(f"修饰器 {modifier.slot} 的词条命中禁词 {'、'.join(hits)}: {entry.text}")
    return problems


def audit_text(text: str, banned: BanList) -> List[str]:
    """渲染后审核一句话。"""
    return banned.hits(text) if banned else []
