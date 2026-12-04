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
        ids_this: list[int] = []
        # 按**段落**切，不是按行：行级 eos 会让模型学成「一行就结束」
        # （实测语料 119K 行 / 1.93M token，平均一行只有 16 token，采样每条只出 10 来字）。
        # 段落是语义单元，段长 20–60 token，模型才有机会写出完整的一段。
        for block in re.split(r"\n\s*\n", text):
            parts: list[str] = []
            for line in block.splitlines():
                if not is_narrative_line(line):
                    dropped_lines += 1
                    continue
                kept_lines += 1
                parts.append(line.strip())
            if not parts:
                continue
            body = "".join(parts) if all(p.endswith(("。", "！", "？", "」", "”")) for p in parts) \
                else "，".join(parts)
            block_ids = tokenizer.encode(body)
            if not block_ids:
                continue
            kept_blocks += 1
            ids_this.extend(block_ids)
        if not ids_this:
            continue
        # eos 只加在**文件末尾**（一个文件 ≈ 一章）。段内加 eos 会让模型学成
        # 「写十几字就结束」：实测平均段长 16.8 token，采样每条只出 10 来字。
        # 章末 eos 让模型学「这一章写完了」，中间则是连续文本。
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
