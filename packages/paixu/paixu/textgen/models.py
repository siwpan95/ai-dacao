#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""内容包的数据结构：词条、槽位、模板、修饰器、包。

为什么先钉形状再谈加载：内容外置后，复杂度全在「数据长得像什么」上。
词条从第一天就是对象（``Entry``）而不是裸字符串 —— 以后加权重、标签、
条件、审核状态都不用迁移已有内容文件。这是文档 §3.1 的那个决定。

**两层语法**（v0.3 起）：

- 模板层用 ``{槽位名}``（``str.format``），是骨架；
- 词条层用 ``$槽位名`` / ``${槽位名}``（沿用 ``string.Template`` 的写法习惯），
  是内容里的引用。两层分开，内容里出现字面花括号就不必再转义。

``string.Template`` 的默认 ``idpattern`` 只认 ASCII，中文槽位名会被整个漏掉，
所以这里自带正则（``\\w`` 在 Python 3 默认匹配 Unicode）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Set

# 模板占位符 {主角}；不匹配 {{主角}}（str.format 的字面花括号转义写法）
PLACEHOLDER = re.compile(r"(?<!\{)\{(\w+)\}(?!\})")

# 词条引用 ${主角} 或 $主角。前置否定环视让 $$（字面美元符）不被当成引用起点。
REFERENCE = re.compile(r"(?<!\$)\$\{(\w+)\}|(?<!\$)\$(\w+)")

# 内联可选段 [甲|乙|丙]：渲染时随机选一项。不允许嵌套（正则天然不支持），
# 也不允许段内出现 {槽位} —— 那会让「先展开可选段再 format」的顺序假设失效。
OPTIONAL = re.compile(r"\[([^\[\]]*)\]")


def parse_optional_spans(text: str) -> List[List[str]]:
    """解析内联可选段，返回每个段的候选列表（按出现顺序）。"""
    return [span.split("|") for span in OPTIONAL.findall(text)]


def parse_slots(text: str) -> Set[str]:
    """从模板文本里解析出占位符集合。"""
    return set(PLACEHOLDER.findall(text))


def ordered_slots(text: str) -> List[str]:
    """按**首次出现顺序**返回占位符，去重。

    为什么不直接用 ``set`` 遍历：``str`` 的哈希受 ``PYTHONHASHSEED`` 影响，
    set 的迭代顺序在不同进程里可能不同。抽样顺序一变，同一个 ``--seed``
    就复现不出同一批文案 —— 这个 bug 只在跨进程时暴露，单进程测试永远发现不了。
    """
    seen: Dict[str, None] = {}
    for name in PLACEHOLDER.findall(text):
        seen.setdefault(name, None)
    return list(seen)


def parse_refs(text: str) -> Set[str]:
    """从词条文本里解析出被引用的槽位名。"""
    return {braced or bare for braced, bare in REFERENCE.findall(text)}


def ordered_refs(text: str) -> List[str]:
    """按首次出现顺序返回引用名，去重。"""
    seen: Dict[str, None] = {}
    for braced, bare in REFERENCE.findall(text):
        seen.setdefault(braced or bare, None)
    return list(seen)


def _normalize_tags(raw: Any) -> Set[str]:
    """把 ``indoor`` / ``[a, b]`` 统一成集合。"""
    if raw is None:
        return set()
    if isinstance(raw, str):
        return {raw}
    return {str(item) for item in raw}


@dataclass
class Entry:
    """一个词条：文本 + 权重 + 标签 + 排斥标签 + 来源文件（便于报错定位）。

    ``excludes`` 是「本句互斥」：抽中这条之后，同一句里不再抽带这些标签的词条。
    一条词条同时写自己的标签和排斥标签，就能表达「同组只出现一次」——
    比如场景「茶水间」带 ``tags: [place]`` 且 ``excludes: [place]``，
    那么这句话里只会出现一个地点类场景。
    """

    text: str
    weight: float = 1.0
    tags: Set[str] = field(default_factory=set)
    excludes: Set[str] = field(default_factory=set)
    source: str = ""

    def __post_init__(self) -> None:
        self.tags = set(self.tags or ())
        self.excludes = set(self.excludes or ())

    @property
    def refs(self) -> Set[str]:
        """本词条引用了哪些槽位（``$槽位名``）。"""
        return parse_refs(self.text)


@dataclass
class SlotDef:
    """一个槽位：名字 + 它的全部词条。"""

    name: str
    entries: List[Entry] = field(default_factory=list)


