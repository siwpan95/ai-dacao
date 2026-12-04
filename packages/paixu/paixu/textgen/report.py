#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""内容报告：组合空间、快照对比、A/B 对照。

这三件事的共同点是「不改渲染，只把已有数据摆出来」：

- **组合空间**：回答「这套内容还能撑多少条不重复」。按模板 × 各槽位候选 × 修饰器
  连乘，是**上界**（互斥与引用会收窄实际空间），够用来判断要不要加词。
- **快照对比**：内容改动的 review 工具。`git diff` 能看出 YAML 改了哪几行，
  看不出「删掉一个收尾 = 组合空间掉 17%」，这里补上后者。
- **A/B 对照**：两套内容各跑 N 条，比分布而不是比「哪句更好」——
  文案好坏没有自动判据，硬算分数就是自欺。

设计上不做显著性检验（样本通常 N=20~200，卡方前提都过不了），
只给可比的描述统计，判断留给看的人。
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Dict, List, Sequence

from .models import Entry, Pack, Template

# --------------------------------------------------------------------------- #
# 组合空间
# --------------------------------------------------------------------------- #
def modifier_factor(pack: Pack) -> int:
    """所有修饰器候选数的乘积（没有修饰器时按 1 算）。"""
    factor = 1
    for modifier in pack.modifiers:
        factor *= max(1, len(modifier.entries))
    return factor


def space_size(pack: Pack) -> Dict[str, Any]:
    """每个模板的可行组合数与总量上界（不含 excludes 收窄）。"""
    factor = modifier_factor(pack)
    rows = []
    total = 0
    for template in pack.templates:
        slots = 1
        for name in template.slot_order:
            entries = pack.slots.get(name).entries if name in pack.slots else []
            required = template.requires.get(name) or set()
            pool = [e for e in entries if not required or (e.tags & required)]
            slots *= len(pool)
        combos = slots * factor * template.optional_count
        rows.append(
            {
                "id": template.id,
                "slot_combos": slots,
                "modifier_factor": factor,
                "optional_factor": template.optional_count,
                "combos": combos,
            }
        )
        total += combos
    return {"upper_bound": total, "modifier_factor": factor, "templates": rows}


def space_line(space: Dict[str, Any]) -> str:
    return (
        f"组合空间上界 {space['upper_bound']:,}（模板 {len(space['templates'])} × "
        f"槽位组合 × 修饰 {space['modifier_factor']}）"
    )


# --------------------------------------------------------------------------- #
# 快照与对比
# --------------------------------------------------------------------------- #
def _entry_view(entry: Entry) -> Dict[str, Any]:
    return {
        "text": entry.text,
        "weight": entry.weight,
        "tags": sorted(entry.tags),
        "excludes": sorted(entry.excludes),
    }


def _template_view(template: Template) -> Dict[str, Any]:
    return {
        "id": template.id,
        "text": template.text,
        "weight": template.weight,
        "tags": sorted(template.tags),
        "requires": {slot: sorted(tags) for slot, tags in sorted(template.requires.items())},
    }


def build_snapshot(pack: Pack) -> Dict[str, Any]:
    """导出用于对比的最小快照（文本、权重、标签、组合空间、指纹）。"""
    return {
        "version": 1,
        "fingerprint": pack.fingerprint(),
        "space": space_size(pack)["upper_bound"],
        "slots": {
            name: [_entry_view(entry) for entry in slot.entries]
            for name, slot in sorted(pack.slots.items())
        },
        "templates": [_template_view(template) for template in pack.templates],
        "modifiers": [
            {
                "slot": modifier.slot,
                "position": modifier.position,
                "entries": [_entry_view(entry) for entry in modifier.entries],
            }
            for modifier in pack.modifiers
        ],
        "prompts": sorted(pack.prompts),
    }


