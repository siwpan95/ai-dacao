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
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))
sys.path.insert(0, str(ROOT / "tools"))

from paixu.textpipe import build_document  # noqa: E402
from textfilters import is_narrative_line, is_narrative_name  # noqa: E402

DEFAULT_VOCAB = ROOT / "output" / "tokenizer" / "qwen2-1.5b-tokenizer.json"


def narrative_files(root: pathlib.Path) -> list[pathlib.Path]:
    return sorted(p for p in root.rglob("*.md")
                  if "正文" in p.parts and is_narrative_name(p))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(ROOT / "packages" / "write"))
    parser.add_argument("--vocab", default=str(DEFAULT_VOCAB))
    parser.add_argument("--out", default=str(ROOT / "output" / "lm"))
    args = parser.parse_args()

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
