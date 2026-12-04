#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""骨架生成：句形从语料统计，槽位从**同一段落**取，再用 n-gram 重排。

与模板生成的区别：模板是人写的 33 个骨架 + 手写词库（所以只能写一个域）；
这里是纯统计 —— 换一本书，骨架分布与分句池自动变成那本书的。

    python tools/skeleton_gen.py -n 10 --corpus "packages/write/蜀山之撼天凡蚁登天路漫漫"
    python tools/skeleton_gen.py -n 5 --corpus <dir> --json

三条设计约束（都来自实测）：
1. **行级过滤**：`---# 第 25 章` 这类行不进语料（`textfilters.is_narrative_line`）；
2. **同段取样**：同一句的分句取自**同一段落**，而不是全库随机 —— 全库随机会让
   分句主题不连（原型 4 例里有 1 例因此语义勉强）；
3. **重排**：每条位子生成 k 倍候选，用 3-gram 对数似然挑最像该书的。
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import pathlib
import random
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from textfilters import acceptable, is_narrative_line, is_narrative_name  # noqa: E402

SPLIT = re.compile(r"[，。！？；：]")


def bucket(n: int) -> str:
    return "1-5" if n <= 5 else "6-10" if n <= 10 else "11-15" if n <= 15 else "16+"


def load_paragraphs(corpus: pathlib.Path) -> list[list[str]]:
    """按段落返回分句列表；段落是「语义近似单位」，同段取样靠它。"""
    paragraphs: list[list[str]] = []
    for path in sorted(corpus.rglob("*.md")):
        if "正文" not in path.parts or not is_narrative_name(path):
            continue
        text = path.read_text("utf-8-sig", errors="ignore")
        for block in re.split(r"\n\s*\n", text):
            clauses: list[str] = []
            for raw in block.split("\n"):
                if not is_narrative_line(raw):
                    continue
                for piece in SPLIT.split(raw.strip()):
                    piece = piece.strip()
                    if len(piece) < 4 or not acceptable(piece + "。"):
                        continue
                    clauses.append(piece)
            if len(clauses) >= 2:
                paragraphs.append(clauses)
    return paragraphs


class NgramScorer:
    """3-gram 平均对数似然：分高 = 更像该语料。用于在一批候选里挑最顺的。"""

    def __init__(self, sentences: list[str], order: int = 3) -> None:
        self.order = order
        self.chain: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        for sentence in sentences:
            padded = "^" * (order - 1) + sentence + "$"
            for i in range(len(padded) - order + 1):
                self.chain[padded[i:i + order - 1]][padded[i + order - 1]] += 1

    def score(self, text: str) -> float:
        if not text:
            return -99.0
        padded = "^" * (self.order - 1) + text + "$"
        total, hits = 0.0, 0
        for i in range(len(padded) - self.order + 1):
            nxt = self.chain.get(padded[i:i + self.order - 1])
            if nxt:
                count = sum(nxt.values())
                total += math.log(max(nxt.get(padded[i + self.order - 1], 0), 1e-6) / count)
                hits += 1
        return total / max(hits, 1)


def build(paragraphs: list[list[str]], rng: random.Random):
    """统计骨架频次，并按长度桶建全库池（段落内找不到时兜底）。"""
    shapes: collections.Counter = collections.Counter()
    global_pool: dict[str, list[str]] = collections.defaultdict(list)
    for clauses in paragraphs:
        shapes[(len(clauses), tuple(bucket(len(c)) for c in clauses))] += 1
        for clause in clauses:
            global_pool[bucket(len(clause))].append(clause)
    return shapes, global_pool


def compose(shapes, paragraphs, global_pool, rng: random.Random):
    """按高频骨架拼一条；优先同段取样，找不到才退全库。"""
    if not shapes:
        return None
    shape = rng.choices(list(shapes), weights=list(shapes.values()), k=1)[0]
    n_clause, buckets = shape

    candidates = [p for p in paragraphs if len(p) >= n_clause]
    if candidates:
        pool = rng.choice(candidates)
        by_bucket: dict[str, list[str]] = collections.defaultdict(list)
        for clause in pool:
            by_bucket[bucket(len(clause))].append(clause)
        picked, same_paragraph, used = [], True, set()
        for size in buckets:
            # 同一句里不能出现重复分句：实测未去重时产出
            # 「纸在空气里翻一个身，纸在空气里翻一个身。」
            options = [c for c in (by_bucket.get(size) or global_pool.get(size) or [])
                       if c not in used]
            if not options:
                return None
            if not by_bucket.get(size):
                same_paragraph = False
            pick = rng.choice(options)
            used.add(pick)
            picked.append(pick)
        return {"text": "，".join(picked) + "。",
                "skeleton": f"{n_clause}分句/" + "+".join(buckets),
                "same_paragraph": same_paragraph}

    picked, used = [], set()
    for size in buckets:
        options = [c for c in (global_pool.get(size) or []) if c not in used]
        if not options:
            return None
        pick = rng.choice(options)
        used.add(pick)
        picked.append(pick)
    return {"text": "，".join(picked) + "。",
            "skeleton": f"{n_clause}分句/" + "+".join(buckets),
            "same_paragraph": False}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", help="书目录（含 正文/ 子目录）")
    parser.add_argument("--list-books", action="store_true",
                        help="列出 write 下有可用叙事段落的书与段数")
    parser.add_argument("-n", type=int, default=5)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--rerank-k", type=int, default=3, help="每条位子生成几倍候选再挑")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.list_books:
        root = pathlib.Path(args.corpus or (ROOT / "packages" / "write"))
        rows = []
        for book in sorted(p for p in root.iterdir() if p.is_dir()):
            paragraphs = load_paragraphs(book)
            if paragraphs:
                rows.append((book.name, len(paragraphs)))
        print(f"{'书':<30}{'段落':>8}")
        for name, count in sorted(rows, key=lambda kv: -kv[1]):
            print(f"{name:<30}{count:>8}")
        print(f"\n可用 {len(rows)} 本")
        return 0

    if not args.corpus:
        print("需要 --corpus 或 --list-books", file=sys.stderr)
        return 2

    corpus = pathlib.Path(args.corpus)
    if not corpus.is_dir():
        print(f"语料目录不存在：{corpus}", file=sys.stderr)
        return 2

    paragraphs = load_paragraphs(corpus)
    if not paragraphs:
        print(f"没有可用的叙事段落：{corpus}", file=sys.stderr)
        return 2

    shapes, global_pool = build(paragraphs, random.Random(args.seed))
    scorer = NgramScorer([c for p in paragraphs for c in p])
    rng = random.Random(args.seed)

    out = []
    for index in range(args.n):
        best = None
        for _ in range(max(1, args.rerank_k)):
            candidate = compose(shapes, paragraphs, global_pool, rng)
            if candidate is None:
                continue
            candidate["score"] = round(scorer.score(candidate["text"]), 3)
            if best is None or candidate["score"] > best["score"]:
                best = candidate
        if best:
            best["id"] = f"sk-{args.seed}-{index + 1:03d}"
            out.append(best)

    if args.json:
        print(json.dumps({"paragraphs": len(paragraphs),
                          "shapes": len(shapes),
                          "items": out}, ensure_ascii=False, indent=1))
    else:
        for item in out:
            print(item["text"])
    return 0 if out else 1


if __name__ == "__main__":
    raise SystemExit(main())
