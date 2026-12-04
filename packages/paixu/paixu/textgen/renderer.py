#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""渲染：选骨架 → 填槽位 → 套修饰词 → 展开词条引用 → 过禁词闸。

三层随机的顺序和原脚本一致（模板 → 槽位 → 修饰），区别只是每一层都走
加权抽样，并且随机源由 ``seed`` 决定，所以给定种子可复现（文档 §4.2）。

v0.3 起多了一层「上下文」：模板槽位抽到的值先写进 ``context``，词条文本里的
``$槽位名`` 引用**先查上下文**（命中即复用），未命中才抽一条并写入。这样
「同一句里主角只有一个名字」自动成立 —— 也就是 Tracery 的 push-pop 绑定
在模板引擎里的简化版，不需要单独做 excludes。

v0.4 起把「丢弃重抽」统一成一条循环：禁词与去重都在这里处理，顺带记账
（``stats``），``--stats`` 用来看观测分布是否偏离权重。
"""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Sequence, Set

from .ban import BanList
from .models import OPTIONAL, REFERENCE, Entry, Pack, Template, ordered_slots
from .sampler import weighted_choice

# 引用递归深度上限：环已在 validate 阶段静态拦掉，这里兜的是「逻辑上有限但太深」
MAX_REF_DEPTH = 8


class RenderError(Exception):
    """渲染期错误：引用太深、过滤后没有候选词条、命中禁词（--strict）等。"""


class Renderer:
    """把内容包渲染成文案。

    ``entry_tags`` 是词条级过滤（``--with``）：只允许带这些标签的词条参与抽样，
    与模板级的 ``--tag`` 分开，避免两种语义混在一个开关里。
    ``banned`` 命中即丢弃重抽；``strict=True`` 时改为直接报错。
    """

    def __init__(
        self,
        pack: Pack,
        seed: Optional[int] = None,
        *,
        entry_tags: Optional[Set[str]] = None,
        banned: Optional[BanList] = None,
        strict: bool = False,
        max_depth: int = MAX_REF_DEPTH,
    ) -> None:
        self.pack = pack
        self.rng = random.Random(seed)
        self.entry_tags = set(entry_tags) if entry_tags else None
        self.banned = banned if banned and len(banned) else None
        self.strict = strict
        self.max_depth = max_depth
        self.stats: Dict[str, object] = {
            "templates": Counter(),
            "entries": defaultdict(Counter),
            "template_weight_sum": 0.0,
            "entry_weight_sum": defaultdict(float),
            "entry_draws": defaultdict(int),
            "draws": 0,
            "attempts": 0,
            "dropped": 0,
            "exclusion_fallbacks": 0,
        }

    # -- 内部：候选、展开、记账 -------------------------------------------- #
    def _candidates(
        self,
        slot_name: str,
        template: Optional[Template],
        blocked: Optional[Set[str]] = None,
    ) -> List[Entry]:
        """某槽位在当前模板 + 当前过滤条件下可用的词条。

        ``blocked`` 是「本句已被排斥的标签」，来自前面抽中的词条的 ``excludes``。
        过滤后一条不剩就**回退**（忽略排斥）并计数 —— 内容作者把互斥写死时，
        宁可给出句子再提示，也不要让整批渲染失败。
        """
        slot = self.pack.slots.get(slot_name)
        if slot is None:
            raise RenderError(f"槽位 {slot_name} 不存在")
        pool = list(slot.entries)
        required = (template.requires.get(slot_name) if template else None) or set()
        if required:
            pool = [entry for entry in pool if entry.tags & required]
            if not pool:
                raise RenderError(
                    f"模板 {template.id if template else '-'} 要求槽位 {slot_name} "
                    f"带标签 {'/'.join(sorted(required))}，但没有词条满足"
                )
        if self.entry_tags:
            pool = [entry for entry in pool if entry.tags & self.entry_tags]
            if not pool:
                raise RenderError(
                    f"槽位 {slot_name} 在 --with {'/'.join(sorted(self.entry_tags))} "
                    "过滤后没有可用词条"
                )
        if blocked:
            remaining = [entry for entry in pool if not (entry.tags & blocked)]
            if remaining:
                pool = remaining
            else:
                self.stats["exclusion_fallbacks"] += 1
        return pool

    def _expand(
        self,
        text: str,
        template: Optional[Template],
        context: Dict[str, str],
        depth: int,
        blocked: Set[str],
    ) -> str:
        """把词条文本里的 ``$槽位名`` 展开成具体取值。

        ``re.sub`` 不会回扫替换结果，所以子层展开出的文本不会被父层二次解析，
        嵌套是安全的。``$$`` 是字面美元符（沿用 ``string.Template`` 的写法）。
        """

        def replace(match) -> str:
            name = match.group(1) or match.group(2)
            return self._value(name, template, context, depth, blocked)

        return REFERENCE.sub(replace, text).replace("$$", "$")

    def _value(
        self,
        name: str,
        template: Optional[Template],
        context: Dict[str, str],
        depth: int,
        blocked: Set[str],
    ) -> str:
        """取一个槽位的值：命中上下文就复用，否则抽一条并写回上下文。"""
        if name in context:
            return context[name]
        if depth > self.max_depth:
            raise RenderError(
                f"词条引用层级超过 {self.max_depth} 层（槽位 {name}）；"
                "请检查内容包是否有递归引用"
            )
        pool = self._candidates(name, template, blocked)
        entry = weighted_choice(pool, self.rng)
        # 记账：期望分布按「本次候选池的有效权重和」算，池变了也说得通
        self.stats["entry_weight_sum"][name] += sum(e.weight for e in pool if e.weight > 0)
        self.stats["entry_draws"][name] += 1
        self.stats["entries"][name][entry.text] += 1
        blocked |= entry.excludes  # 本句后续不再抽这些标签
        value = self._expand(entry.text, template, context, depth + 1, blocked)
        context[name] = value
        return value

    def _fill(
        self, template: Template, slot_order: Optional[List[str]] = None
    ) -> Dict[str, str]:
        """填满一个模板：按**模板文本出现顺序**抽槽位，再套修饰器。

        ``slot_order`` 由调用方传入「可选段展开后实际出现的槽位」，
        避免为 ``[{收尾}]`` 这类可选片段白抽一次没被用到的词条。
        """
        context: Dict[str, str] = {}
        blocked: Set[str] = set()
        for name in slot_order if slot_order is not None else template.slot_order:
            self._value(name, template, context, 0, blocked)
        for modifier in self.pack.modifiers:
            if modifier.slot not in context:
                continue
            entry = weighted_choice(modifier.entries, self.rng)
            if modifier.position == "prefix":
                context[modifier.slot] = entry.text + context[modifier.slot]
            else:
                context[modifier.slot] = context[modifier.slot] + entry.text
        return context

    def _pick_template(self, tags: Optional[Set[str]] = None) -> Template:
        pool = [t for t in self.pack.templates if not tags or tags & t.tags]
        if not pool:
            raise LookupError(f"没有匹配 tags={sorted(tags or ())} 的模板")
        self.stats["template_weight_sum"] += sum(t.weight for t in pool if t.weight > 0)
        self.stats["draws"] += 1
        template = weighted_choice(pool, self.rng)
        self.stats["templates"][template.id] += 1
        return template

    # -- 对外 -------------------------------------------------------------- #
    def render(self, tags: Optional[Set[str]] = None) -> str:
        """渲染一条文案；命中禁词会重抽（``strict`` 时直接报错）。"""
        items = self.batch_items(1, tags)
        if not items:
            raise RenderError("没有可用的文案：候选全部命中禁词")
        return items[0]["text"]

    def render_item(self, tags: Optional[Set[str]] = None) -> Dict[str, str]:
        """渲染一条并带上出处（模板 ID 与展开后的全量上下文）。"""
        template = self._pick_template(tags)
        # 先展开内联可选段，再按**实际出现**的占位符抽取（可选片段里的槽位可能没选中）
        text = self._resolve_optional(template.text)
        order = ordered_slots(text)
        context = self._fill(template, order)
        skeleton = text  # 带占位符的骨架：衡量「结构多样性」的直接依据
        text = text.format(**{name: context.get(name, "") for name in order})
        return {
            "text": text,
            "template": template.id,
            "skeleton": skeleton,
            "slots": dict(context),
        }

    def _resolve_optional(self, text: str) -> str:
        """把 ``[甲|乙|丙]`` 随机展开；每个段各抽一次，空选项表示「这里可以没有」。"""
        if "[" not in text:
            return text
        return OPTIONAL.sub(lambda match: self.rng.choice(match.group(1).split("|")), text)

    def batch(
        self,
        count: int,
        tags: Optional[Set[str]] = None,
        *,
        unique: bool = False,
    ) -> List[str]:
        """批量渲染；``unique=True`` 时丢弃重复文案（组合空间不足则少给）。"""
        return [item["text"] for item in self.batch_items(count, tags, unique=unique)]

    def batch_items(
        self,
        count: int,
        tags: Optional[Set[str]] = None,
        *,
        unique: bool = False,
    ) -> List[Dict[str, str]]:
        """``batch`` 的带出处版本；禁词与去重都在这一条循环里处理。

        有过滤条件时给尝试上限（组合空间或合规空间可能比 ``count`` 小），
        宁可少给也不死循环 —— faker 的 ``unique`` 也是这个取舍。
        """
        if count <= 0:
            return []
        filtered = bool(unique or self.banned)
        limit = count * 50 + 50 if filtered else count
        items: List[Dict[str, str]] = []
        seen: Set[str] = set()
        attempts = 0
        while len(items) < count and attempts < limit:
            attempts += 1
            self.stats["attempts"] += 1
            item = self.render_item(tags)
            if self.banned is not None:
                hits = self.banned.hits(item["text"])
                if hits:
                    self.stats["dropped"] += 1
                    if self.strict:
                        raise RenderError(f"命中禁词 {'、'.join(hits)}: {item['text']}")
                    continue
            if unique and item["text"] in seen:
                continue
            seen.add(item["text"])
            items.append(item)
        return items

    def preview(self, tags: Optional[Set[str]] = None) -> Sequence[Dict[str, str]]:
        """每种模板给一条样句，用来肉眼检查内容包是否配平。

        可选段也会被真实展开一次 —— 预览就该显示一种可能的成品，而不是带 ``|`` 的骨架。
        """
        original = self.rng.getstate()
        try:
            samples = []
            for template in self.pack.templates:
                if tags and not (tags & template.tags):
                    continue
                text = self._resolve_optional(template.text)
                order = ordered_slots(text)
                context = self._fill(template, order)
                text = text.format(**{name: context.get(name, "") for name in order})
                samples.append({"template": template.id, "text": text})
            return samples
        finally:
            self.rng.setstate(original)  # 预览不该消耗随机序列
