#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对比集自检：不依赖 numpy 的线性基线，回答「模板指纹有多好认」。

为什么要在 paixu 里自带一个评估器，而不是每次都去 peasy-ai 跑 MLP：

1. **回归要能随手跑**：改一条模板、补几个词，跑一下就知道「AI 味」有没有降；
   要是每次都得装 numpy/torch、切仓库，没人会跑。
2. **指标要稳定**：字符 2-gram 词表 + 逻辑回归，纯标准库，种子固定后结果逐位可复现；
   词表由训练集排序生成，不用会加盐的 ``hash()``。
3. **诊断要能看**：除了准确率，还把权重最极端的 2-gram 打出来 ——
   「它到底靠什么认出机器」比一个 0.98 有用得多。

**为什么用分组交叉验证而不是单一 dev 切分**：对比集只有十几个模板组，
切一次的话「哪条模板落在 dev」会决定准确率 —— 实测同一批内容换条模板就从 91% 跳到 100%。
按组做 5 折、取平均，方差才小到能当回归指标；每折的分数也一并打出来，别藏。

口径提醒：这是**线性基线**，数字会比 MLP/TextCNN 低几个点；
它衡量的是「字符分布差异有多明显」，不是「文案好不好」。
"""

from __future__ import annotations

import json
import math
import random
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

LENGTH_BUCKETS = ((0, 24), (24, 32), (32, 40), (40, 52), (52, 72), (72, 10 ** 6))


@dataclass
class Model:
    vocab: List[str]
    weights: List[float]
    bias: float = 0.0
    index: Dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.index:
            self.index = {gram: position for position, gram in enumerate(self.vocab)}


def gram_counts(text: str) -> Counter:
    counter: Counter = Counter()
    for position in range(max(0, len(text) - 1)):
        gram = text[position : position + 2]
        if gram.strip():
            counter[gram] += 1
    return counter


def build_vocab(texts: Sequence[str]) -> List[str]:
    """训练集里出现过的 2-gram，排序后做词表 —— 顺序稳定，索引可复现。"""
    seen = set()
    for text in texts:
        seen.update(gram_counts(text))
    return sorted(seen)


def vectorize(text: str, index: Dict[str, int]) -> Dict[int, float]:
    """2-gram 词频 → L2 归一化；未登录词直接丢弃。"""
    counts: Dict[int, float] = {}
    for gram, count in gram_counts(text).items():
        position = index.get(gram)
        if position is not None:
            counts[position] = counts.get(position, 0.0) + float(count)
    norm = math.sqrt(sum(value * value for value in counts.values())) or 1.0
    return {key: value / norm for key, value in counts.items()}


def _sigmoid(value: float) -> float:
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-value))
    exponent = math.exp(value)
    return exponent / (1.0 + exponent)


def train(
    samples: Sequence[Tuple[str, int]],
    *,
    epochs: int = 30,
    lr: float = 0.5,
    seed: int = 0,
) -> Model:
    """逻辑回归（SGD）。``label``：1 = machine，0 = human。"""
    texts = [text for text, _label in samples]
    model = Model(vocab=build_vocab(texts), weights=[])
    model.weights = [0.0] * len(model.vocab)
    rows = [(vectorize(text, model.index), label) for text, label in samples]
    rnd = random.Random(seed)
    for _ in range(max(1, epochs)):
        rnd.shuffle(rows)
        for features, label in rows:
            score = model.bias + sum(model.weights[key] * value for key, value in features.items())
            error = _sigmoid(score) - label
            for key, value in features.items():
                model.weights[key] -= lr * error * value
            model.bias -= lr * error
    return model


def predict(model: Model, text: str) -> Tuple[int, float]:
    features = vectorize(text, model.index)
    score = model.bias + sum(model.weights[key] * value for key, value in features.items())
    probability = _sigmoid(score)
    return (1 if probability >= 0.5 else 0), probability


def load_records(directory: Path) -> List[Dict[str, Any]]:
    """读 ``dataset.jsonl``：要有 ``text`` / ``label``，最好有 ``group``（分组切分用）。"""
    directory = Path(directory).expanduser()
    path = directory / "dataset.jsonl"
    if not path.is_file():
        raise FileNotFoundError(f"{directory} 里没有 dataset.jsonl（先用 --export-dataset 导出）")
    records: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            text = row.get("text") or ""
            label = row.get("label")
            if not text or label is None:
                continue
            records.append(
                {"text": text, "label": str(label), "group": str(row.get("group") or row.get("id") or text)}
            )
    if not records:
        raise ValueError(f"{directory}/dataset.jsonl 没有可用样本")
    return records


def group_folds(records: Sequence[Dict[str, Any]], *, folds: int, seed: int = 0) -> List[List[int]]:
    """按 ``group`` 分折：同一组只进一折，两类在每个折里都有。

    组按大小降序、轮流塞进当前最空的一折 —— 大文件不会把某一折撑爆。
    """
    folds = max(2, min(folds, len({row["group"] for row in records})))
    rnd = random.Random(seed)
    assignment: Dict[int, int] = {}
    for label in sorted({row["label"] for row in records}):
        groups: Dict[str, List[int]] = {}
        for index, row in enumerate(records):
            if row["label"] == label:
                groups.setdefault(row["group"], []).append(index)
        keys = sorted(groups)
        rnd.shuffle(keys)
        keys.sort(key=lambda key: -len(groups[key]))
        loads = [0] * folds
        for key in keys:
            target = min(range(folds), key=lambda position: (loads[position], position))
            for index in groups[key]:
                assignment[index] = target
            loads[target] += len(groups[key])
    return [[index for index, fold in assignment.items() if fold == target] for target in range(folds)]


def _bucket(text: str) -> int:
    for position, (low, high) in enumerate(LENGTH_BUCKETS):
        if low <= len(text) < high:
            return position
    return len(LENGTH_BUCKETS) - 1


def _explain(model: Model, *, positive: bool, top: int = 6) -> List[str]:
    """权重最极端的 2-gram —— 人话版「它在看什么」。"""
    ranked = sorted(range(len(model.vocab)), key=lambda key: model.weights[key], reverse=positive)
    return [model.vocab[key] for key in ranked[:top] if abs(model.weights[key]) > 1e-6]


def evaluate(
    directory: Path,
    *,
    epochs: int = 30,
    lr: float = 0.5,
    seed: int = 0,
    folds: int = 5,
) -> Dict[str, Any]:
    records = load_records(directory)
    classes = sorted({row["label"] for row in records})
    if len(classes) != 2:
        raise ValueError(f"对比集自检只支持二分类，当前有 {len(classes)} 类：{'、'.join(classes)}")
    machine_label = "machine" if "machine" in classes else classes[1]
    samples = [(row["text"], 1 if row["label"] == machine_label else 0) for row in records]
    fold_indices = group_folds(records, folds=folds, seed=seed)

    correct = total = 0
    per_fold: List[Dict[str, Any]] = []
    by_length_counts: Dict[int, List[int]] = {}
    confusion = {"human_as_human": 0, "human_as_machine": 0, "machine_as_human": 0, "machine_as_machine": 0}
    for number, test_indices in enumerate(fold_indices, start=1):
        if not test_indices or len(test_indices) == len(records):
            continue
        train_indices = [index for index in range(len(records)) if index not in set(test_indices)]
        model = train(
            [samples[index] for index in train_indices], epochs=epochs, lr=lr, seed=seed + number
        )
        fold_correct = 0
        for index in test_indices:
            text, label = samples[index]
            guess, _probability = predict(model, text)
            fold_correct += int(guess == label)
            correct += int(guess == label)
            total += 1
            bucket = _bucket(text)
            counts = by_length_counts.setdefault(bucket, [0, 0])
            counts[0] += int(guess == label)
            counts[1] += 1
            key = ("machine_as_" if label == 1 else "human_as_") + ("machine" if guess == 1 else "human")
            confusion[key] += 1
        per_fold.append(
            {"fold": number, "n": len(test_indices), "accuracy": round(fold_correct / len(test_indices), 3)}
        )
    if not total:
        raise ValueError("没有可评估的折（样本或分组太少）")

    # 解释用的模型：全量训练一次，只为看权重，不参与评分
    full = train(samples, epochs=epochs, lr=lr, seed=seed)
    by_length = [
        {
            "range": f"{LENGTH_BUCKETS[bucket][0]}–"
            f"{LENGTH_BUCKETS[bucket][1] if LENGTH_BUCKETS[bucket][1] < 10 ** 6 else '∞'}",
            "n": counts[1],
            "accuracy": round(counts[0] / counts[1], 3),
        }
        for bucket, counts in sorted(by_length_counts.items())
    ]
    positives = sum(1 for _text, label in samples if label == 1)
    majority = max(positives, len(samples) - positives) / len(samples)
    return {
        "directory": str(Path(directory)),
        "classes": classes,
        "count": len(records),
        "groups": len({row["group"] for row in records}),
        "folds": len(per_fold),
        "per_fold": per_fold,
        "accuracy": round(correct / total, 3),
        "majority": round(majority, 3),
        "by_length": by_length,
        "confusion": confusion,
        "top_machine": _explain(full, positive=True),
        "top_human": _explain(full, positive=False),
    }


def summarize(report: Dict[str, Any]) -> List[str]:
    lines = [
        f"对比集自检: {report['directory']}（{report['count']} 条 / {report['groups']} 组）",
        f"  {report['folds']} 折分组交叉验证准确率 {report['accuracy']:.3f}（多数类 {report['majority']:.3f}）",
    ]
    if report["per_fold"]:
        lines.append(
            "  每折: " + " / ".join(f"#{item['fold']} {item['accuracy']:.0%}({item['n']})" for item in report["per_fold"])
        )
    parts = [f"{item['range']}: {item['accuracy']:.0%}({item['n']})" for item in report["by_length"]]
    if parts:
        lines.append("  长度分层: " + " / ".join(parts))
    lines.append(
        "  混淆: 人→人 {human_as_human} / 人→机 {human_as_machine} / 机→人 {machine_as_human} / 机→机 {machine_as_machine}".format(
            **report["confusion"]
        )
    )
    if report["top_machine"]:
        lines.append("  最像机器: " + "、".join(report["top_machine"]))
    if report["top_human"]:
        lines.append("  最像人: " + "、".join(report["top_human"]))
    lines.append("  读法: 分组交叉验证的均值；看趋势，不看绝对值")
    return lines
