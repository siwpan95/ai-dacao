#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""纯标准库的线性分类器：给训练闭环一个「零依赖后端」。

为什么要有它：peasy-ai 的 MLP 需要 numpy；而这条链的很多环节（CI、别人的机器、
临时验证）不该被一个 20MB 的依赖卡住。字符 2-gram + 逻辑回归是最小可用基线：
- 训练：SGD，1300 条约 1 秒；
- 预测：O(非零特征)，毫秒级；
- 可复现：词表排序生成，种子固定后逐位一致。

它也是「后端抽象」的试金石：如果 `--train-backend linear` 能与 MLP 共用
数据、模型卡、predict/select/absorb，那么接 TextCNN 时只需要再实现 fit/predict。
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple


def grams(text: str) -> List[str]:
    return [text[i : i + 2] for i in range(max(0, len(text) - 1)) if text[i : i + 2].strip()]


def build_vocab(texts: Sequence[str]) -> List[str]:
    seen = set()
    for text in texts:
        seen.update(grams(text))
    return sorted(seen)


def vectorize(text: str, index: Dict[str, int]) -> Dict[int, float]:
    counts: Dict[int, float] = {}
    for gram in grams(text):
        position = index.get(gram)
        if position is not None:
            counts[position] = counts.get(position, 0.0) + 1.0
    norm = math.sqrt(sum(value * value for value in counts.values())) or 1.0
    return {key: value / norm for key, value in counts.items()}


def _sigmoid(value: float) -> float:
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-value))
    exponent = math.exp(value)
    return exponent / (1.0 + exponent)


def fit(
    texts: Sequence[str],
    labels: Sequence[int],
    *,
    epochs: int = 40,
    lr: float = 0.5,
    seed: int = 0,
) -> Dict[str, Any]:
    """二分类逻辑回归（SGD）。``labels`` 必须是 0/1。"""
    if len(set(labels)) != 2:
        raise ValueError("linear 后端只支持二分类（需要两个类）")
    vocab = build_vocab(texts)
    index = {gram: position for position, gram in enumerate(vocab)}
    weights = [0.0] * len(vocab)
    bias = 0.0
    rows = [(vectorize(text, index), label) for text, label in zip(texts, labels)]
    rnd = random.Random(seed)
    for _ in range(max(1, epochs)):
        rnd.shuffle(rows)
        for features, label in rows:
            score = bias + sum(weights[key] * value for key, value in features.items())
            error = _sigmoid(score) - label
            for key, value in features.items():
                weights[key] -= lr * error * value
            bias -= lr * error
    return {"vocab": vocab, "weights": weights, "bias": bias}


def predict(model: Dict[str, Any], text: str) -> Tuple[int, float]:
    index = {gram: position for position, gram in enumerate(model["vocab"])}
    features = vectorize(text, index)
    score = model["bias"] + sum(model["weights"][key] * value for key, value in features.items())
    probability = _sigmoid(score)
    return (1 if probability >= 0.5 else 0), probability


def save(model: Dict[str, Any], path: Path, labels: Sequence[str]) -> Path:
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"backend": "paixu/linear", "labels": list(labels), **model}
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def load(path: Path) -> Dict[str, Any]:
    path = Path(path).expanduser()
    data = json.loads(path.read_text("utf-8"))
    if data.get("backend") != "paixu/linear":
        raise ValueError(f"{path} 不是 linear 模型")
    return data



def fit_multiclass(
    texts: Sequence[str],
    labels: Sequence[int],
    num_classes: int,
    *,
    epochs: int = 40,
    seed: int = 0,
) -> Dict[str, Any]:
    """一对其余（OvR）：每个类训一个二分类器，取概率最大者。"""
    models = []
    for klass in range(num_classes):
        binary = [1 if label == klass else 0 for label in labels]
        if len(set(binary)) < 2:
            models.append(None)
            continue
        models.append(fit(texts, binary, epochs=epochs, seed=seed + klass))
    return {"models": models, "num_classes": num_classes}


def predict_multiclass(model: Dict[str, Any], text: str) -> Tuple[int, float]:
    best, best_score = 0, -1.0
    for index, item in enumerate(model["models"]):
        if item is None:
            continue
        _guess, probability = predict(item, text)
        if probability > best_score:
            best, best_score = index, probability
    return best, best_score if best_score >= 0 else 0.0
