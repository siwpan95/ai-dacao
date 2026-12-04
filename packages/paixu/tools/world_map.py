#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""世界观五层覆盖：给卡打层标签，量 write 缺哪一层。

    python tools/world_map.py --write ../write/PKM/02-索引/标签索引.jsonl \
        --cards output/cards/open5e.jsonl
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

import yaml

ROOT = Path(__file__).resolve().parent.parent
TAXONOMY = ROOT / "taxonomy" / "world.yaml"

PART_LAYER = {"制度": "L3", "机制": "L1", "地理资源": "L2", "历史接口": "L3"}
EN_KIND_LAYER = {"bestiary": "L2", "spell": "L1", "item": "L2", "weapon": "L2"}
TITLE_LAYER = {
    "世界观": "L1",
    "力量": "L1",
    "人物": "L2",
    "地理": "L2",
    "文风": "L4",
    "章节": "L4",
    "大纲": "L5",
    "立项": "L5",
    "合规": "L3",
}


def classify(item: Dict[str, Any], taxonomy: Dict[str, Any]) -> str:
    """主层只取一个：先看卡种/族，再看关键词最高分。多标签会虚高，不用。"""
    if item.get("kind") in EN_KIND_LAYER:
        return EN_KIND_LAYER[item["kind"]]
    if item.get("kind") == "part" and item.get("family") in PART_LAYER:
        return PART_LAYER[item["family"]]
    for key, layer in TITLE_LAYER.items():
        if key in item.get("title", ""):
            return layer
    text = item.get("text", "")
    scores = {
        layer: sum(text.count(word) for word in spec["keywords"])
        for layer, spec in taxonomy["layers"].items()
    }
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "未分类"


def load(path: Path) -> List[Dict[str, Any]]:
    rows = []
    if not path.is_file():
        return rows
    for line in path.read_text("utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", default=None)
    parser.add_argument("--cards", default=None)
    args = parser.parse_args()

    taxonomy = yaml.safe_load(TAXONOMY.read_text("utf-8"))
    sources = {}
    if args.write:
        sources["write"] = load(Path(args.write).expanduser())
    if args.cards:
        sources["open5e"] = load(Path(args.cards).expanduser())

    print("| 来源 | " + " | ".join(f"{key} {spec['name']}" for key, spec in taxonomy["layers"].items()) + " | 未分类 |")
    print("|---" * (len(taxonomy["layers"]) + 2) + "|")
    if "write" in sources:
        meta = [item for item in sources["write"] if item.get("kind") != "part"]
        sources["write"] = [item for item in sources["write"] if item.get("kind") == "part"]
        print(f"（write 另排除 {len(meta)} 条模板/润色：流程与文风，不计世界观层）")
    for name, rows in sources.items():
        counts = Counter(classify(item, taxonomy) for item in rows)
        cells = " | ".join(str(counts.get(key, 0)) for key in taxonomy["layers"])
        print(f"| {name}（{len(rows)}） | {cells} | {counts.get('未分类', 0)} |")

    print("\n## 子字段缺口（write）")
    if "write" in sources:
        write_rows = sources["write"]
        for key, spec in taxonomy["layers"].items():
            parts = []
            for sub, words in spec["subfields"].items():
                hits = sum(1 for item in write_rows if any(len(word) >= 2 and word in item.get("text", "") for word in words))
                parts.append(f"{sub} {hits}")
            print(f"- {key} {spec['name']}: " + " / ".join(parts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
