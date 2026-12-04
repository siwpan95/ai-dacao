#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""write 资产扫描：把三类资产变成机器能用的东西。

write 里真正可复用的不是某一篇小说，而是三层资产：

| 资产 | 形态 | 机器价值 |
|---|---|---|
| 模板包 | 23 份立项/大纲/文风卡/节拍表/润色工程 Markdown | 阈值与流程（文风卡已接进 `--style-check`） |
| 零件库 | 29 张世界机制卡（Markdown 两列表） | **故事块（storylet）**：内容 + 前置条件 + 世界状态影响 |
| 润色包 | `config.base.json` + profiles + 工具 | 按书校准过的 style / quality / deslop 阈值 |

故事块的定义（Emily Short）：一段内容、一组决定它何时能触发的先决条件、播放后对世界状态的影响。
write 的零件卡正好是这三件事的中文工程化版本 —— `压力机制` 是先决条件，
`rule`（REQ/EFF/Δ/ELSE）是效果，`可咬合零件` 是接口。所以这里不再把零件当「设定摘抄」，
而是解析成结构化记录：id / 类型 / 抽象层 / 压力 / band / phase / rule / 咬合 / 互斥。

**只读**：扫描不修改 write 任何文件；产物写到 `--write-out` 指定的目录。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Sequence

CARD_RE = re.compile(r"^##\s+`(WB-[A-Z]+-\d+)`\s*(.+?)\s*$")
ROW_RE = re.compile(r"^\|\s*([^|]+?)\s*\|\s*(.*?)\s*$")
PART_TYPES = {
    "INST": "制度",
    "MECH": "机制",
    "GEO": "地理",
    "ECON": "经济",
    "HIST": "历史",
    "INFO": "信息",
    "IFACE": "接口",
    "ART": "技艺",
}
FIELD_MAP = {
    "零件名": "name",
    "抽象层": "layer",
    "一句话定义": "one_liner",
    "压力机制": "pressure",
    "band": "band",
    "phase": "phase",
    "rule": "rule",
    "行程激活差异": "activation",
    "可咬合零件": "fits_raw",
    "互斥零件": "excludes_raw",
    "装配角色": "role",
    "内核层": "kernel",
}
TEMPLATE_KINDS = (
    ("文风卡", "文风卡"),
    ("节拍", "节拍表"),
    ("润色", "润色"),
    ("大纲", "大纲"),
    ("世界观", "世界观"),
    ("人物卡", "人物卡"),
    ("合规", "合规"),
    ("喜剧", "喜剧"),
    ("程序化", "程序化"),
)


def _clean(value: str) -> str:
    return value.replace("**", "").strip()


def parse_parts(directory: Path) -> Dict[str, Any]:
    """解析零件库卡片：一个 ``## \\`WB-…\\`` 一段。"""
    directory = Path(directory)
    records: List[Dict[str, Any]] = []
    if not directory.is_dir():
        return {"records": [], "files": 0, "missing": []}
    files = sorted(path for path in directory.glob("0[2-5]-*.md") if path.is_file())
    for path in files:
        current: Dict[str, Any] | None = None
        for line in path.read_text("utf-8-sig", errors="ignore").splitlines():
            card = CARD_RE.match(line)
            if card:
                if current:
                    records.append(current)
                part_id, name = card.group(1), card.group(2)
                prefix = part_id.split("-")[1]
                current = {
                    "id": part_id,
                    "name": _clean(name),
                    "type": PART_TYPES.get(prefix, prefix),
                    "source": path.name,
                }
                continue
            if current is None:
                continue
            row = ROW_RE.match(line)
            if not row:
                continue
            key = _clean(row.group(1))
            field = FIELD_MAP.get(key)
            if not field:
                continue
            current[field] = _clean(row.group(2).rstrip("|"))
        if current:
            records.append(current)

    missing: List[Dict[str, str]] = []
    for record in records:
        record["fits"] = re.findall(r"WB-[A-Z]+-\d{4}", record.pop("fits_raw", "") or "")
        record["excludes"] = re.findall(r"WB-[A-Z]+-\d{4}", record.pop("excludes_raw", "") or "")
        gaps = [name for name, key in (("压力机制", "pressure"), ("行程激活差异", "activation")) if not record.get(key)]
        record["complete"] = not gaps
        if gaps:
            missing.append({"id": record["id"], "missing": gaps})
    return {"records": records, "files": len(files), "missing": missing}


def scan_templates(directory: Path) -> Dict[str, Any]:
    directory = Path(directory)
    items: List[Dict[str, Any]] = []
    if not directory.is_dir():
        return {"items": [], "count": 0, "kinds": {}}
    for path in sorted(directory.glob("*.md")):
        if path.name.startswith("00-") or path.name.startswith("MANIFEST"):
            continue
        text = path.read_text("utf-8-sig", errors="ignore")
        title = next((line.lstrip("# ").strip() for line in text.splitlines() if line.startswith("# ")), path.stem)
        kind = next((label for keyword, label in TEMPLATE_KINDS if keyword in path.name or keyword in title), "其他")
        items.append(
            {
                "file": path.name,
                "title": title[:80],
                "kind": kind,
                "chars": len(text),
                "has_ranges": bool(re.search(r"\d+\s*[~–-]\s*\d+", text)),
            }
        )
    kinds: Dict[str, int] = {}
    for item in items:
        kinds[item["kind"]] = kinds.get(item["kind"], 0) + 1
    return {"items": items, "count": len(items), "kinds": kinds}


