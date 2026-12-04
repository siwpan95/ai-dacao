#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量车卡：从 Open5e 拉 SRD 5.1（CC-BY-4.0）的结构化条目，直接落 TagItem。

只取 `document__slug=wotc-srd`，不混 OGL 第三方内容。
四类：monsters 322 / spells 319 / magicitems 237 / weapons 37 ≈ 915 张。

    python tools/open5e_cards.py --out output/cards/open5e.jsonl
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List

API = "https://api.open5e.com/v1"
KINDS = {
    "monsters": ("bestiary", "怪物"),
    "spells": ("spell", "法术"),
    "magicitems": ("item", "魔法物品"),
    "weapons": ("weapon", "武器"),
}
ATTRIBUTION = (
    "This work includes material taken from the System Reference Document 5.1 "
    "('SRD 5.1') by Wizards of the Coast LLC, available at "
    "https://dnd.wizards.com/resources/systems-reference-document. "
    "The SRD 5.1 is licensed under CC BY 4.0."
)


def _get(url: str) -> Dict[str, Any]:
    request = urllib.request.Request(url, headers={"User-Agent": "paixu-cardmill/0.1"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def _join(values: Iterable[str]) -> str:
    return "；".join(value.strip() for value in values if value and value.strip())


def _text(kind: str, row: Dict[str, Any]) -> str:
    if kind == "monsters":
        stats = f"{row.get('size')} {row.get('type')}，CR {row.get('challenge_rating')}，AC {row.get('armor_class')}，HP {row.get('hit_points')}"
        parts = [stats, row.get("desc", "")]
        parts += [item.get("desc", "") for item in row.get("special_abilities") or []]
        parts += [item.get("desc", "") for item in row.get("actions") or []]
        parts += [item.get("desc", "") for item in row.get("legendary_actions") or []]
        return _join(parts)[:1800]
    if kind == "spells":
        stats = f"{row.get('level')} 环 {row.get('school')}，{row.get('casting_time')}，{row.get('range')}，{row.get('duration')}"
        return _join([stats, row.get("desc", ""), row.get("higher_level", "")])[:1800]
    if kind == "magicitems":
        stats = f"{row.get('type')}，稀有度 {row.get('rarity')}"
        return _join([stats, row.get("desc", "")])[:1800]
    stats = f"{row.get('category')}，伤害 {row.get('damage_dice')} {row.get('damage_type')}"
    return _join([stats, _join(row.get("properties") or [])])[:1800]


def _tags(kind: str, row: Dict[str, Any]) -> List[str]:
    if kind == "monsters":
        return [row.get("type", ""), row.get("size", ""), f"CR{row.get('challenge_rating')}"]
    if kind == "spells":
        return [row.get("school", ""), f"L{row.get('level')}"]
    if kind == "magicitems":
        return [row.get("type", ""), row.get("rarity", "")]
    return [row.get("category", ""), row.get("damage_type", "")]


def collect(kind: str, max_items: int | None) -> List[Dict[str, Any]]:
    tag_kind, label = KINDS[kind]
    items: List[Dict[str, Any]] = []
    page = 1
    while True:
        url = f"{API}/{kind}/?document__slug=wotc-srd&limit=100&page={page}"
        payload = _get(url)
        for row in payload.get("results") or []:
            slug = row.get("slug") or row.get("name", "").lower().replace(" ", "-")
            if not slug:
                continue
            items.append(
                {
                    "schema_version": 3,
                    "id": f"o5e-{slug}",
                    "sku": f"o5e-{slug}",
                    "kind": tag_kind,
                    "title": row.get("name", ""),
                    "text": _text(kind, row),
                    "source": f"{API}/{kind}/{slug}",
                    "batch": "open5e-srd",
                    "state": "active",
                    "license": "CC-BY-4.0",
                    "tags": [label, *_tags(kind, row)],
                    "class_tags": [label],
                    "tag_locator": f"o5e/{slug}",
                    "links": [],
                    "usage": 0,
                    "specificity": 0,
                    "model_tags": [],
                    "tag_status": "rule-only",
                }
            )
            if max_items and len(items) >= max_items:
                return items
        if not payload.get("next"):
            return items
        page += 1
        time.sleep(0.2)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--max-per-kind", type=int, default=None)
    args = parser.parse_args()

    items: List[Dict[str, Any]] = []
    for kind in KINDS:
        rows = collect(kind, args.max_per_kind)
        items.extend(rows)
        print(f"{kind}: {len(rows)}")
    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")
    summary = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total": len(items),
        "by_kind": {KINDS[k][1]: sum(1 for item in items if item["kind"] == KINDS[k][0]) for k in KINDS},
        "license": "CC-BY-4.0",
        "attribution": ATTRIBUTION,
    }
    out.with_suffix(".summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"total {len(items)} → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
