"""F2b 前置对照：旧切分（行级标点切）vs 新切分（块→句→子句）差多少。

不先量就切换，等于把阈值校准建立在猜测上。
"""
import collections
import pathlib
import sys

ROOT = pathlib.Path("G:/repos/ai-dacao")
sys.path.insert(0, str(ROOT / "packages" / "paixu"))
sys.path.insert(0, str(ROOT / "tools"))

import skeleton_gen as sg  # noqa: E402
from paixu.textpipe import build_document  # noqa: E402
from textfilters import acceptable, is_narrative_line, is_narrative_name  # noqa: E402


def old_clauses(corpus: pathlib.Path):
    paragraphs = sg.load_paragraphs(corpus)
    return [clause for paragraph in paragraphs for clause in paragraph], len(paragraphs)


def new_clauses(corpus: pathlib.Path):
    clauses, blocks = [], 0
    for path in sorted(corpus.rglob("*.md")):
        if "正文" not in path.parts or not is_narrative_name(path):
            continue
        text = path.read_text("utf-8-sig", errors="ignore")
        # 与旧实现完全相同的过滤条件（≥4 字 + acceptable），只换切分器
        document = build_document(
            text, path=str(path), line_filter=is_narrative_line,
            clause_filter=lambda c: len(c) >= 4 and acceptable(c + "。"))
        # 与旧实现同条件：只统计「≥2 子句的段/块」。一个分句不成骨架。
        for block in document.blocks:
            pieces = [clause.text.strip() for sentence in block.sentences
                      for clause in (sentence.clauses or []) if clause.text.strip()]
            if len(pieces) >= 2:
                clauses.extend(pieces)
                blocks += 1
    return clauses, blocks


def bucket(n: int) -> str:
    return "1-5" if n <= 5 else "6-10" if n <= 10 else "11-15" if n <= 15 else "16+"


def digest(name, clauses, blocks):
    lengths = [len(c) for c in clauses]
    dist = collections.Counter(bucket(v) for v in lengths)
    total = sum(dist.values()) or 1
    print(f"\n{name}")
    print(f"  单元数 {len(clauses):,}   段落/块 {blocks:,}   平均长度 {sum(lengths)/total:.1f} 字")
    print(f"  长度分布: ", {k: f"{dist[k]/total*100:.1f}%" for k in ("1-5", "6-10", "11-15", "16+")})
    return dist, total


def tv(a, at, b, bt):
    keys = set(a) | set(b)
    return sum(abs(a.get(k, 0) / at - b.get(k, 0) / bt) for k in keys) / 2


def main() -> int:
    corpus = ROOT / "packages" / "write" / "蜀山之撼天凡蚁登天路漫漫"
    old, old_blocks = old_clauses(corpus)
    new, new_blocks = new_clauses(corpus)

    old_dist, old_total = digest("旧：行级 + 标点切", old, old_blocks)
    new_dist, new_total = digest("新：块→句→子句", new, new_blocks)

    print(f"\n长度分布总变差 {tv(old_dist, old_total, new_dist, new_total):.3f}")
    print(f"单元数变化 {len(old):,} → {len(new):,} ({(len(new)-len(old))/max(len(old),1)*100:+.1f}%)")

    old_set = collections.Counter(c.strip() for c in old)
    new_set = collections.Counter(c.strip() for c in new)
    overlap = sum(min(old_set[k], new_set[k]) for k in old_set.keys() & new_set.keys())
    print(f"文本完全相同的单元 {overlap:,}（占新 {overlap/max(len(new),1)*100:.1f}%）")

    print("\n旧独有前 5：")
    for text, _ in old_set.most_common(200):
        if text not in new_set:
            print(f"  {text[:50]}")
            break
    print("\n新独有前 5（含标点的句子，说明旧实现把它当子句了）：")
    shown = 0
    for text, _ in new_set.most_common(300):
        if text not in old_set:
            print(f"  {text[:50]}")
            shown += 1
            if shown >= 5:
                break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
