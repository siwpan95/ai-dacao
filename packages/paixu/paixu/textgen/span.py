#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一坐标契约：token / AST / 卡片共用一套 span。

口径（吸收 govrule M1 调研）：
- byte：0-based，end 为 exclusive；
- line / column：1-based，column 按 UTF-8 字节计（不是字符数）；
- 同一段文本的 token 片段与 AST 节点必须能落到同一坐标系，否则不叫统一口径。

CLI:
    python -m paixu.textgen.span --file ../write/格物录/02-世界观圣经-格物录.md --check
"""
from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, Iterable, List

from .tokenizer import get_tokenizer


@dataclass
class Span:
    start_byte: int
    end_byte: int
    line: int
    column: int
    end_line: int
    end_column: int


def _line_starts(text: str) -> List[int]:
    starts = [0]
    for match in re.finditer("\n", text):
        starts.append(match.end())
    return starts


def span_at(text: str, start: int, end: int, starts: List[int] | None = None) -> Span:
    starts = starts or _line_starts(text)
    byte_starts = [len(text[:index].encode("utf-8")) for index in starts]
    start_byte = len(text[:start].encode("utf-8"))
    end_byte = len(text[:end].encode("utf-8"))
    def locate(offset: int) -> tuple[int, int]:
        lo, hi = 0, len(byte_starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if byte_starts[mid] <= offset:
                lo = mid
            else:
                hi = mid - 1
        return lo + 1, offset - byte_starts[lo] + 1
    line, column = locate(start_byte)
    end_line, end_column = locate(max(start_byte, end_byte - 1))
    return Span(start_byte, end_byte, line, column, end_line, end_column + 1)


PIECE = re.compile(r" ?[A-Za-z]+| ?\d+|[\u4e00-\u9fff]|[^\s]")


def token_spans(text: str, tokenizer) -> List[Dict]:
    """按片段给 token 坐标；一个片段内的多个 token 共享片段 span（tokenizer 不暴露子偏移）。"""
    rows = []
    for match in PIECE.finditer(text):
        piece = match.group(0)
        rows.append({"ids": tokenizer.encode(piece), "piece": piece,
                     "span": asdict(span_at(text, match.start(), match.end()))})
    return rows


CARD_HEAD = re.compile(r"^##\s+`?(?P<id>WB-[A-Z]+-\d{4})`?", re.M)
ROW = re.compile(r"^\|\s*(?P<key>[^|]+?)\s*\|\s*(?P<value>[^|]+?)\s*\|", re.M)


def card_ast(text: str) -> List[Dict]:
    """最小 AST：卡片头 + 字段行，全部带统一 span。"""
    starts = _line_starts(text)
    heads = list(CARD_HEAD.finditer(text))
    nodes = []
    for index, head in enumerate(heads):
        end = heads[index + 1].start() if index + 1 < len(heads) else len(text)
        fields = []
        for row in ROW.finditer(text, head.end(), end):
            fields.append({"key": row.group("key").strip(), "value": row.group("value").strip(),
                           "span": asdict(span_at(text, row.start(), row.end(), starts))})
        nodes.append({"type": "card", "id": head.group("id"),
                      "span": asdict(span_at(text, head.start(), end, starts)),
                      "fields": fields})
    return nodes


def count_cards(root) -> int:
    total = 0
    for path in Path(root).rglob("*.md"):
        try:
            text = path.read_text("utf-8-sig", errors="ignore")
        except OSError:
            continue
        total += len(CARD_HEAD.findall(text))
    return total


def check(text: str, tokenizer=None, with_tokens: bool = False) -> Dict:
    starts = _line_starts(text)
    problems = []
    if with_tokens and tokenizer is not None:
        spans = [Span(**row["span"]) for row in token_spans(text, tokenizer)]
        for left, right in zip(spans, spans[1:]):
            if left.end_byte > right.start_byte:
                problems.append(f"片段重叠: {left.end_byte} > {right.start_byte}")
    for node in card_ast(text):
        span = Span(**node["span"])
        if not (0 <= span.start_byte <= span.end_byte <= len(text.encode("utf-8"))):
            problems.append(f"越界: {node['id']}")
        for field in node["fields"]:
            child = Span(**field["span"])
            if child.start_byte < span.start_byte or child.end_byte > span.end_byte:
                problems.append(f"子节点越界: {node['id']}.{field['key']}")
    return {"ok": not problems, "problems": problems, "cards": len(card_ast(text))}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    parser.add_argument("--tokens", default=None, help="tokenizer JSON；不传则只验 AST")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    text = Path(args.file).expanduser().read_text("utf-8-sig")
    tokenizer = get_tokenizer(args.tokens) if args.tokens and Path(args.tokens).is_file() else None
    if args.check:
        import json
        print(json.dumps(check(text, tokenizer), ensure_ascii=False, indent=1))
        return 0
    for node in card_ast(text)[:3]:
        print(node["id"], node["span"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