def find_polish(root: Path) -> List[Path]:
    root = Path(root)
    return sorted(path for path in root.rglob("config.base.json") if path.is_file())


def polish_to_profile(config_path: Path) -> Dict[str, Any]:
    """把润色包阈值映射成 style profile（只映射语义等价的项）。"""
    data = json.loads(Path(config_path).read_text("utf-8-sig"))
    style = data.get("style") or {}
    quality = data.get("quality") or {}
    constraints: Dict[str, Dict[str, float]] = {}
    if style.get("avg_sentence"):
        constraints["avg_chars"] = {"min": float(style["avg_sentence"])}
    if style.get("long_ratio"):
        constraints["long_share_25"] = {"threshold": 25, "min": round(float(style["long_ratio"]) / 100, 3)}
    if quality.get("short8_min"):
        constraints["short_share_8"] = {"threshold": 8, "min": round(float(quality["short8_min"]) / 100, 3)}
    if quality.get("semicolon_max"):
        constraints["semicolon_per_1000"] = {"max": float(quality["semicolon_max"])}
    if quality.get("cv_min"):
        constraints["cv"] = {"min": float(quality["cv_min"])}
    return {
        "id": f"write-polish-{Path(config_path).parent.name}",
        "source": str(config_path).replace("\\", "/"),
        "constraints": constraints,
        "banned": [],
    }


def scan_from_index(path: Path) -> Dict[str, Any] | None:
    """优先读 write 的标签索引：115 条一次读完，不再重扫 Markdown。"""
    path = Path(path)
    if not path.is_file():
        return None
    parts: List[Dict[str, Any]] = []
    templates: List[Dict[str, Any]] = []
    polish = 0
    for line in path.read_text("utf-8-sig").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = item.get("kind")
        if kind == "part":
            parts.append(
                {
                    "id": item.get("id", ""),
                    "name": item.get("title", ""),
                    "type": item.get("family", "零件"),
                    "source": item.get("source", ""),
                    "complete": True,
                    "tags": item.get("tags", []),
                }
            )
        elif kind == "template":
            templates.append({"title": item.get("title", ""), "tags": item.get("tags", [])})
        elif kind == "polish":
            polish += 1
    if not parts and not templates:
        return None
    kinds: Dict[str, int] = {"模板": len(templates)}
    return {
        "parts": {"records": parts, "files": 0, "missing": [], "source": "index"},
        "templates": {"count": len(templates), "kinds": kinds, "source": "index"},
        "polish_count": polish,
    }


def scan_write(root: Path) -> Dict[str, Any]:
    root = Path(root)
    import time

    started = time.perf_counter()
    indexed = scan_from_index(root / "PKM" / "02-索引" / "标签索引.jsonl")
    if indexed:
        polish_paths = find_polish(root)
        indexed.update(
            {
                "root": str(root),
                "polish": [polish_to_profile(path) for path in polish_paths],
                "polish_sources": [str(path) for path in polish_paths],
                "indexed": True,
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
            }
        )
        return indexed

    parts = parse_parts(root / "零件库")
    templates = scan_templates(root / "通用模板包")
    polish_paths = find_polish(root)
    polish = [polish_to_profile(path) for path in polish_paths]
    return {
        "root": str(root),
        "parts": parts,
        "templates": templates,
        "polish": polish,
        "polish_sources": [str(path) for path in polish_paths],
        "indexed": False,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
    }


def summarize(report: Dict[str, Any], out: str | None = None) -> List[str]:
    parts, templates = report["parts"], report["templates"]
    source = "索引" if report.get("indexed") else "Markdown"
    lines = [f"write 资产: {report['root']}（来源 {source}，{report.get('elapsed_ms', '?')} ms）"]
    count_by_type: Dict[str, int] = {}
    for record in parts["records"]:
        count_by_type[record["type"]] = count_by_type.get(record["type"], 0) + 1
    type_text = " / ".join(f"{name} {count}" for name, count in sorted(count_by_type.items()))
    lines.append(
        f"  零件库: {len(parts['records'])} 张卡（{type_text or '—'}），"
        f"硬门不全 {len(parts['missing'])} 张"
    )
    kinds = " / ".join(f"{name} {count}" for name, count in sorted(templates["kinds"].items()))
    lines.append(f"  模板包: {templates['count']} 份（{kinds or '—'}）")
    if report["polish"]:
        profile = report["polish"][0]
        lines.append(
            f"  润色包: {len(report['polish'])} 个 profile，"
            f"可映射 {len(profile['constraints'])} 条约束 → {profile['id']}"
        )
    else:
        lines.append("  润色包: 没找到 config.base.json")
    if out:
        lines.append(f"  产物: {out}（parts.jsonl / style-profile.yaml / manifest.json）")
    return lines


def write_assets(root: Path, out: Path) -> Dict[str, Any]:
    """扫描并落盘；返回报告。只写 out 目录，不动 write。"""
    report = scan_write(root)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "parts.jsonl").open("w", encoding="utf-8") as handle:
        for record in report["parts"]["records"]:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    manifest: Dict[str, Any] = {
        "root": report["root"],
        "parts": len(report["parts"]["records"]),
        "parts_missing": report["parts"]["missing"],
        "templates": report["templates"]["count"],
        "polish": len(report["polish"]),
    }
    if report["polish"]:
        import yaml

        profile = report["polish"][0]
        (out / "style-profile.yaml").write_text(
            yaml.safe_dump(profile, allow_unicode=True, sort_keys=False), encoding="utf-8"
        )
        manifest["style_profile"] = profile["id"]
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    report["out"] = str(out)
    report["manifest"] = manifest
    return report
