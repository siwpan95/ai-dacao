#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识库问答（吸收 write-agent 的引用纪律）：无依据就答「未查到」。

    python tools/kb_ask.py "否证优先" 
    python tools/kb_ask.py "量子计算机运维手册"   # 应输出「未查到」

每条引用带文档名 + 行号区间 + 片段。只读 PKM/index.json 与源文档，不改文件。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
# 索引缓存 2026-12-05 起落 output/pkm/；回退旧位置兼容未重建的他机状态。
_CACHE = ROOT / "output" / "pkm" / "index.json"
INDEX = _CACHE if _CACHE.is_file() else ROOT / "PKM" / "index.json"
MAX_SNIPPET = 240


def tokens(query: str) -> List[str]:
    words = re.findall(r"[a-z0-9_]{2,}", query.lower())
    han = re.sub(r"[^\u4e00-\u9fff]", "", query)
    bigrams = [han[i : i + 2] for i in range(len(han) - 1)]
    return list(dict.fromkeys(words + bigrams))


def search(query: str, top: int = 3) -> List[Dict]:
    index = json.loads(INDEX.read_text("utf-8"))
    docs = index.get("docs", [])
    terms = index.get("terms", {})
    query_tokens = tokens(query)
    if not query_tokens:
        return []
    hits: Dict[int, int] = {}
    for token in query_tokens:
        for doc_id in terms.get(token, [])[:200]:
            hits[doc_id] = hits.get(doc_id, 0) + 1
    if not hits:
        return []
    ranked = sorted(hits.items(), key=lambda pair: (-pair[1], pair[0]))[:top]
    # 相关性闸门：至少两个不同查询词命中，或单个长词（≥3 字）精确命中
    if len(query_tokens) >= 2 and max(hits.values()) < 2 and not any(len(t) >= 3 and t in terms for t in query_tokens):
        return []
    results = []
    for doc_id, score in ranked:
        path = ROOT / docs[doc_id]["path"]
        if not path.is_file():
            continue
        lines = path.read_text("utf-8-sig", errors="ignore").splitlines()
        # 严格闸门：证据行必须包含完整查询短语；只有零散 bigram 命中视为弱命中，
        # 不给引用（吸收 write-agent「无依据就答未查到」的纪律）。
        needle = re.sub(r"\s+", "", query)
        matched = [i for i, line in enumerate(lines) if needle in re.sub(r"\s+", "", line)]
        if not matched:
            continue
        start, end = matched[0] + 1, matched[-1] + 1
        snippet = " ".join(lines[matched[0]].strip().split())[:MAX_SNIPPET]
        results.append({"doc": docs[doc_id]["path"], "line_start": start, "line_end": end, "snippet": snippet, "hits": score})
    return results


def main() -> int:
    if len(sys.argv) < 2:
        print("用法: python tools/kb_ask.py <query>")
        return 2
    query = " ".join(sys.argv[1:])
    results = search(query)
    if not results:
        print("未查到：知识库中没有可支撑该问题的证据。")
        return 0
    print(f"找到 {len(results)} 条依据：\n")
    for item in results:
        print(f"- {item['doc']}  L{item['line_start']}–{item['line_end']}")
        print(f"  {item['snippet']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
