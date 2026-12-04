#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""write 标签系统：把模板包、零件库、润色库收进同一套标签。

三件事，按可靠性排序：

1. **规则抽标签**（可靠）：模板从文件名取主题，零件从卡面字段取族/双标签/抽象层，
   润色从目录与标题取用途。
2. **TextCNN 校验**（半可靠）：用零件卡训练「族分类器」，对每张卡预测族；
   与文件名族不一致且置信度高 → 标 `model_mismatch`，供人复核。
   模型只做**一致性检查**，不跨域硬贴标签（润色段没有零件族标签，硬预测就是编）。
3. **统一索引**（产物）：`items.jsonl` 一条一个标签对象，字段固定，供 PKM/paixu 消费。

用法：
    python tools/write_tags.py --root ../write --out ../write/PKM/02-索引/标签索引.jsonl
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from paixu.textgen import linear, textcnn  # noqa: E402

CARD_REF = re.compile(r"WB-[A-Z]+-\d+")
PROJECTS = ("蜀山", "廓者", "奇门遁甲", "华夏克苏鲁", "点子库", "十三叩", "战锤", "废土", "格物录", "创造主")
PART_CARD = re.compile(r"^##\s+`(?P<id>[A-Z]+-[A-Z]+-\d+)`\s*(?P<title>.+)$", re.M)
FIELD = re.compile(r"^\|\s*(?P<key>[^|]+?)\s*\|\s*(?P<value>.+?)\s*\|$", re.M)
FAMILY = {"02": "制度", "03": "机制", "04": "地理资源", "05": "历史接口"}


def _id(text: str, prefix: str) -> str:
    return f"{prefix}-" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


def _clean(value: str) -> str:
    return value.replace("**", "").replace("`", "").strip()


def scan_templates(root: Path) -> List[Dict[str, Any]]:
    items = []
    for path in sorted((root / "通用模板包").glob("*.md")):
        text = path.read_text("utf-8-sig", errors="ignore")
        title = path.stem
        body = text[:1200]
        tags = ["模板"] + [part for part in re.split(r"[-_]", re.sub(r"^\d+", "", title)) if part]
        items.append(
            {
                "id": _id(title + body, "tpl"),
                "kind": "template",
                "title": title,
                "text": body,
                "source": str(path.relative_to(root)).replace("\\", "/"),
                "tags": tags,
                "model_tags": [],
            }
        )
    return items


def scan_parts(root: Path) -> List[Dict[str, Any]]:
    items = []
    for path in sorted((root / "零件库").glob("*.md")):
        text = path.read_text("utf-8-sig", errors="ignore")
        family = FAMILY.get(path.name[:2], "零件")
        matches = list(PART_CARD.finditer(text))
        for position, match in enumerate(matches):
            end = matches[position + 1].start() if position + 1 < len(matches) else len(text)
            block = text[match.start() : end]
            fields = {_clean(m.group("key")): _clean(m.group("value")) for m in FIELD.finditer(block)}
            dual = fields.get("双标签", "")
            tags = [family]
            tags += [tag.strip() for tag in re.split(r"[×/]", dual) if tag.strip()]
            layer = fields.get("抽象层")
            if layer:
                tags.append(layer)
            items.append(
                {
                    "id": match.group("id"),
                    "kind": "part",
                    "title": match.group("title").strip(),
                    "text": block[:2000],
                    "source": str(path.relative_to(root)).replace("\\", "/"),
                    "tags": list(dict.fromkeys(tags)),
                    "family": family,
                    "dual": dual,
                    "role": fields.get("装配角色", ""),
                    "abstraction": fields.get("抽象层", ""),
                    "replaceability": fields.get("参数可换度", ""),
                    "definition": " ".join(fields.get(k, "") for k in ("一句话定义", "接口签名", "可换参数清单", "内核层")),
                    "model_tags": [],
                }
            )
    return items


def scan_polish(root: Path) -> List[Dict[str, Any]]:
    items = []
    for path in sorted(root.rglob("*润色*/*.md")):
        text = path.read_text("utf-8-sig", errors="ignore")
        sections = re.split(r"^##\s+", text, flags=re.M)[1:]
        chunks = sections or [text]
        for position, chunk in enumerate(chunks, 1):
            lines = chunk.splitlines()
            heading = lines[0].strip() if lines else f"{path.stem}-{position}"
            body = "\n".join(lines[1:]).strip()
            if len(body) < 40:
                continue
            items.append(
                {
                    "id": _id(heading + body[:200], "pol"),
                    "kind": "polish",
                    "title": heading,
                    "text": body[:1500],
                    "source": str(path.relative_to(root)).replace("\\", "/"),
                    "tags": ["润色"] + [token for token in re.split(r"[、，,·\s]", heading) if token][:3],
                    "model_tags": [],
                }
            )
    return items


