#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""内容校验：把「运行时才炸」的问题提前到启动时。

没有校验的外置内容库比硬编码更糟：硬编码错了至少有 traceback 指着 .py，
YAML 错了只会得到一句 ``KeyError: 人物``。所以这里把几类错误集中到
一次启动检查里（文档 §六）：

1. 模板占位符没有对应槽位（拼错字、删了词库忘了改模板）；
2. 花括号本身不合法（``{`` 未转义、用了 format 不认的写法）；
3. 槽位空 / 词条空 / 权重非正（空权重会被 ``weighted_choice`` 静默吞掉）；
4. 修饰器指向不存在的槽位（修饰器是弱引用，错了不会报错，只会永远不生效）；
5. v0.3 新增：词条引用了不存在的槽位、槽位引用成环、``requires`` 无人可满足。

第 5 条的前两项是「嵌套引用」的安全带：环检测按 CLRS 的三色 DFS 做，
拿到回边就从路径栈里截出完整环路径报给作者，而不是等渲染时递归爆栈。
"""

from __future__ import annotations

from string import Formatter
from typing import Dict, List, Set

from .models import OPTIONAL, Pack

_VALID_POSITIONS = ("prefix", "suffix")
_BRACE_HINT = "字面花括号请写成 {{ }}"
_WHITE, _GRAY, _BLACK = 0, 1, 2


class ContentError(Exception):
    """内容包不合法；``args[0]`` 是多行错误清单。"""


def _check_braces(template_text: str) -> str | None:
    """返回花括号错误说明；合法时返回 None。

    只支持 ``{槽位名}``：带 ``!r`` 转换、带 ``:>4`` 格式说明、带 ``.`` 或下标
    的写法格式字符串自己认，但内容作者多半是笔误，所以一律拦下。
    """
    try:
        for _literal, field_name, spec, conversion in Formatter().parse(template_text):
            if field_name is None:
                continue
            if conversion is not None or spec:
                return f"占位符 {{{field_name}}} 不支持转换/格式说明（只支持 {{槽位名}}）"
            if not field_name.isidentifier():
                return f"占位符 {{{field_name}}} 不合法（只支持 {{槽位名}}；{_BRACE_HINT}）"
    except ValueError as exc:  # 单个 { 或 } 未转义
        return f"花括号不合法：{exc}（{_BRACE_HINT}）"
    return None


def find_cycles(graph: Dict[str, Set[str]]) -> List[List[str]]:
    """找出所有互不相同的引用环，返回形如 ``["A", "B", "A"]`` 的路径。

    三色 DFS（CLRS 22.3）：遇到灰色节点即回边，从路径栈里截出环。
    同一个环的不同「旋转」（A→B→A 与 B→A→B）用 ``frozenset`` 去重。
    """
    color = {node: _WHITE for node in graph}
    stack: List[str] = []
    cycles: List[List[str]] = []
    seen: Set[frozenset] = set()

    def visit(node: str) -> None:
        color[node] = _GRAY
        stack.append(node)
        for nxt in sorted(graph.get(node, ())):
            if nxt not in color:  # 引用了不存在的槽位，由引用检查单独报
                continue
            if color[nxt] == _GRAY:
                cycle = stack[stack.index(nxt):] + [nxt]
                key = frozenset(cycle)
                if key not in seen:
                    seen.add(key)
                    cycles.append(cycle)
            elif color[nxt] == _WHITE:
                visit(nxt)
        stack.pop()
        color[node] = _BLACK

    for node in sorted(graph):
        if color[node] == _WHITE:
            visit(node)
    return cycles


def _check_references(pack: Pack, errors: List[str]) -> None:
    """词条里的 ``$槽位名`` 必须指向真实存在的槽位，且不能成环。"""
    names = set(pack.slots)
    for slot_name, slot in pack.slots.items():
        for entry in slot.entries:
            missing = entry.refs - names
            if missing:
                errors.append(
                    f"槽位 {slot_name} 的词条「{entry.text}」引用了不存在的槽位: "
                    f"{'、'.join(sorted(missing))}（{entry.source or '未知来源'}）"
                )
    for cycle in find_cycles(pack.reference_map()):
        errors.append(f"槽位引用成环: {' → '.join(cycle)}")


def _check_requires(pack: Pack, errors: List[str]) -> None:
    """``requires`` 的键必须是模板用到的槽位，值必须在该槽位里有词条可满足。"""
    for template in pack.templates:
        for slot_name, required in template.requires.items():
            if slot_name not in template.slots:
                errors.append(f"[{template.id}] requires 指向模板没用到的槽位 {slot_name}")
                continue
            slot = pack.slots.get(slot_name)
            if slot is None:
                continue  # 缺槽位已由上面那条报过
            if not any(entry.tags & required for entry in slot.entries):
                errors.append(
                    f"[{template.id}] requires 要求槽位 {slot_name} 带标签 "
                    f"{'/'.join(sorted(required))}，但没有词条满足"
                )


def _check_optional(pack: Pack, errors: List[str]) -> None:
    """内联可选段 ``[甲|乙]`` 的语法检查。

    三条禁令都对应「一写就会静默出错」的写法：
    不配对会让 ``[`` 原样进入正文；嵌套会按最内层拆错；段内写 ``$引用``
    没有意义（引用只在词条层展开）。
    """
    for template in pack.templates:
        text = template.text
        if text.count("[") != text.count("]"):
            errors.append(f"[{template.id}] 可选段方括号不配对")
            continue
        if "[[" in text or "]]" in text:
            errors.append(f"[{template.id}] 不支持嵌套可选段（[a|[b|c]]）")
        for span in OPTIONAL.findall(text):
            if not span.strip():
                errors.append(f"[{template.id}] 有空的可选段 []")
            if "$" in span:
                errors.append(f"[{template.id}] 可选段里不能写 $引用（引用只在词条层生效）")


def _check_prompts(pack: Pack, errors: List[str]) -> None:
    """提示词必须有 ``user`` 且含 ``{text}``；花括号语法与模板同一套。"""
    for name, spec in pack.prompts.items():
        user = spec.get("user", "")
        if not user.strip():
            errors.append(f"提示词 {name} 缺少 user 段")
            continue
        if "{text}" not in user:
            errors.append(f"提示词 {name} 的 user 段必须包含 {{text}} 占位符")
        try:
            for _literal, field, spec_text, conversion in Formatter().parse(user):
                if field is None:
                    continue
                if field not in ("text", "max_chars") or spec_text or conversion:
                    errors.append(f"提示词 {name} 含不支持的占位符 {{{field}}}（只支持 text / max_chars）")
        except ValueError as exc:
            errors.append(f"提示词 {name} 花括号不合法：{exc}（{_BRACE_HINT}）")


def _check_excludes(pack: Pack, errors: List[str]) -> None:
    """``excludes`` 里的标签必须真有其词条带着，否则这条排斥永远不生效。"""
    known = {tag for slot in pack.slots.values() for entry in slot.entries for tag in entry.tags}
    for slot_name, slot in pack.slots.items():
        for entry in slot.entries:
            unknown = entry.excludes - known
            if unknown:
                errors.append(
                    f"槽位 {slot_name} 的词条「{entry.text}」excludes 了不存在的标签: "
                    f"{'、'.join(sorted(unknown))}（{entry.source or '未知来源'}）"
                )


def validate(pack: Pack) -> None:
    """校验合并后的内容包；有错则抛 ``ContentError``，一次列全。"""
    errors: List[str] = []
    names = set(pack.slots)

    for tpl in pack.templates:
        missing = tpl.slots - names
        if missing:
            errors.append(f"[{tpl.id}] 缺少槽位: {'、'.join(sorted(missing))}")
        if not tpl.text.strip():
            errors.append(f"[{tpl.id}] 模板为空")
        if tpl.weight <= 0:
            errors.append(f"[{tpl.id}] 权重必须 > 0（当前 {tpl.weight}）")
        brace_error = _check_braces(tpl.text)
        if brace_error:
            errors.append(f"[{tpl.id}] {brace_error}")

    for name, slot in pack.slots.items():
        if not slot.entries:
            errors.append(f"槽位 {name} 没有词条")
        for entry in slot.entries:
            if not entry.text.strip():
                errors.append(f"槽位 {name} 存在空词条（{entry.source or '未知来源'}）")
            if entry.weight <= 0:
                errors.append(
                    f"槽位 {name} 词条「{entry.text}」权重必须 > 0（当前 {entry.weight}）"
                )

    for mod in pack.modifiers:
        if mod.slot not in names:
            errors.append(f"修饰器指向不存在的槽位 {mod.slot}")
        if mod.position not in _VALID_POSITIONS:
            errors.append(f"修饰器 {mod.slot} 的 position 只能是 prefix/suffix（当前 {mod.position}）")
        if not mod.entries:
            errors.append(f"修饰器 {mod.slot} 没有词条")

    ids = [tpl.id for tpl in pack.templates]
    duplicated = sorted({i for i in ids if ids.count(i) > 1})
    if duplicated:
        errors.append(f"模板 ID 重复: {'、'.join(duplicated)}")

    _check_references(pack, errors)
    _check_requires(pack, errors)
    _check_excludes(pack, errors)
    _check_optional(pack, errors)
    _check_prompts(pack, errors)

    if errors:
        raise ContentError("\n".join(errors))