def _diff_items(old: Sequence[Dict[str, Any]], new: Sequence[Dict[str, Any]], key: str = "text") -> Dict[str, Any]:
    """按 key 比较两组条目，返回 added / removed / changed。"""
    old_index = {item[key]: item for item in old}
    new_index = {item[key]: item for item in new}
    added = [item[key] for item in new if item[key] not in old_index]
    removed = [item[key] for item in old if item[key] not in new_index]
    changed = []
    for name in sorted(set(old_index) & set(new_index)):
        before, after = old_index[name], new_index[name]
        for field in ("weight", "tags", "excludes", "requires", "text"):
            if field in before and field in after and before[field] != after[field]:
                changed.append({"key": name, "field": field, "before": before[field], "after": after[field]})
    return {"added": added, "removed": removed, "changed": changed}


def diff_snapshot(old: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
    """对比两份快照；结构对齐 ``build_snapshot``。"""
    slots = {}
    for name in sorted(set(old.get("slots", {})) | set(new.get("slots", {}))):
        before = old.get("slots", {}).get(name, [])
        after = new.get("slots", {}).get(name, [])
        delta = _diff_items(before, after)
        if delta["added"] or delta["removed"] or delta["changed"]:
            slots[name] = delta

    templates = _diff_items(old.get("templates", []), new.get("templates", []), key="id")
    old_space = int(old.get("space", 0))
    new_space = int(new.get("space", 0))
    delta_pct = ((new_space - old_space) / old_space * 100.0) if old_space else 0.0
    added = sum(len(v["added"]) for v in slots.values()) + len(templates["added"])
    removed = sum(len(v["removed"]) for v in slots.values()) + len(templates["removed"])
    changed = sum(len(v["changed"]) for v in slots.values()) + len(templates["changed"])
    return {
        "ok": True,
        "fingerprint": {"before": old.get("fingerprint"), "after": new.get("fingerprint")},
        "space": {"before": old_space, "after": new_space, "delta_pct": round(delta_pct, 1)},
        "slots": slots,
        "templates": templates,
        "summary": {"added": added, "removed": removed, "changed": changed},
    }


def format_diff(diff: Dict[str, Any]) -> List[str]:
    """把结构化的 diff 变成人能读的报告。"""
    lines = []
    before, after = diff["fingerprint"]["before"], diff["fingerprint"]["after"]
    same = "（未变）" if before == after else ""
    lines.append(f"指纹 {before} → {after} {same}".rstrip())
    space = diff["space"]
    sign = "+" if space["delta_pct"] >= 0 else ""
    lines.append(
        f"组合空间 {space['before']:,} → {space['after']:,}（{sign}{space['delta_pct']}%）"
    )
    summary = diff["summary"]
    lines.append(
        f"合计 +{summary['added']} −{summary['removed']} ~{summary['changed']}"
    )
    for name, delta in diff["slots"].items():
        lines.append(f"槽位 {name}: +{len(delta['added'])} −{len(delta['removed'])} ~{len(delta['changed'])}")
        lines += [f"  + {text}" for text in delta["added"]]
        lines += [f"  - {text}" for text in delta["removed"]]
        for item in delta["changed"]:
            lines.append(f"  ~ {item['key']}: {item['field']} {item['before']} → {item['after']}")
    if diff["templates"]["added"] or diff["templates"]["removed"] or diff["templates"]["changed"]:
        lines.append(
            f"模板: +{len(diff['templates']['added'])} −{len(diff['templates']['removed'])} "
            f"~{len(diff['templates']['changed'])}"
        )
        lines += [f"  + {tid}" for tid in diff["templates"]["added"]]
        lines += [f"  - {tid}" for tid in diff["templates"]["removed"]]
        for item in diff["templates"]["changed"]:
            lines.append(f"  ~ {item['key']}: {item['field']} {item['before']} → {item['after']}")
    return lines


def distinct_n(texts: Sequence[str], n: int) -> float:
    """distinct-n：不重复 n-gram 占全部 n-gram 的比例（1.0 = 每个 n-gram 只出现一次）。

    比「去重率」更能暴露结构重复：300 条全不重复、但 distinct-2 只有 0.03，
    说明句子骨架在反复复用 —— 这正是「随机性不够」的量化形态。
    """
    grams: set = set()
    total = 0
    for text in texts:
        for index in range(max(0, len(text) - n + 1)):
            grams.add(text[index : index + n])
            total += 1
    return round(len(grams) / total, 3) if total else 0.0


def diversity(items: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """多样性与长度分布 —— 判断「随机性够不够」的一组最小指标。

    ``skeleton_kinds`` 是这里最要紧的一个：展开可选段后出现了多少种**句式骨架**。
    只看 distinct-2 会误判 —— 它衡量字符级重复，中文常用二元组本来就那么几百个，
    所以哪怕结构翻十倍，这个数也只从 0.033 挪到 0.036。结构多样性得看骨架。
    """
    texts = [item["text"] for item in items]
    total = len(texts) or 1
    lengths = [len(text) for text in texts]
    average = sum(lengths) / total if lengths else 0.0
    variance = sum((length - average) ** 2 for length in lengths) / total if lengths else 0.0
    skeletons = {item.get("skeleton") or item.get("template", "") for item in items}
    return {
        "count": len(texts),
        "unique_rate": round(len(set(texts)) / total, 3),
        "distinct_1": distinct_n(texts, 1),
        "distinct_2": distinct_n(texts, 2),
        "distinct_3": distinct_n(texts, 3),
        "skeleton_kinds": len(skeletons),
        "avg_chars": round(average, 1),
        "min_chars": min(lengths) if lengths else 0,
        "max_chars": max(lengths) if lengths else 0,
        "stdev_chars": round(variance ** 0.5, 1),
    }


def format_diversity(div: Dict[str, Any]) -> str:
    return (
        f"多样性: 骨架 {div['skeleton_kinds']} 种 / 去重率 {div['unique_rate']} / "
        f"distinct-2 {div['distinct_2']}；长度 {div['min_chars']}–{div['max_chars']}"
        f"（均 {div['avg_chars']}，σ {div['stdev_chars']}）"
    )


# --------------------------------------------------------------------------- #
# A/B 对照
# --------------------------------------------------------------------------- #
def entropy(counts: Counter) -> float:
    """分布熵（bit）：模板用得多平均，熵越高越「杂」。"""
    total = sum(counts.values())
    if total <= 0:
        return 0.0
    value = 0.0
    for count in counts.values():
        p = count / total
        value -= p * math.log2(p)
    return round(value, 2)


def arm_summary(name: str, pack: Pack, items: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """一个 arm 的描述统计：去重率、distinct-n、长度、模板分布。"""
    texts = [item["text"] for item in items]
    templates = Counter(item["template"] for item in items)
    div = diversity(items)
    return {
        "arm": name,
        "fingerprint": pack.fingerprint(),
        "count": len(items),
        "unique": len(set(texts)),
        "unique_rate": div["unique_rate"],
        "distinct_2": div["distinct_2"],
        "avg_chars": div["avg_chars"],
        "min_chars": div["min_chars"],
        "max_chars": div["max_chars"],
        "stdev_chars": div["stdev_chars"],
        "template_entropy": entropy(templates),
        "template_share": [
            {"id": tid, "share": round(count / max(1, len(items)), 3)}
            for tid, count in templates.most_common()
        ],
        "space": space_size(pack)["upper_bound"],
    }


def format_ab(arms: Sequence[Dict[str, Any]]) -> List[str]:
    """A/B 对照表；只给描述统计，不给「谁更好」的结论。"""
    headers = ("arm", "条数", "去重率", "distinct-2", "均长", "长度区间", "模板熵", "空间上界")
    rows = [
        (
            arm["arm"],
            str(arm["count"]),
            f"{arm['unique_rate']:.2f}",
            f"{arm['distinct_2']:.3f}",
            f"{arm['avg_chars']}",
            f"{arm['min_chars']}–{arm['max_chars']}",
            f"{arm['template_entropy']}",
            f"{arm['space']:,}",
        )
        for arm in arms
    ]
    widths = [max(len(str(cell)) for cell in column) for column in zip(headers, *rows)]
    lines = ["  ".join(str(h).ljust(w) for h, w in zip(headers, widths))]
    lines += ["  ".join(str(cell).ljust(w) for cell, w in zip(row, widths)) for row in rows]
    for arm in arms:
        top = "、".join(f"{item['id']} {item['share']:.0%}" for item in arm["template_share"][:3])
        lines.append(f"{arm['arm']} 模板分布 top3: {top or '—'}")
    return lines
