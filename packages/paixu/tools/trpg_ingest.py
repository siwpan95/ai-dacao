#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TRPG 结构化语料 → 标签样本（验证「油够不够」）。

来源：Ironsworn: Starforged / Dataforged（dist/starforged，CC-BY-4.0）。
五类原子条目：moves / assets / oracles / encounters / truths。
只落 `text + label`，不重分发原文；样本文件不入库。

用法：
    python tools/trpg_ingest.py --src <含五份 json 的目录> --out output/trpg/items.jsonl
"""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path
from typing import Any, Dict, Iterable, List

from paixu.textgen import linear, textcnn

FILES = {
    "move": "moves.json",
    "asset": "assets.json",
    "oracle": "oracles.json",
    "encounter": "encounters.json",
    "truth": "truths.json",
}
SKIP_KEYS = {"Source", "Display", "$id", "Category", "Optional", "Usage", "Attachments", "Inputs"}


def _flatten(value: Any, out: List[str]) -> None:
    if isinstance(value, str):
        text = value.strip()
        if len(text) > 8 and not text.startswith("Starforged/"):
            out.append(text)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key in SKIP_KEYS:
                continue
            _flatten(item, out)
    elif isinstance(value, list):
        for item in value:
            _flatten(item, out)


def _text(entry: Dict[str, Any]) -> str:
    parts = [str(entry.get("Name") or "")]
    _flatten(entry, parts)
    seen, unique = set(), []
    for part in parts:
        if part and part not in seen:
            seen.add(part)
            unique.append(part)
    return "。".join(unique)[:1800]


def collect(src: Path) -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []

    def add(kind: str, entries: Iterable[Dict[str, Any]]) -> None:
        for entry in entries:
            text = _text(entry)
            if len(text) >= 40:
                items.append({"kind": "trpg", "label": kind, "text": text})

    moves = json.loads((src / FILES["move"]).read_text("utf-8"))
    for category in moves:
        add("move", category.get("Moves") or [])

    assets = json.loads((src / FILES["asset"]).read_text("utf-8"))
    for category in assets:
        add("asset", category.get("Assets") or [])

    oracles = json.loads((src / FILES["oracle"]).read_text("utf-8"))
    for category in oracles:
        add("oracle", category.get("Oracles") or [])

    add("encounter", json.loads((src / FILES["encounter"]).read_text("utf-8")))
    add("truth", json.loads((src / FILES["truth"]).read_text("utf-8")))
    return items


def cv(items: List[Dict[str, str]], *, backend: str = "linear", epochs: int = 30, folds: int = 5) -> float | None:
    labels = sorted({item["label"] for item in items})
    index = {label: position for position, label in enumerate(labels)}
    order = list(range(len(items)))
    import random

    random.Random(0).shuffle(order)
    correct = total = 0
    for fold in range(folds):
        test = set(order[fold::folds])
        train = [item for position, item in enumerate(items) if position not in test]
        if backend == "linear":
            model = linear.fit_multiclass(
                [item["text"] for item in train],
                [index[item["label"]] for item in train],
                len(labels),
                epochs=max(20, epochs),
                seed=fold,
            )
            predict = linear.predict_multiclass
        else:
            model = textcnn.fit(
                [item["text"] for item in train],
                [index[item["label"]] for item in train],
                len(labels),
                epochs=12,
                seed=fold,
                max_len=160,
            )
            predict = textcnn.predict
        for position in test:
            guess, _confidence = predict(model, items[position]["text"])
            correct += int(labels[guess] == items[position]["label"])
            total += 1
    return round(correct / total, 3) if total else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--epochs", type=int, default=12)
    args = parser.parse_args()

    items = collect(Path(args.src).expanduser())
    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")

    counts: Dict[str, int] = {}
    for item in items:
        counts[item["label"]] = counts.get(item["label"], 0) + 1
    score_linear = cv(items, backend="linear") if len(items) >= 100 else None
    score_cnn = cv(items, backend="textcnn") if len(items) >= 100 else None
    lengths = [len(item["text"]) for item in items]
    print(f"样本 {len(items)} 条 / {len(counts)} 类 · 文本长度中位 {statistics.median(lengths):.0f}")
    print("  " + " / ".join(f"{label} {count}" for label, count in sorted(counts.items())))
    print(f"  5 折 CV: linear(OvR) {score_linear} / textcnn(max_len=160) {score_cnn}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
