#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 GGUF 导出的汉字向量训练自研小分类器，与 char n-gram 基线对比。

    python tools/pretrain_bench.py --data <dataset.jsonl> --pretrain output/pretrain

只做 mean-pool + logistic regression（numpy），看预训练向量是否真带来收益。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np


def load(path: Path):
    rows = []
    for line in path.read_text("utf-8").splitlines():
        if line.strip():
            item = json.loads(line)
            rows.append((item["text"], 0 if item["label"] == "human" else 1))
    return rows


def vectorize(texts, emb, char_to_row, dim):
    vectors = np.zeros((len(texts), dim), dtype=np.float32)
    for index, text in enumerate(texts):
        ids = [char_to_row[c] for c in text if c in char_to_row]
        if ids:
            vectors[index] = emb[ids].mean(axis=0)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.maximum(norms, 1e-6)


def fit_predict(x_train, y_train, x_test, epochs=200, lr=0.15):
    weights = np.zeros(x_train.shape[1], dtype=np.float32)
    bias = 0.0
    for _ in range(epochs):
        logits = x_train @ weights + bias
        probs = 1.0 / (1.0 + np.exp(-np.clip(logits, -30, 30)))
        errors = probs - y_train
        weights -= lr * (x_train.T @ errors) / len(y_train)
        bias -= lr * float(errors.mean())
    return (x_test @ weights + bias) >= 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--pretrain", required=True)
    parser.add_argument("--folds", type=int, default=5)
    args = parser.parse_args()

    rows = load(Path(args.data).expanduser())
    pretrained = Path(args.pretrain).expanduser()
    emb = np.load(pretrained / "char-emb.npy")
    meta = json.loads((pretrained / "char2id.json").read_text("utf-8"))
    char_to_row = meta["chars"]
    x = vectorize([text for text, _ in rows], emb, char_to_row, emb.shape[1])
    y = np.array([label for _, label in rows], dtype=np.float32)

    order = np.arange(len(rows))
    scores = []
    for fold in range(args.folds):
        test = set(order[fold :: args.folds].tolist())
        train = [index for index in order.tolist() if index not in test]
        guesses = fit_predict(x[train], y[train], x[list(test)])
        scores.append(float(np.mean(guesses == y[list(test)])))
    print(f"samples {len(rows)} · char-coverage "
          f"{np.mean([any(c in char_to_row for c in text) for text, _ in rows]):.3f}")
    print(f"GGUF-embedding 5-fold CV: {np.mean(scores):.3f} (folds {[round(s, 3) for s in scores]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
