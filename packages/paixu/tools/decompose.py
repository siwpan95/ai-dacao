#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拆解器：从正文/古籍里筛 L4 生活卡与 L5 接口卡，只留需要的信息。

    python tools/decompose.py --src ../write --src ../guji_puller/kanseki/library \
        --out output/cards/auto.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List

import yaml

ROOT = Path(__file__).resolve().parent.parent
SPEC = yaml.safe_load((ROOT / "taxonomy" / "cards.yaml").read_text("utf-8"))["cards"]

TIME = re.compile(r"(清晨|早上|中午|午后|傍晚|黄昏|夜里|深夜|黎明|春天|夏天|秋天|冬天)")
PLACE = re.compile(r"(街|巷|铺子|店铺|酒楼|茶馆|院子|屋子|城|村|码头|车站|集市|集市)")
COST = re.compile(r"((?:\d+|[一二三四五六七八九十百千]+)\s*(?:文|两|块|贯|钱|元|角))")
INFO = re.compile(r"(口信|消息|告示|报纸|书信|电话|广播|网络)")
SENSORY = re.compile(r"(气味|香味|声音|响|冰冷|滚烫|潮湿|腥|臭|亮|暗)")
CONFLICT = re.compile(r"(但是|但|却|必须|不能|否则|威胁|逼|拦|抢|夺)")
STAKE = re.compile(r"(失去|死|代价|毁|资格|除名|破产|流放)")
GAP = re.compile(r"(不知道|瞒|秘密|其实|原来|以为)")
TABOO = re.compile(r"(禁忌|不许|越界|犯忌)")
POSITION = re.compile(r"(受益|边缘|外来|底层|局外|bug|BUG)")


def sentences(text: str) -> List[str]:
    return [part.strip() for part in re.split(r"[。！？；]", text) if 8 <= len(part.strip()) <= 120]


def first(pattern: re.Pattern, text: str) -> str:
    match = pattern.search(text)
    return match.group(0) if match else ""


def extract(kind: str, text: str) -> Dict[str, str]:
    if kind == "life":
        action = next((s for s in sentences(text) if any(w in s for w in ("吃", "喝", "买", "卖", "走", "坐", "做工", "住"))), "")
        return {
            "place": first(PLACE, text),
            "time": first(TIME, text),
            "action": action[:60],
            "cost": first(COST, text),
            "info_channel": first(INFO, text),
            "sensory": first(SENSORY, text),
        }
    conflict = next((s for s in sentences(text) if CONFLICT.search(s) and re.search(r"[他她我你]", s)), "")
    stake = next((s for s in sentences(text) if STAKE.search(s) and re.search(r"[他她我你]", s)), "")
    if stake and stake == conflict:
        stake = next((s for s in sentences(text) if STAKE.search(s) and re.search(r"[他她我你]", s) and s != conflict), "")
    return {
        "conflict": conflict[:80],
        "stake": stake[:80],
        "info_gap": first(GAP, text),
        "taboo": first(TABOO, text),
        "protagonist_position": first(POSITION, text),
    }


def score(kind: str, text: str) -> int:
    words = SPEC[kind]["keywords"]
    return sum(text.count(word) for word in words)


def card_id(text: str) -> str:
    return "auto-" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


def paragraphs(path: Path) -> List[str]:
    if path.stat().st_size > 2_000_000:
        return []
    raw = path.read_text("utf-8-sig", errors="ignore")
    chunks = re.split(r"\n\s*\n", raw)
    result = []
    for chunk in chunks:
        text = re.sub(r"\s+", "", chunk)
        if not (60 <= len(text) <= 700):
            continue
        if any(mark in text for mark in ("|", "**", "##", "字段", "模板", "附录", "设定集")):
            continue
        result.append(text)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", action="append", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--state", default=None)
    args = parser.parse_args()

    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    state_path = Path(args.state).expanduser() if args.state else out.with_suffix(".ids")
    seen = set(state_path.read_text("utf-8").splitlines()) if state_path.is_file() else set()

    files: List[Path] = []
    for source in args.src:
        root = Path(source).expanduser()
        if root.is_dir():
            files += [p for p in root.rglob("*") if p.suffix.lower() in (".md", ".txt")]
    skip_dirs = {".git", "node_modules", "通用模板包", "PKM", "tools", "docs", "零件库", ".workbuddy", "其他项目归档"}
    skip_names = {"README.md", "CHANGELOG.md", "TODO.md", "作品总览.md"}
    files = [
        p for p in files
        if not (set(p.parts) & skip_dirs) and p.name not in skip_names
        and ("正文" in p.parts or "library" in p.parts or "raw" in p.parts or "第一卷" in p.parts)
    ]

    created: List[Dict[str, Any]] = []
    for path in files:
        for para in paragraphs(path):
            best_kind, best_score = None, 0
            for kind in SPEC:
                value = score(kind, para)
                if value > best_score:
                    best_kind, best_score = kind, value
            if not best_kind or best_score < 2:
                continue
            cid = card_id(para)
            if cid in seen:
                continue
            fields = extract(best_kind, para)
            required = SPEC[best_kind]["required"]
            passed = all(fields.get(key) for key in required)
            card = {
                "schema_version": 1,
                "id": cid,
                "kind": best_kind,
                "layer": SPEC[best_kind]["layer"],
                "title": para[:24],
                "text": para,
                "source": str(path),
                "fields": fields,
                "route": "pass" if passed else "review",
                "missing": [key for key in required if not fields.get(key)],
            }
            created.append(card)
            seen.add(cid)

    with out.open("a", encoding="utf-8") as handle:
        for card in created:
            handle.write(json.dumps(card, ensure_ascii=False) + "\n")
    state_path.write_text("\n".join(sorted(seen)), encoding="utf-8")
    print(f"files {len(files)} · new {len(created)} · total {len(seen)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