def enrich_inventory(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """仓储层：SKU / 储位 / 批次 / 状态 / 引用热度（ABC）/ 孤儿卡。

    索引卡给粒度（一条一张卡），仓储给状态与动线（在哪、什么状态、被谁取用）。
    """
    by_id = {item["id"]: item for item in items}
    links_map: Dict[str, List[str]] = {}
    for item in items:
        refs = [ref for ref in CARD_REF.findall(item.get("text", "")) if ref != item["id"]]
        links_map[item["id"]] = sorted(set(refs))
    usage: Dict[str, int] = {item["id"]: 0 for item in items}
    for refs in links_map.values():
        for ref in refs:
            if ref in usage:
                usage[ref] += 1

    for position, item in enumerate(sorted(items, key=lambda row: row["id"]), 1):
        source = item.get("source", "")
        batch = source.split("/")[0] if "/" in source else "shared"
        item["schema_version"] = 3
        item["sku"] = item["id"]
        item["bin"] = f"{item['kind'][:3].upper()}-{batch}-{position:04d}"
        item["batch"] = batch
        item["state"] = "draft" if item["kind"] == "polish" else "active"
        item["license"] = "internal"
        item["links"] = links_map.get(item["id"], [])
        item["usage"] = usage.get(item["id"], 0)
        text = "\n".join(
            line for line in item.get("text", "").splitlines()
            if "调用记录" not in line and "来源登记" not in line
        )
        project_hits = max((text.count(name) for name in PROJECTS), default=0)
        titles = len(re.findall(r"《[^》]+》", text))
        item["specificity"] = round(
            (project_hits * 3 + titles * 2) / max(1, len(text)) * 1000, 2
        )
        item["class_tags"] = (
            [item.get("family", "零件"), item.get("role_short") or "参与"]
            if item["kind"] == "part"
            else [item["kind"]]
        )
        item["tag_locator"] = f"{item['bin']}|{item['sku']}"
        if item["kind"] == "part":
            role = str(item.get("role", "")).split("——")[0].strip()
            item["role_short"] = role
            if "判定" in role:
                item["abc"] = "N/A"
                item["orphan_reason"] = "judgment" if not item["links"] else ""
            elif not item["links"]:
                item["abc"] = "C"
                item["orphan_reason"] = "isolated"
            else:
                item["abc"] = "A" if item["usage"] >= 3 else "B"

    parts = [item for item in items if item["kind"] == "part"]
    participating = [item for item in parts if "判定" not in str(item.get("role_short", ""))]
    return {
        "orphans": sum(1 for item in participating if not item["links"]),
        "judgment": sum(1 for item in parts if "判定" in str(item.get("role_short", ""))),
        "a_class": sum(1 for item in parts if item.get("abc") == "A"),
        "top": sorted(parts, key=lambda row: row["usage"], reverse=True)[:5],
        "specific": sorted(parts, key=lambda row: row.get("specificity", 0), reverse=True)[:5],
    }


def train_family(parts: List[Dict[str, Any]], *, epochs: int = 12) -> Dict[str, Any] | None:
    labels = sorted({item["family"] for item in parts})
    if len(labels) < 2 or len(parts) < 20:
        return None
    index = {label: position for position, label in enumerate(labels)}
    model = textcnn.fit(
        [item["text"] for item in parts],
        [index[item["family"]] for item in parts],
        len(labels),
        epochs=epochs,
        seed=0,
    )
    return {"model": model, "labels": labels}


def cv_family(parts: List[Dict[str, Any]], *, epochs: int = 12, folds: int = 5) -> float | None:
    """小样本也要报 CV：29 张卡训 4 类，训练集准确率没有意义。"""
    labels = sorted({item["family"] for item in parts})
    if len(parts) < len(labels) * 3:
        return None
    index = {label: position for position, label in enumerate(labels)}
    order = list(range(len(parts)))
    import random

    random.Random(0).shuffle(order)
    correct = total = 0
    for fold in range(folds):
        test = set(order[fold::folds])
        train = [item for position, item in enumerate(parts) if position not in test]
        if len({item["family"] for item in train}) < 2:
            continue
        model = textcnn.fit(
            [item["text"] for item in train],
            [index[item["family"]] for item in train],
            len(labels),
            epochs=epochs,
            seed=fold,
        )
        for position in test:
            guess, _confidence = textcnn.predict(model, parts[position]["text"])
            correct += int(labels[guess] == parts[position]["family"])
            total += 1
    return round(correct / total, 3) if total else None


def cv_linear(parts: List[Dict[str, Any]], *, epochs: int = 40, folds: int = 5) -> float | None:
    """linear 后端的同口径 CV，用来决定降级顺序（textcnn → linear → 规则）。"""
    labels = sorted({item["family"] for item in parts})
    if len(parts) < len(labels) * 3:
        return None
    index = {label: position for position, label in enumerate(labels)}
    order = list(range(len(parts)))
    import random

    random.Random(0).shuffle(order)
    correct = total = 0
    for fold in range(folds):
        test = set(order[fold::folds])
        train = [item for position, item in enumerate(parts) if position not in test]
        if len({item["family"] for item in train}) < 2:
            continue
        model = linear.fit_multiclass(
            [item["text"] for item in train],
            [index[item["family"]] for item in train],
            len(labels),
            epochs=epochs,
            seed=fold,
        )
        for position in test:
            guess, _probability = linear.predict_multiclass(model, parts[position]["text"])
            correct += int(labels[guess] == parts[position]["family"])
            total += 1
    return round(correct / total, 3) if total else None


def build_tagger(parts: List[Dict[str, Any]], *, epochs: int) -> Dict[str, Any] | None:
    """先骨架，再降级：textcnn 与 linear 都训练，按 CV 选优；都弱也保留预测供审计。"""
    labels = sorted({item["family"] for item in parts})
    if len(labels) < 2 or len(parts) < 20:
        return None
    index = {label: position for position, label in enumerate(labels)}
    cv_cnn = cv_family(parts, epochs=epochs)
    cv_lin = cv_linear(parts, epochs=max(20, epochs * 3))
    backend = "textcnn" if (cv_cnn or 0) >= (cv_lin or 0) else "linear"
    if backend == "textcnn":
        model = textcnn.fit(
            [item["text"] for item in parts],
            [index[item["family"]] for item in parts],
            len(labels),
            epochs=epochs,
            seed=0,
        )
    else:
        model = linear.fit_multiclass(
            [item["text"] for item in parts],
            [index[item["family"]] for item in parts],
            len(labels),
            epochs=max(20, epochs * 3),
            seed=0,
        )
    return {
        "backend": backend,
        "model": model,
        "labels": labels,
        "cv": max(cv_cnn or 0, cv_lin or 0),
        "cv_textcnn": cv_cnn,
        "cv_linear": cv_lin,
    }


def apply_family(
    parts: List[Dict[str, Any]],
    tagger: Dict[str, Any] | None,
    *,
    min_cv: float,
    min_confidence: float,
) -> Dict[str, int]:
    """模型标签永远写，但 `accepted` 只在 CV 与置信度都过线时为真。

    accepted=false 不是丢弃：它是审计线索 —— 下游知道「这条没通过模型门槛」，
    仍可只看规则标签；这比整块删掉强。
    """
    stats = {"accepted": 0, "degraded": 0, "missing": 0}
    for item in parts:
        if not tagger:
            item["tag_status"] = "rule-only"
            stats["missing"] += 1
            continue
        if tagger["backend"] == "textcnn":
            guess, confidence = textcnn.predict(tagger["model"], item["text"])
        else:
            guess, probability = linear.predict_multiclass(tagger["model"], item["text"])
            confidence = max(probability, 1 - probability)
        label = tagger["labels"][guess]
        accepted = tagger["cv"] >= min_cv and confidence >= min_confidence
        item["model_tags"] = [
            {"label": label, "confidence": round(confidence, 3), "accepted": accepted}
        ]
        item["tag_status"] = "full" if accepted else "degraded"
        stats["accepted" if accepted else "degraded"] += 1
        if accepted and label != item["family"]:
            item["model_mismatch"] = True
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="write 标签系统：模板/零件/润色统一索引")
    parser.add_argument("--root", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--summary", default=None)
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--min-cv", type=float, default=0.6)
    parser.add_argument("--min-confidence", type=float, default=0.6)
    args = parser.parse_args()

    root = Path(args.root).expanduser()
    templates = scan_templates(root)
    parts = scan_parts(root)
    polish = scan_polish(root)
    trained = build_tagger(parts, epochs=args.epochs)
    tag_stats = apply_family(
        parts, trained, min_cv=args.min_cv, min_confidence=args.min_confidence
    )
    mismatches = sum(1 for item in parts if item.get("model_mismatch"))

    items = templates + parts + polish
    inventory = enrich_inventory(items)
    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8"
    )
    summary = [
        "# 标签索引摘要",
        "",
        f"- 模板包: {len(templates)} 条",
        f"- 零件库: {len(parts)} 张卡（族分类器不一致 {mismatches} 张）",
        f"- 润色库: {len(polish)} 段",
        f"- 合计: {len(items)} 条 → `{out.name}`",
        "",
    ]
    if trained:
        summary.append(
            f"- 模型层: {trained['backend']}（textcnn CV {trained['cv_textcnn']} / "
            f"linear CV {trained['cv_linear']}）；accepted {tag_stats['accepted']}，"
            f"降级 {tag_stats['degraded']}（阈值 CV≥{args.min_cv} 且 conf≥{args.min_confidence}）"
        )
        if trained["cv"] < args.min_cv:
            summary.append("  → 当前整体降级：模型标签仅作审计，业务以规则标签为准")
    else:
        summary.append("- 模型层: 样本不足，整体 rule-only")
    if inventory:
        if inventory["top"]:
            summary.append(
                f"- 库存: 参与件孤儿 {inventory['orphans']} 张 / 判定件 {inventory['judgment']} 张 / "
                f"A 类 {inventory['a_class']} 张；引用最高 {inventory['top'][0]['id']}"
                f"（{inventory['top'][0]['usage']} 次）"
            )
            specific = "、".join(
                f"{row['id']}({row['specificity']})" for row in inventory["specific"][:3]
            )
            if specific:
                summary.append(f"- 具体度最高: {specific}")
        else:
            summary.append("- 库存: 无零件卡")
    if args.summary:
        Path(args.summary).expanduser().write_text("\n".join(summary) + "\n", encoding="utf-8")
    print("\n".join(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