@dataclass
class Template:
    """一个句式骨架；``slots`` 为空时按 ``text`` 自动解析。

    ``requires`` 是搭配约束：``{"场景": {"place"}}`` 表示填这个模板的
    ``{场景}`` 时只允许用带 ``place`` 标签的词条 —— 用来挡住
    「别问打工人为什么还**坐在需求变更群**」这类语义错配（文档 §4.3）。

    ``optional_spans`` 是内联可选段：``[，|——|；]`` 这类写法在渲染时随机选一项。
    为什么要它：模板只能「选」不能「变」，5 条模板就是 5 个句法骨架，
    槽位再怎么扩，distinct-2 也上不去（实测 0.033）。可选段让**结构本身**参与随机。
    """

    id: str
    text: str
    weight: float = 1.0
    tags: Set[str] = field(default_factory=set)
    slots: Set[str] = field(default_factory=set)
    requires: Dict[str, Set[str]] = field(default_factory=dict)
    source: str = ""
    slot_order: List[str] = field(default_factory=list)
    optional_spans: List[List[str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.tags = set(self.tags or ())
        if not self.slots:
            self.slots = parse_slots(self.text)
        if not self.slot_order:
            self.slot_order = ordered_slots(self.text)
        if not self.optional_spans:
            self.optional_spans = parse_optional_spans(self.text)
        self.requires = {
            str(slot): _normalize_tags(tags) for slot, tags in (self.requires or {}).items()
        }

    @property
    def optional_count(self) -> int:
        """可选段带来的额外组合数（没有可选段时是 1）。"""
        count = 1
        for span in self.optional_spans:
            count *= max(1, len(span))
        return count


@dataclass
class Modifier:
    """修饰器：给某个槽位的取值加前缀或后缀（如「又一次」+「关掉了文档」）。"""

    slot: str
    position: str = "prefix"  # prefix | suffix
    entries: List[Entry] = field(default_factory=list)


@dataclass
class Pack:
    """一个内容包；``merge_packs`` 之后 id 为 ``merged``。"""

    id: str
    version: str = "0"
    locale: str = "zh-CN"
    priority: int = 0
    slots: Dict[str, SlotDef] = field(default_factory=dict)
    templates: List[Template] = field(default_factory=list)
    modifiers: List[Modifier] = field(default_factory=list)
    # 提示词也是内容：name -> {"system": ..., "user": ...}，供 --polish 用
    prompts: Dict[str, Dict[str, str]] = field(default_factory=dict)
    sources: List[str] = field(default_factory=list)
    deduped: int = 0  # 合并时被「同槽位同文本」吃掉的词条数

    def stats(self) -> Dict[str, Any]:
        """给 CLI ``--list`` 用的概览。"""
        return {
            "id": self.id,
            "locale": self.locale,
            "slots": {name: len(sd.entries) for name, sd in sorted(self.slots.items())},
            "templates": len(self.templates),
            "modifiers": len(self.modifiers),
            "prompts": sorted(self.prompts),
            "deduped": self.deduped,
            "tags": sorted({tag for t in self.templates for tag in t.tags}),
            "entry_tags": sorted({tag for sd in self.slots.values() for e in sd.entries for tag in e.tags}),
            "references": {name: sorted(refs) for name, refs in self.reference_map().items() if refs},
        }

    def reference_map(self) -> Dict[str, Set[str]]:
        """槽位 → 它引用的槽位集合（词条里的 ``$槽位名``）。"""
        graph: Dict[str, Set[str]] = {}
        for name, slot in self.slots.items():
            refs: Set[str] = set()
            for entry in slot.entries:
                refs |= entry.refs
            graph[name] = refs
        return graph

    def fingerprint(self) -> str:
        """内容包指纹：来源文件内容的 sha256 前 12 位，用作 A/B 分组标识。

        用文件内容而不是路径：同一份内容在不同机器、不同临时目录里，
        应当得到同一个指纹。
        """
        import hashlib

        digest = hashlib.sha256()
        for path in sorted(set(self.sources)):
            try:
                with open(path, "rb") as handle:
                    digest.update(handle.read())
            except OSError:
                continue
            digest.update(b"\0")
        return digest.hexdigest()[:12] if len(self.sources) else ""


def iter_entries(pack: Pack) -> Iterator[Entry]:
    """遍历所有词条（含修饰器词条），校验与内容审核用。"""
    for slot in pack.slots.values():
        yield from slot.entries
    for modifier in pack.modifiers:
        yield from modifier.entries
