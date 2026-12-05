#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把正文语料编成一条 ids 流，给语言模型训练用。

    python tools/build_lm_corpus.py
    python tools/build_lm_corpus.py --out output/lm

产出（都在 output/ 下，不入库）：

| 文件 | 内容 |
|---|---|
| `corpus.npy` | int32 ids 流，段间用 eos 分隔 |
| `meta.json` | tokenizer 的 sha256、token 数、来源文件数、唯一 token 数 |

为什么段间加 eos：训练时靠它学「句子/段落结束」，采样时也靠它截断。
不加的话整条语料会被当成一句话，模型学不到边界。

唯一 token 数是关键决策数据：Qwen2 全词表 151,936，若直接拿来做 embedding，
`151936 × 256` 就是 3,890 万参数，比整个 transformer 还大。所以这里先量出
「本语料实际用到多少种 token」，再决定要不要收缩词表。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))
sys.path.insert(0, str(ROOT / "tools"))

from paixu.textpipe import build_document  # noqa: E402
from textfilters import is_narrative_line, is_narrative_name  # noqa: E402

DEFAULT_VOCAB = ROOT / "output" / "tokenizer" / "qwen2-1.5b-tokenizer.json"


def strip_wrapping_brackets(line: str) -> str:
    """去掉「整行被括号包裹」的排版，保留内容。

    为什么必须做：蜀山正文 100% 是 `（他说。）（他写。）` 这种包裹格式，
    占语料 70% 以上。不清洗的话模型会把「每句加括号」当成语言模式学进去 ——
    实测采样全是 `（父了。）（她的。）（三笔。）`，可读性被格式噪音吃掉。

    只处理**整行或整行连续包裹**的情况；行内正常括号（如「他（小声）说」）不动。
    """
    s = line.strip()
    if not s.startswith("（") or not s.endswith("）"):
        return line
    parts = re.findall(r"（([^（）]*)）", s)
    if not parts:
        return line
    # 严格校验：所有部分拼回来（含括号）必须正好等于原串，
    # 否则说明中间夹杂了非括号内容（如「（他说）然后走了」），不能动
    if sum(len(part) + 2 for part in parts) != len(s):
        return line
    return "".join(parts)


def narrative_files(root: pathlib.Path) -> list[pathlib.Path]:
    # `"正文" in p.parts` 是**精确匹配**：点子库的目录叫 `02-正文`，会被漏掉 215 章。
    # 改成子串匹配，语料池从 265 文件扩到约 489。
    #
    # ⚠️ 必须排除备份目录（2026-12-05 实测踩到）：
    # `蜀山.../正文.bak-20261205/` 也含「正文」子串，会被当成正文重复收进语料。
    # 该备份是**未清洗括号**的旧版，收进来等于把括号清洗的效果抵消一半。
    # 570 个文件里有 91 个是这种备份 —— 排除后才是真实语料池。
    return sorted(p for p in root.rglob("*.md")
                  if any("正文" in part for part in p.parts)
                  and not any(".bak" in part for part in p.parts)
                  and is_narrative_name(p))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(ROOT / "packages" / "write"))
    parser.add_argument("--vocab", default=str(DEFAULT_VOCAB))
    parser.add_argument("--out", default=str(ROOT / "output" / "lm"))
    parser.add_argument("--keep-brackets", action="store_true",
                        help="保留原文的「整行括号包裹」排版（默认清洗掉）")
    args = parser.parse_args()
    strip_brackets = not args.keep_brackets

    vocab_path = pathlib.Path(args.vocab)
    if not vocab_path.is_file():
        print(f"词表不存在：{vocab_path}\n先跑 python tools/fetch_tokenizer.py", file=sys.stderr)
        return 2

    from paixu.textgen.tokenizer import Tokenizer

    tokenizer = Tokenizer(str(vocab_path))
    eos = 151643  # Qwen2 的 <|endoftext|>

    files = narrative_files(pathlib.Path(args.root))
    if not files:
        print("没有叙事文件（目录里要有 正文/ 子目录）", file=sys.stderr)
        return 2

    stream: list[int] = []
    per_file: list[dict] = []
    kept_lines = dropped_lines = 0
    kept_blocks = 0
    for path in files:
        text = path.read_text("utf-8-sig", errors="ignore")
        # 切分走 L1（`build_document`），与 skeleton_gen / span 用同一条链。
        # 以前这里自己 `re.split` 一遍，改 L1 就得记得同步改 —— 迟早忘。
        document = build_document(text, line_filter=is_narrative_line)
        ids_this: list[int] = []
        for block in document.blocks:
            body = block.text
            if not body.strip():
                continue
            if strip_brackets:
                body = strip_wrapping_brackets(body)
            block_ids = tokenizer.encode(body)
            if not block_ids:
                continue
            kept_blocks += 1
            ids_this.extend(block_ids)
            kept_lines += block.sentence_count
        if not ids_this:
            continue
        # eos 只加在**文件末尾**（一个文件 ≈ 一章）。段内加 eos 会让模型学成
        # 「写十几字就结束」：实测平均段长 16.8 token，采样每条只出 10 来字。
        ids_this.append(eos)
        stream.extend(ids_this)
        per_file.append({"file": str(path.relative_to(ROOT)), "tokens": len(ids_this)})

    array = np.asarray(stream, dtype=np.int32)
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "corpus.npy", array)

    vocab_ids = np.unique(array)
    meta = {
        "vocab_path": str(vocab_path),
        "vocab_sha256": hashlib.sha256(vocab_path.read_bytes()).hexdigest(),
        "vocab_size": len(tokenizer.tokens),
        "tokens": int(array.size),
        "unique_tokens": int(vocab_ids.size),
        "files": len(per_file),
        "kept_lines": kept_lines,
        "dropped_lines": dropped_lines,
        "kept_blocks": kept_blocks,
        "eos": eos,
        "chars_per_token": round(
            sum(len(p.read_text("utf-8-sig", errors="ignore")) for p in files) / array.size, 3),
        "sources": per_file,
    }
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"文件 {meta['files']}   token {meta['tokens']:,}   唯一 token {meta['unique_tokens']:,}")
    print(f"chars/token {meta['chars_per_token']}   词表 {meta['vocab_size']:,}")
    print(f"写到 {out/'corpus.npy'}（{array.nbytes/1024/1024:.1f} MB）")
    print()
    print("词表决策参考：")
    for dim in (128, 192, 256, 384):
        full = meta["vocab_size"] * dim
        pruned = meta["unique_tokens"] * dim
        print(f"  n_embd={dim:<4} 全词表 {full/1e6:>6.1f}M 参数   收缩后 {pruned/1e6:>5.1f}M")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
