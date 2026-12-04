#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第二实现：tree-sitter CST（默认不 import，装 `paixu[cst]` 后可用）。

与 `span.py` 的纯 Python AST 并存：
- 默认路径：`span.card_ast`，零依赖；
- 第二路径：本模块，保留每个 token/标记的字节与行列，适合要精确标点的场景。

CLI:
    python -m paixu.textgen.cst --file ../write/零件库/02-制度型零件.md
    python -m paixu.textgen.cst --file ... --check
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List


def parse(text: str, limit: int = 5000) -> List[Dict[str, Any]]:
    try:
        from tree_sitter import Language, Parser
        import tree_sitter_markdown
    except ImportError as exc:  # pragma: no cover - 默认路径不触发
        raise RuntimeError("CST 第二实现未安装：pip install 'paixu[cst]'") from exc

    parser = Parser(Language(tree_sitter_markdown.language()))
    tree = parser.parse(text.encode("utf-8"))
    rows: List[Dict[str, Any]] = []

    def walk(node) -> None:
        if len(rows) >= limit:
            return
        rows.append({
            "type": node.type,
            "start_byte": node.start_byte,
            "end_byte": node.end_byte,
            "start_line": node.start_point[0] + 1,
            "start_column": node.start_point[1] + 1,
            "end_line": node.end_point[0] + 1,
            "end_column": node.end_point[1] + 1,
        })
        for child in node.children:
            walk(child)

    walk(tree.root_node)
    return rows


def check(text: str) -> Dict[str, Any]:
    nodes = parse(text)
    problems = []
    total = len(text.encode("utf-8"))
    for node in nodes:
        if not (0 <= node["start_byte"] <= node["end_byte"] <= total):
            problems.append(f"越界: {node['type']}")
    return {"ok": not problems, "problems": problems, "nodes": len(nodes)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--limit", type=int, default=5000)
    args = parser.parse_args()
    text = Path(args.file).expanduser().read_text("utf-8-sig")
    if args.check:
        print(json.dumps(check(text), ensure_ascii=False, indent=1))
        return 0
    for node in parse(text, args.limit)[:40]:
        print(f"{node['start_line']}:{node['start_column']}-{node['end_line']}:{node['end_column']}  "
              f"{node['type']}  [{node['start_byte']}:{node['end_byte']}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
