#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""同金标 / 同切分基准：linear / textcnn(random) / textcnn(pretrained) / peasy-ai MLP。

    python tools/benchmark_backends.py --data <dataset.jsonl> --pretrain output/pretrain

指标：5 折 CV 准确率 + 训练/推理耗时。别再凭手感说谁好。
"""
from __future__ import annotations

import argparse
import os
import json
import time
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

from paixu.textgen import linear, textcnn
from paixu.textgen.tokenizer import Tokenizer


def load_rows(path: Path):
    return [(json.loads(line)["text"], 0 if json.loads(line)["label"] == "human" else 1)
            for line in path.read_text("utf-8").splitlines() if line.strip()]


def pretrained_dict(directory: Path, dim: int = 16):
    emb = np.load(directory / "char-emb.npy")
    meta = json.loads((directory / "char2id.json").read_text("utf-8"))
    rnd = np.random.RandomState(7)
    projection = rnd.normal(0, 1, size=(emb.shape[1], dim))
    vectors = emb @ projection
    vectors = vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-6) * 0.3
    return {char: vectors[row].tolist() for char, row in meta["chars"].items()}


def folds(n: int, count: int):
    order = list(range(n))
    return [set(order[i::count]) for i in range(count)]


def bench(name, train_fn, predict_fn, rows, split):
    scores = []
    train_seconds = 0.0
    infer_seconds = 0.0
    for test in split:
        train = [rows[i] for i in range(len(rows)) if i not in test]
        held = [rows[i] for i in sorted(test)]
        started = time.perf_counter()
        model = train_fn([text for text, _ in train], [label for _, label in train])
        train_seconds += time.perf_counter() - started
        started = time.perf_counter()
        guesses = [predict_fn(model, text) for text, _ in held]
        infer_seconds += time.perf_counter() - started
        scores.append(sum(int(guess == label) for guess, (_, label) in zip(guesses, held)) / len(held))
    return {
        "backend": name,
        "cv": round(float(np.mean(scores)), 3),
        "train_s": round(train_seconds, 2),
        "infer_s": round(infer_seconds, 2),
        "infer_ms_per_text": round(infer_seconds / len(rows) * 1000, 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--pretrain", required=True)
    parser.add_argument("--tokenizer", default=os.environ.get("AI_DACAO_TOKENIZER") or None,
                        help="tokenizer JSON；不传则跳过 token 模式")
    args = parser.parse_args()

    rows = load_rows(Path(args.data).expanduser())
    split = folds(len(rows), 5)
    pretrained = pretrained_dict(Path(args.pretrain).expanduser())

    results = []
    results.append(bench(
        "linear(char 2-gram)",
        lambda texts, labels: linear.fit(texts, labels, epochs=40, seed=0),
        lambda model, text: linear.predict(model, text)[0],
        rows, split,
    ))
    results.append(bench(
        "textcnn(random)",
        lambda texts, labels: textcnn.fit(texts, labels, 2, epochs=8, seed=0),
        lambda model, text: textcnn.predict(model, text)[0],
        rows, split,
    ))
    results.append(bench(
        "textcnn(pretrained-init)",
        lambda texts, labels: textcnn.fit(texts, labels, 2, epochs=8, seed=0, pretrained=pretrained),
        lambda model, text: textcnn.predict(model, text)[0],
        rows, split,
    ))

    tokenizer = Tokenizer(args.tokenizer)
    results.append(bench(
        "textcnn(bpe-token)",
        lambda texts, labels: textcnn.fit(texts, labels, 2, epochs=8, seed=0, tokenizer=tokenizer),
        lambda model, text: textcnn.predict(model, text)[0],
        rows, split,
    ))

    try:
        from easy_ai.ai.neural import NeuralIntentClassifier
        intents = ["human", "machine"]
        def mlp_train(texts, labels):
            model = NeuralIntentClassifier(num_classes=2, intents=intents)
            model.train(texts, [intents[label] for label in labels], epochs=40, verbose=False)
            return model
        def mlp_predict(model, text):
            label, _confidence = model.classify(text)
            return intents.index(label)
        results.append(bench("peasy-ai/MLP", mlp_train, mlp_predict, rows, split))
    except Exception as exc:  # noqa: BLE001
        results.append({"backend": "peasy-ai/MLP", "error": str(exc)[:120]})

    print(f"samples {len(rows)} · same 5-fold split for all backends")
    for row in results:
        print(json.dumps(row, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
