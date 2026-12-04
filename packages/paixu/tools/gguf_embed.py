#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 GGUF 取 token embedding，导出「汉字 → 预训练向量」矩阵给自研小模型。

DeepSeek tokenizer 无中文字面 token，走 GPT-2 字节级 BPE：
汉字 UTF-8 的 3 个字节各自有 token，取三个向量均值作为该字的近似向量。

    python tools/gguf_embed.py --blob <gguf> --tokens <tokenizer.json> \
        --corpus ../write/格物录/正文 --out output/pretrain
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from gguf import GGUFReader, quants


def bytes_to_unicode() -> dict[int, str]:
    """GPT-2 的 byte↔unicode 映射。"""
    bs = list(range(33, 127)) + list(range(161, 173)) + list(range(174, 256))
    cs = bs[:]
    n = 0
    for b in range(256):
        if b not in bs:
            bs.append(b)
            cs.append(256 + n)
            n += 1
    return dict(zip(bs, (chr(c) for c in cs)))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--blob", required=True)
    parser.add_argument("--tokens", required=True)
    parser.add_argument("--corpus", default="../write/格物录/正文")
    parser.add_argument("--limit", type=int, default=5000)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    payload = json.loads(Path(args.tokens).expanduser().read_text("utf-8"))
    tokens = payload["tokenizer"]["tokens"]
    token_to_id = {token: index for index, token in enumerate(tokens)}
    reader = GGUFReader(str(Path(args.blob).expanduser()))
    tensor = next((t for t in reader.tensors if t.name == "token_embd.weight"), None)
    if tensor is None:
        raise SystemExit("GGUF 里没有 token_embd.weight")
    matrix = quants.dequantize(tensor.data, tensor.tensor_type)
    if matrix.shape[0] != len(tokens):
        matrix = matrix.T
    if matrix.shape[0] != len(tokens):
        raise SystemExit(f"embedding 行数 {matrix.shape[0]} != token 数 {len(tokens)}")

    mapping = bytes_to_unicode()
    literal = [token for token in tokens if len(token) == 1 and "\u4e00" <= token <= "\u9fff"]
    corpus = Path(args.corpus).expanduser()
    text = ""
    if corpus.is_dir():
        for path in corpus.rglob("*.md"):
            text += path.read_text("utf-8-sig", errors="ignore")
    elif corpus.is_file():
        text = corpus.read_text("utf-8-sig", errors="ignore")
    chars = sorted({c for c in text if "\u4e00" <= c <= "\u9fff"})[: args.limit]

    vectors = []
    char_to_row = {}
    for char in chars:
        ids = []
        if literal and char in token_to_id:
            ids = [token_to_id[char]]
        else:
            for byte in char.encode("utf-8"):
                token = mapping.get(byte)
                if token and token in token_to_id:
                    ids.append(token_to_id[token])
        if not ids:
            continue
        char_to_row[char] = len(vectors)
        vectors.append(np.asarray(matrix[ids], dtype=np.float32).mean(axis=0))
    vectors = np.asarray(vectors, dtype=np.float32)

    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "char-emb.npy", vectors)
    (out / "char2id.json").write_text(
        json.dumps(
            {"source": str(args.blob), "method": "literal" if literal else "byte-bpe-mean",
             "chars": char_to_row, "dim": int(vectors.shape[1])},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"chars {len(char_to_row)} · dim {vectors.shape[1]} · {out / 'char-emb.npy'}")
    for char in ("记", "录", "修", "仙", "否", "证"):
        if char in char_to_row:
            row = char_to_row[char]
            print(f"  {char}: row={row} norm={float(np.linalg.norm(vectors[row])):.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
