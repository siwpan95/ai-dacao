#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""筛子链：按套版（schema）从卡面文本里只留需要的字段，再过硬门分流。

统一接口：每个筛子 `run(card) -> dict`，只填自己认识的键；后面的筛子可以覆盖/补全。
产出每张卡的 `fields / gates / route`：pass / review / reject。

    python tools/sieve.py --in output/cards/open5e.jsonl --out output/cards/open5e.sieved.jsonl
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

MONSTER_HEAD = re.compile(
    r"(?P<size>\w+) (?P<type>\w+)，CR (?P<cr>[\d/]+)，AC (?P<ac>\d+)，HP (?P<hp>\d+)"
)
SPELL_HEAD = re.compile(r"(?P<level>[\w-]+) 环 (?P<school>\w+)，")
ITEM_HEAD = re.compile(r"(?P<type>.+?)，稀有度 (?P<rarity>\w+)")
WEAPON_HEAD = re.compile(r"(?P<category>.+?)，伤害 (?P<dice>[\dd]+) (?P<dtype>\w+)")

SCHEMAS: Dict[str, Dict[str, Any]] = {
    "bestiary": {"required": ["cr", "ac", "hp", "type"], "optional": ["size", "actions"]},
    "spell": {"required": ["level", "school"], "optional": ["casting_time", "range"]},
    "item": {"required": ["rarity", "type"], "optional": []},
    "weapon": {"required": ["category", "damage"], "optional": ["damage_type"]},
}


class HeaderSieve:
    """第一道：从首行统计串里拆结构化字段。"""

    name = "header"

    def run(self, card: Dict[str, Any]) -> Dict[str, Any]:
        text = card.get("text", "")
        if card["kind"] == "bestiary":
            match = MONSTER_HEAD.search(text)
            if match:
                return {
                    "size": match.group("size"),
                    "type": match.group("type"),
                    "cr": match.group("cr"),
                    "ac": int(match.group("ac")),
                    "hp": int(match.group("hp")),
                }
        elif card["kind"] == "spell":
            match = SPELL_HEAD.search(text)
            if match:
                raw = match.group("level")
                if raw.lower() == "cantrip":
                    level = 0
                else:
                    digits = re.search(r"\d+", raw)
                    level = int(digits.group(0)) if digits else 0
                return {"level": level, "school": match.group("school")}
        elif card["kind"] == "item":
            match = ITEM_HEAD.search(text)
            if match:
                return {"type": match.group("type"), "rarity": match.group("rarity")}
        elif card["kind"] == "weapon":
            match = WEAPON_HEAD.search(text)
            if match:
                return {
                    "category": match.group("category"),
                    "damage": match.group("dice"),
                    "damage_type": match.group("dtype"),
                }
        return {}


class BodySieve:
    """第二道：从正文里数动作/能力，只留计数与首条，不搬全文。"""

    name = "body"

    def run(self, card: Dict[str, Any]) -> Dict[str, Any]:
        text = card.get("text", "")
        if card["kind"] != "bestiary":
            return {}
        parts = [part for part in text.split("；") if len(part.strip()) >= 8]
        return {"actions": max(0, len(parts) - 1), "first_action": parts[1][:80] if len(parts) > 1 else ""}


class ProvenanceSieve:
    """第三道：来源与许可，缺一不可。"""

    name = "provenance"

    def run(self, card: Dict[str, Any]) -> Dict[str, Any]:
        source = str(card.get("source", ""))
        return {
            "source_url": source if source.startswith("http") else "",
            "license": card.get("license", ""),
        }


SIEVES = [HeaderSieve(), BodySieve(), ProvenanceSieve()]


def validate(card: Dict[str, Any]) -> List[Dict[str, str]]:
    schema = SCHEMAS.get(card["kind"], {"required": [], "optional": []})
    fields = card["fields"]
    gates: List[Dict[str, str]] = []

    def add(name: str, ok: bool, detail: str = "") -> None:
        gates.append({"gate": name, "result": "pass" if ok else "fail", "detail": detail})

    for key in schema["required"]:
        value = fields.get(key)
        add(f"required:{key}", value is not None and value != "")
    if card["kind"] == "bestiary":
        ac, hp = fields.get("ac"), fields.get("hp")
        add("range:ac", isinstance(ac, int) and 1 <= ac <= 40, f"ac={ac}")
        add("range:hp", isinstance(hp, int) and 1 <= hp <= 2000, f"hp={hp}")
    add("provenance:url", bool(fields.get("source_url")))
    add("provenance:license", bool(fields.get("license")))
    add("length:min80", len(card.get("text", "")) >= 80, f"len={len(card.get('text', ''))}")
    return gates


def route(gates: List[Dict[str, str]]) -> str:
    hard_fail = [gate for gate in gates if gate["result"] == "fail" and gate["gate"].startswith(("required:", "range:", "provenance:"))]
    if hard_fail:
        return "reject"
    if any(gate["result"] == "fail" for gate in gates):
        return "review"
    return "pass"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--in", dest="src", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--kind", default=None)
    args = parser.parse_args()

    rows = []
    for line in Path(args.src).expanduser().read_text("utf-8").splitlines():
        if not line.strip():
            continue
        card = json.loads(line)
        if card.get("kind") not in SCHEMAS:
            continue
        if args.kind and card["kind"] != args.kind:
            continue
        fields: Dict[str, Any] = {}
        for sieve in SIEVES:
            fields.update(sieve.run(card))
        card["fields"] = fields
        card["gates"] = validate(card)
        card["route"] = route(card["gates"])
        rows.append(card)

    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")

    by_kind = Counter(row["kind"] for row in rows)
    by_route = Counter(row["route"] for row in rows)
    print(f"cards {len(rows)} · {dict(by_kind)}")
    print(f"route {dict(by_route)}")
    failed = Counter(
        gate["gate"] for row in rows for gate in row["gates"] if gate["result"] == "fail"
    )
    print("failed gates:", dict(failed.most_common(6)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
