#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TextCNN（Kim 2014）字符级分类器，纯 numpy 实现。

为什么自己写而不引 torch：这条链的纪律是「脚本第一、依赖越少越好」。
torch 一个轮子 ~2GB，只为一个 3 万参数的小模型不值；numpy 已是可选依赖，
用它把前向/反传写清楚（约 200 行），换来的是可审计、可复现、装得上的基线。

结构：
    字符 embedding(16) → 多尺度 Conv1D(h∈{2,3}) 各 16 个 filter
    → ReLU → max-over-time pooling → concat(32) → Dense → softmax

与 linear 后端的关系：linear 是「词袋」，看不到字序；TextCNN 的卷积窗口
恰好是 n-gram 的连续片段，能区分「结果甲方」和「甲方结果」。两者共用
同一套训练数据、模型卡与 predict/select 接口。
"""

from __future__ import annotations

import json
import math
import random
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

try:
    import numpy as np
except ImportError:  # pragma: no cover - 可选依赖
    np = None

PAD, UNK = 0, 1
DEFAULTS = {
    "embedding": 16,
    "filters": 16,
    "windows": (2, 3),
    "max_len": 48,
    "max_vocab": 4000,
    "batch": 32,
    "epochs": 12,
    "lr": 0.002,
}


def _need_numpy() -> None:
    if np is None:
        raise RuntimeError("TextCNN 需要 numpy：pip install numpy")


def build_vocab(texts: Sequence[str], max_vocab: int = 4000) -> List[str]:
    counts: Dict[str, int] = {}
    for text in texts:
        for char in text:
            counts[char] = counts.get(char, 0) + 1
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return ["<pad>", "<unk>"] + [char for char, _count in ordered[: max(1, max_vocab - 2)]]


def encode(text: str, index: Dict[str, int], max_len: int) -> List[int]:
    ids = [index.get(char, UNK) for char in text][:max_len]
    min_len = 3  # 至少覆盖最大卷积窗口
    if len(ids) < min_len:
        ids += [UNK] * (min_len - len(ids))
    return ids


def _pad(batch: Sequence[Sequence[int]]) -> Tuple[Any, Any]:
    length = max(len(row) for row in batch)
    ids = np.zeros((len(batch), length), dtype=np.int64)
    lengths = np.zeros(len(batch), dtype=np.int64)
    for position, row in enumerate(batch):
        ids[position, : len(row)] = row
        lengths[position] = len(row)
    return ids, lengths


class _Adam:
    def __init__(self, shape, lr: float) -> None:
        self.m = np.zeros(shape)
        self.v = np.zeros(shape)
        self.lr = lr
        self.t = 0

    def step(self, param, grad):
        self.t += 1
        self.m = 0.9 * self.m + 0.1 * grad
        self.v = 0.999 * self.v + 0.001 * (grad * grad)
        m_hat = self.m / (1 - 0.9 ** self.t)
        v_hat = self.v / (1 - 0.999 ** self.t)
        param -= self.lr * m_hat / (np.sqrt(v_hat) + 1e-8)
        return param


def fit(
    texts: Sequence[str],
    labels: Sequence[int],
    num_classes: int,
    *,
    epochs: int = DEFAULTS["epochs"],
    seed: int = 0,
    embedding: int = DEFAULTS["embedding"],
    filters: int = DEFAULTS["filters"],
    windows: Sequence[int] = DEFAULTS["windows"],
    max_len: int = DEFAULTS["max_len"],
    max_vocab: int = DEFAULTS["max_vocab"],
    batch: int = DEFAULTS["batch"],
    lr: float = DEFAULTS["lr"],
    pretrained: Dict[str, Sequence[float]] | None = None,
    tokenizer: Any | None = None,
) -> Dict[str, Any]:
    """训练并返回可序列化模型（JSON 可存）。"""
    _need_numpy()
    rnd = np.random.RandomState(seed)
    if tokenizer is not None:
        counts: Dict[str, int] = {}
        for text in texts:
            for token_id in tokenizer.encode(text)[:max_len]:
                token = tokenizer.tokens[token_id]
                counts[token] = counts.get(token, 0) + 1
        kept = [token for token, _count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[: max(1, max_vocab - 2)]]
        vocab = ["<pad>", "<unk>"] + kept
        index = {token: position + 2 for position, token in enumerate(kept)}
        encoded = []
        for text in texts:
            ids = [index.get(tokenizer.tokens[token_id], UNK)
                   for token_id in tokenizer.encode(text)[:max_len]]
            if len(ids) < 3:
                ids += [UNK] * (3 - len(ids))
            encoded.append(ids)
    else:
        vocab = build_vocab(texts, max_vocab)
        index = {char: position for position, char in enumerate(vocab)}
        encoded = [encode(text, index, max_len) for text in texts]
    labels_arr = np.asarray(labels, dtype=np.int64)

    if pretrained:
        first = next(iter(pretrained.values()))
        embedding = len(first)

    E = rnd.normal(0, 0.1, size=(len(vocab), embedding))
    E[PAD] = 0.0
    if pretrained:
        for char, vector in pretrained.items():
            position = index.get(char)
            if position is not None and len(vector) == embedding:
                E[position] = np.asarray(vector, dtype=float)
    convs = []
    for window in windows:
        scale = math.sqrt(2.0 / (window * embedding))
        convs.append(
            {
                "window": int(window),
                "W": rnd.normal(0, scale, size=(window * embedding, filters)),
                "b": np.zeros(filters),
            }
        )
    total_features = filters * len(windows)
    dense_W = rnd.normal(0, math.sqrt(2.0 / total_features), size=(total_features, num_classes))
    dense_b = np.zeros(num_classes)

    optimizers = {
        "E": _Adam(E.shape, lr),
        "dense_W": _Adam(dense_W.shape, lr),
        "dense_b": _Adam(dense_b.shape, lr),
    }
    for position, conv in enumerate(convs):
        optimizers[f"W{position}"] = _Adam(conv["W"].shape, lr)
        optimizers[f"b{position}"] = _Adam(conv["b"].shape, lr)

    order = np.arange(len(encoded))
    for _epoch in range(max(1, epochs)):
        rnd.shuffle(order)
        for start in range(0, len(order), batch):
            chunk = order[start : start + batch]
            ids, lengths = _pad([encoded[i] for i in chunk])
            target = labels_arr[chunk]
            size = len(chunk)

            X = E[ids]  # (B,L,d)
            pooled_parts = []
            cache = []
            for conv in convs:
                window = conv["window"]
                positions = ids.shape[1] - window + 1
                if positions <= 0:
                    windows_view = np.zeros((size, 1, window, embedding))
                else:
                    windows_view = np.lib.stride_tricks.sliding_window_view(X, window, axis=1)
                flat = windows_view.reshape(size, windows_view.shape[1], window * embedding)
                conv_out = flat @ conv["W"] + conv["b"]  # (B,P,K)
                act = np.maximum(conv_out, 0.0)
                valid = np.clip(lengths - window + 1, 1, None)
                mask = np.arange(act.shape[1])[None, :] < valid[:, None]
                masked = np.where(mask[:, :, None], act, -1e9)
                pooled = masked.max(axis=1)
                argmax = masked.argmax(axis=1)
                pooled_parts.append(pooled)
                cache.append((flat, conv_out, mask, poolidx := argmax))
            pooled = np.concatenate(pooled_parts, axis=1)
            logits = pooled @ dense_W + dense_b
            logits = logits - logits.max(axis=1, keepdims=True)
            probabilities = np.exp(logits)
            probabilities /= probabilities.sum(axis=1, keepdims=True)
            onehot = np.zeros_like(probabilities)
            onehot[np.arange(size), target] = 1.0

            d_logits = (probabilities - onehot) / size
            d_dense_W = pooled.T @ d_logits
            d_dense_b = d_logits.sum(axis=0)
            d_pooled = d_logits @ dense_W.T

            dX = np.zeros_like(X)
            offset = 0
            for position, conv in enumerate(convs):
                window = conv["window"]
                flat, conv_out, mask, argmax = cache[position]
                d_pool = d_pooled[:, offset : offset + filters]
                offset += filters
                d_act = np.zeros_like(conv_out)
                np.put_along_axis(d_act, argmax[:, None, :], d_pool[:, None, :], axis=1)
                d_conv = d_act * (conv_out > 0)
                positions = flat.shape[1]
                dW = flat.reshape(-1, window * embedding).T @ d_conv.reshape(-1, filters)
                db = d_conv.sum(axis=(0, 1))
                d_windows = (d_conv @ conv["W"].T).reshape(size, positions, window, embedding)
                for shift in range(window):
                    dX[:, shift : shift + positions, :] += d_windows[:, :, shift, :]
                conv["W"] = optimizers[f"W{position}"].step(conv["W"], dW)
                conv["b"] = optimizers[f"b{position}"].step(conv["b"], db)
            dE = np.zeros_like(E)
            np.add.at(dE, ids, dX)
            E = optimizers["E"].step(E, dE)
            E[PAD] = 0.0
            dense_W = optimizers["dense_W"].step(dense_W, d_dense_W)
            dense_b = optimizers["dense_b"].step(dense_b, d_dense_b)

    return {
        "backend": "paixu/textcnn",
        "config": {
            "embedding": embedding,
            "filters": filters,
            "windows": list(windows),
            "max_len": max_len,
            "max_vocab": max_vocab,
            "init": "pretrained" if pretrained else "random",
            "tokenized": tokenizer is not None,
            "tokenizer_path": getattr(tokenizer, "path", None),
        },
        "vocab": vocab,
        "E": E.tolist(),
        "convs": [{"window": c["window"], "W": c["W"].tolist(), "b": c["b"].tolist()} for c in convs],
        "dense": {"W": dense_W.tolist(), "b": dense_b.tolist()},
    }


@lru_cache(maxsize=8)
def get_tokenizer(path: str):
    from .tokenizer import Tokenizer

    return Tokenizer(path)


def _forward(model: Dict[str, Any], text: str) -> Any:
    _need_numpy()
    config = model["config"]
    index = {char: position for position, char in enumerate(model["vocab"])}
    if config.get("tokenized"):
        tokenizer = get_tokenizer(config["tokenizer_path"])
        ids = [index.get(tokenizer.tokens[token_id], UNK)
               for token_id in tokenizer.encode(text)[: config["max_len"]]]
        if len(ids) < 3:
            ids += [UNK] * (3 - len(ids))
    else:
        ids = encode(text, index, config["max_len"])
    E = np.asarray(model["E"])
    X = E[np.asarray(ids)][None, :, :]
    parts = []
    for conv in model["convs"]:
        window = conv["window"]
        W = np.asarray(conv["W"])
        b = np.asarray(conv["b"])
        if X.shape[1] < window:
            parts.append(np.zeros((1, W.shape[1])))
            continue
        windows_view = np.lib.stride_tricks.sliding_window_view(X, window, axis=1)
        flat = windows_view.reshape(1, windows_view.shape[1], window * E.shape[1])
        act = np.maximum(flat @ W + b, 0.0)
        parts.append(act.max(axis=1))
    pooled = np.concatenate(parts, axis=1)
    logits = pooled @ np.asarray(model["dense"]["W"]) + np.asarray(model["dense"]["b"])
    logits = logits - logits.max(axis=1, keepdims=True)
    probabilities = np.exp(logits)
    probabilities /= probabilities.sum(axis=1, keepdims=True)
    return probabilities[0]


def predict_proba(model: Dict[str, Any], text: str) -> Any:
    return _forward(model, text)


def predict(model: Dict[str, Any], text: str) -> Tuple[int, float]:
    probabilities = _forward(model, text)
    best = int(probabilities.argmax())
    return best, float(probabilities[best])


def save(model: Dict[str, Any], path: Path) -> Path:
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(model, ensure_ascii=False), encoding="utf-8")
    return path


def load(path: Path) -> Dict[str, Any]:
    path = Path(path).expanduser()
    data = json.loads(path.read_text("utf-8"))
    if data.get("backend") != "paixu/textcnn":
        raise ValueError(f"{path} 不是 textcnn 模型")
    return data
