#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 GGUF 的 BPE 分词 + token embedding 做自研小分类器实验。

    python tools/bpe_bench.py --blob <r1 gguf> --tokens <r1 tokenizer.json> \
        --data <dataset.jsonl>

对比：字符 byte-mean 0.715 / char n-gram linear 0.978。
"""
from __future__ import annotations

import argparse
import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from gguf import GGUFReader, quants



def bytes_to_unicode():
    bs = list(range(33, 127)) + list(range(161, 173)) + list(range(174, 256))
    cs = bs[:]
    n = 0
    for b in range(256):
        if b not in bs:
            bs.append(b); cs.append(256 + n); n += 1
    return dict(zip(bs, (chr(c) for c in cs)))


class BPE:
    def __init__(self, tokens, scores):
        self.vocab = {token: i for i, token in enumerate(tokens)}
        ranks = scores if scores and len(scores) == len(tokens) else list(range(len(tokens)))
        self.rank = {token: ranks[i] for i, token in enumerate(tokens)}
        self.b2u = bytes_to_unicode()

    @lru_cache(maxsize=20000)
    def encode_piece(self, piece: str):
        word = "".join(self.b2u[b] for b in piece.encode("utf-8")) + "</w>"
        parts = list(word)
        while len(parts) > 1:
            pairs = {(parts[i], parts[i + 1]) for i in range(len(parts) - 1)}
            best = min(pairs, key=lambda p: self.rank.get("".join(p), 1e9))
            if "".join(best) not in self.vocab:
                break
            merged, index = "".join(best), []
            cursor = 0
            while cursor < len(parts):
                if cursor < len(parts) - 1 and (parts[cursor], parts[cursor + 1]) == best:
                    index.append(merged); cursor += 2
                else:
                    index.append(parts[cursor]); cursor += 1
            parts = index
        return [self.vocab[p] for p in parts if p in self.vocab]

    def encode(self, text: str):
        ids = []
        # 中文按单字切件（GPT-2 的 \p{L} 正则在此用逐字代替，避免依赖 regex 包）
        for match in re.findall(r" ?[A-Za-z]+| ?\d+|[\u4e00-\u9fff]|[^\s]", text):
            ids.extend(self.encode_piece(match))
        return ids


def fit_predict(x_train, y_train, x_test, epochs=200, lr=0.15):
    weights = np.zeros(x_train.shape[1], dtype=np.float32)
    bias = 0.0
    for _ in range(epochs):
        logits = x_train @ weights + bias
        probs = 1 / (1 + np.exp(-np.clip(logits, -30, 30)))
        errors = probs - y_train
        weights -= lr * (x_train.T @ errors) / len(y_train)
        bias -= lr * float(errors.mean())
    return (x_test @ weights + bias) >= 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--blob", required=True)
    parser.add_argument("--tokens", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--folds", type=int, default=5)
    args = parser.parse_args()

    tokenizer = json.loads(Path(args.tokens).expanduser().read_text("utf-8"))["tokenizer"]
    bpe = BPE(tokenizer["tokens"], tokenizer["scores"])
    reader = GGUFReader(str(Path(args.blob).expanduser()))
    tensor = next(t for t in reader.tensors if t.name == "token_embd.weight")
    matrix = quants.dequantize(tensor.data, tensor.tensor_type)
    if matrix.shape[0] != len(tokenizer["tokens"]):
        matrix = matrix.T

    rows = [json.loads(line) for line in Path(args.data).expanduser().read_text("utf-8").splitlines() if line.strip()]
    vectors = []
    for row in rows:
        ids = bpe.encode(row["text"])[:128]
        vectors.append(matrix[ids].mean(axis=0) if ids else np.zeros(matrix.shape[1], dtype=np.float32))
    x = np.asarray(vectors, dtype=np.float32)
    x = x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-6)
    y = np.array([0 if row["label"] == "human" else 1 for row in rows], dtype=np.float32)
    order = list(range(len(rows)))
    scores = []
    for fold in range(args.folds):
        test = set(order[fold :: args.folds])
        train = [index for index in order if index not in test]
        guesses = fit_predict(x[train], y[train], x[list(test)])
        scores.append(float(np.mean(guesses == y[list(test)])))
    print(f"samples {len(rows)} · tokens/text ~{np.mean([len(bpe.encode(r['text'])) for r in rows]):.1f}")
    print(f"BPE-embedding 5-fold CV: {np.mean(scores):.3f} (folds {[round(s,3) for s in scores]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
