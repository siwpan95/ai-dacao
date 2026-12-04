#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""规则版词表的**域覆盖率**报告：同一个 annotator，在不同语料上差多少。

### 为什么需要它

F4 实测出两个数：gold 集 UNK 1.5%、生成产物 UNK 46.4%。
但这两个都不是「目标域」——目标是写小说，该看的是**小说正文**的覆盖率。

不量就不知道规则版能不能用在生产上，只能凭印象说「大概不行」。

    python tools/coverage_report.py
    python tools/coverage_report.py --json

三组对照：

| 组 | 来源 | 含义 |
|---|---|---|
| 正文语料 | `packages/write/*/正文` | **目标域**：要仿写的书 |
| 生成产物 | `output/pipeline/archive` | 生产域：模型实际写出来的东西 |
| gold | `eval/textpipe_gold.jsonl` | 评测域：手标的短句 |

输出：UNK 比例、高频未覆盖字（按出现次数排）、建议补的字。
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

MAX_CHARS_PER_DOC = 4000          # 每篇只取前若干字，够统计；全书跑太慢


def corpus_texts(root: pathlib.Path, limit: int = 30) -> list[str]:
    texts: list[str] = []
    files = [p for p in sorted(root.rglob("*.md"))
             if "正文" in p.parts and is_narrative_name(p)][:limit]
    for path in files:
        text = path.read_text("utf-8-sig", errors="ignore")
        kept = [line for line in text.splitlines() if is_narrative_line(line)]
        if kept:
            texts.append("\n".join(kept)[:MAX_CHARS_PER_DOC])
    return texts


def product_texts(limit: int = 60) -> list[str]:
    archive = ROOT / "output" / "pipeline" / "archive"
    files = sorted(archive.glob("*.jsonl"))[-1:] if archive.is_dir() else []
    if not files:
        return []
    rows = [json.loads(line) for line in files[0].read_text("utf-8").splitlines()
            if line.strip()]
    return [row.get("text", "") for row in rows[:limit] if row.get("text")]


def gold_texts() -> list[str]:
    path = ROOT / "eval" / "textpipe_gold.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line)["text"] for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def measure(name: str, texts: list[str], provider_name: str = "rule",
            lexicon: str | None = None) -> dict:
    if not texts:
        return {"group": name, "docs": 0, "tokens": 0, "unk": 0, "unk_rate": 0.0,
                "top_unknown": []}
    provider = get_provider(provider_name, {"lexicon": lexicon} if lexicon else None)
    unknown = collections.Counter()
    total = unk = 0
    for text in texts:
        document = build_document(text)
        run_provider(document, provider, with_chunks=False)
        for sentence in document.sentences():
            for clause in sentence.clauses:
                for token in clause.tokens:
                    if not token.text:
                        continue
                    total += 1
                    if token.pos == "UNK":
                        unk += 1
                        unknown[token.text] += 1
    return {"group": name, "docs": len(texts), "tokens": total, "unk": unk,
            "unk_rate": round(unk / total, 4) if total else 0.0,
            "top_unknown": unknown.most_common(12)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--provider", default="rule")
    parser.add_argument("--lexicon", default=None,
                        help="自动词表路径（tools/build_lexicon.py 产出）")
    args = parser.parse_args()

    groups = [
        measure("正文语料（目标域）", corpus_texts(ROOT / "packages" / "write"),
                args.provider, args.lexicon),
        measure("生成产物（生产域）", product_texts(), args.provider, args.lexicon),
        measure("gold（评测域）", gold_texts(), args.provider, args.lexicon),
    ]

    if args.json:
        print(json.dumps(groups, ensure_ascii=False, indent=1))
    else:
        print(f"{'组':<20}{'文档':>6}{'token':>9}{'UNK':>8}{'比例':>8}")
        for item in groups:
            print(f"{item['group']:<20}{item['docs']:>6}{item['tokens']:>9}"
                  f"{item['unk']:>8}{item['unk_rate'] * 100:>7.1f}%")
        print("\n各组高频未覆盖字（前 12）：")
        for item in groups:
            if item["top_unknown"]:
                chars = "".join(char for char, _ in item["top_unknown"])
                print(f"  {item['group']}: {chars}")
            else:
                print(f"  {item['group']}: （无）")
        print("\n说明：UNK 是规则词表没覆盖到的字，不是错误标注。"
              "\n      比例高说明该域的用字超出词表，规则版的标签不可信 —— 该切 provider 或扩词表。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
