#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨书结构指标：用同一套 L0–L5 跑所有作品，看能否区分风格。

### 为什么做这个

之前的视角是「小说 = 训练语料」，于是纠结 token 够不够。
但 write 下有 19 个作品目录 —— 它们真正的价值是**多样性测试集**：
如果结构指标能把 19 本书分开，说明这层分析有信息量；
如果分不开，说明指标没用，早发现比晚发现好。

    python tools/analyze_books.py
    python tools/analyze_books.py --chars 30000 --json

输出每本书：词性密度、每句子句数、对话比、平均句长、专属用字。
"""
from __future__ import annotations

import argparse
import collections
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))
sys.path.insert(0, str(ROOT / "tools"))

from paixu.textpipe.provider import get_provider, run_provider  # noqa: E402
from paixu.textpipe.segment import build_document  # noqa: E402
from textfilters import is_narrative_line, is_narrative_name  # noqa: E402

BOOKS_ROOT = ROOT / "packages" / "write"


def book_texts(book_dir: pathlib.Path, limit_chars: int) -> list[str]:
    texts: list[str] = []
    total = 0
    for path in sorted(book_dir.rglob("*.md")):
        if not any("正文" in part for part in path.parts):
            continue
        if not is_narrative_name(path):
            continue
        raw = path.read_text("utf-8-sig", errors="ignore")
        kept = [line for line in raw.splitlines() if is_narrative_line(line)]
        if not kept:
            continue
        body = "\n".join(kept)
        texts.append(body)
        total += len(body)
        if total >= limit_chars:
            break
    return texts


def analyze(texts: list[str], provider_name: str = "rule") -> dict | None:
    if not texts:
        return None
    provider = get_provider(provider_name)
    pos_counter: collections.Counter = collections.Counter()
    chars = 0
    sentences = clauses = dialogues = 0

    for text in texts:
        chars += len(text)
        # 对话段：以引号/直角引号开头的叙事行
        for line in text.splitlines():
            if line.startswith(("「", "“", "\"", "『")):
                dialogues += 1
        document = build_document(text)
        run_provider(document, provider, with_chunks=False)
        for sentence in document.sentences():
            sentences += 1
            clauses += max(1, len(sentence.clauses))
            for clause in sentence.clauses:
                for token in clause.tokens:
                    if token.text:
                        pos_counter[token.pos] += 1

    total_tokens = sum(pos_counter.values())
    if not total_tokens:
        return None

    content = sum(pos_counter.get(tag, 0) for tag in ("n", "v", "a", "m", "q"))
    return {
        "chars": chars,
        "sentences": sentences,
        "tokens": total_tokens,
        "avg_sentence": round(chars / max(sentences, 1), 1),
        "clauses_per_sentence": round(clauses / max(sentences, 1), 2),
        "noun_ratio": round(pos_counter.get("n", 0) / total_tokens, 4),
        "verb_ratio": round(pos_counter.get("v", 0) / total_tokens, 4),
        "adj_ratio": round(pos_counter.get("a", 0) / total_tokens, 4),
        "content_ratio": round(content / total_tokens, 4),
        "unknown_ratio": round(pos_counter.get("UNK", 0) / total_tokens, 4),
        "dialogue_ratio": round(dialogues / max(sentences, 1), 4),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--chars", type=int, default=20000, help="每本书取样字数上限")
    parser.add_argument("--provider", default="rule")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    rows = []
    for book_dir in sorted(BOOKS_ROOT.iterdir()):
        if not book_dir.is_dir() or book_dir.name in ("node_modules", "tools"):
            continue
        stats = analyze(book_texts(book_dir, args.chars), args.provider)
        if stats:
            rows.append({"book": book_dir.name, **stats})

    if not rows:
        print("没有可分析的作品", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0

    header = f"{'作品':<20}{'字数':>8}{'句长':>7}{'子句/句':>8}{'名%':>7}{'动%':>7}{'形%':>7}{'对话%':>8}{'UNK%':>7}"
    print(header)
    print("-" * len(header))
    for row in rows:
        name = row["book"][:18]
        print(f"{name:<20}{row['chars']:>8,}{row['avg_sentence']:>7.1f}"
              f"{row['clauses_per_sentence']:>8.2f}{row['noun_ratio'] * 100:>7.1f}"
              f"{row['verb_ratio'] * 100:>7.1f}{row['adj_ratio'] * 100:>7.1f}"
              f"{row['dialogue_ratio'] * 100:>8.1f}{row['unknown_ratio'] * 100:>7.1f}")

    # 区分度：各指标的极差 / 均值
    print("\n区分度（极差 ÷ 均值，越大越能区分作品）：")
    for key, label in (("avg_sentence", "平均句长"), ("clauses_per_sentence", "子句/句"),
                       ("noun_ratio", "名词比"), ("verb_ratio", "动词比"),
                       ("adj_ratio", "形容词比"), ("dialogue_ratio", "对话比")):
        values = [row[key] for row in rows]
        mean = sum(values) / len(values)
        spread = (max(values) - min(values)) / mean if mean else 0
        print(f"  {label:<10}{spread:>7.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
