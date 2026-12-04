#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练 / 推理 / 主动挑选：把 write→paixu→peasy-ai→write 接成可转的环。

这条环缺的从来不是「更多内容」，是**工具链的三段接缝**：

1. **训练**：数据集（`--export-dataset` 产物）→ 模型 + 模型卡；
2. **推理**：模型 → 任意文本的标签与置信度；
3. **主动挑选**：把「模型最不确定」的样本挑出来，交给 write 的人审
   —— 这是环闭合的那一步：模型决定「该看哪一条」，人只回答「好/坏」。

为什么用主动学习而不是全量标注：不确定性抽样（margin / least-confidence）
在文本分类上是几十年验证过的省标注手段（Lewis & Gale 1994 起）；
更重要的是它**让模型自己说出薄弱边界**，人不用从头读一遍。

**边界**：这是二分类/多分类的**判别器**，不是生成器。
它的价值是筛选、排序、发现边界样本；改写仍然要靠人或 LLM。
模型卡里记数据目录与指标 —— 换数据重训后指标下降，就是数据漂移的信号。
"""

from __future__ import annotations

import contextlib
import io
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from . import linear, textcnn


def _load_splits(dataset_dir: Path) -> Tuple[Dict[str, List[Tuple[str, int]]], List[str]]:
    """读 ``class.txt`` + 三个 tsv —— 训练要的是划分好的 train/dev，不是全部样本。"""
    directory = Path(dataset_dir).expanduser()
    class_path = directory / "class.txt"
    if not class_path.is_file():
        raise FileNotFoundError(f"{directory} 里没有 class.txt（用 --export-dataset 的 tsv 格式导出）")
    classes = [line.strip() for line in class_path.read_text("utf-8").splitlines() if line.strip()]
    splits: Dict[str, List[Tuple[str, int]]] = {}
    for name in ("train", "dev", "test"):
        rows: List[Tuple[str, int]] = []
        path = directory / f"{name}.txt"
        if path.is_file():
            for line in path.read_text("utf-8").splitlines():
                if not line.strip():
                    continue
                text, _, label = line.rpartition("	")
                if text and label.strip().isdigit():
                    rows.append((text, int(label)))
        splits[name] = rows
    return splits, classes


def _load_classifier(model_path: Path):
    from easy_ai.ai.neural import NeuralIntentClassifier

    path = Path(model_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"模型不存在: {path}")
    # intents 先占位，load() 会用文件里的 intents 覆盖
    classifier = NeuralIntentClassifier(num_classes=2, intents=["a", "b"])
    with contextlib.redirect_stdout(io.StringIO()):  # peasy-ai 会 print 加载日志
        classifier.load(str(path))
    return classifier


def _classification_metrics(
    pairs: Sequence[Tuple[str, str]], classes: Sequence[str]
) -> Dict[str, Any]:
    """分类报告：逐类 P/R/F1 + 支持数 + 混淆矩阵 + macro F1。"""
    confusion: Dict[str, Dict[str, int]] = {
        gold: {pred: 0 for pred in classes} for gold in classes
    }
    for gold, pred in pairs:
        if gold in confusion and pred in confusion[gold]:
            confusion[gold][pred] += 1
    per_class: Dict[str, Dict[str, float]] = {}
    correct = 0
    for label in classes:
        tp = confusion[label][label]
        support = sum(confusion[label].values())
        false_positive = sum(confusion[other][label] for other in classes if other != label)
        false_negative = support - tp
        precision = tp / (tp + false_positive) if (tp + false_positive) else 0.0
        recall = tp / support if support else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        per_class[label] = {
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(f1, 3),
            "support": support,
        }
        correct += tp
    total = len(pairs)
    macro = sum(item["f1"] for item in per_class.values()) / len(classes) if classes else 0.0
    return {
        "accuracy": round(correct / total, 3) if total else None,
        "macro_f1": round(macro, 3),
        "per_class": per_class,
        "confusion": confusion,
        "evaluated": total,
    }


def _cv_metrics(dataset_dir: Path, classes: Sequence[str], *, epochs: int, seed: int) -> Any:
    """分组交叉验证（有 dataset.jsonl 才算）：单次 dev 切分在十几个模板组上方差太大。"""
    from .eval import group_folds, load_records
    from easy_ai.ai.neural import NeuralIntentClassifier

    try:
        records = load_records(dataset_dir)
    except (OSError, ValueError):
        return None
    if len(records) < 20:
        return None
    folds = group_folds(records, folds=5, seed=seed)
    pairs: List[Tuple[str, str]] = []
    for number, test_indices in enumerate(folds, start=1):
        if not test_indices:
            continue
        test_set = set(test_indices)
        train_rows = [record for index, record in enumerate(records) if index not in test_set]
        test_rows = [records[index] for index in test_indices]
        classifier = NeuralIntentClassifier(num_classes=len(classes), intents=list(classes))
        with contextlib.redirect_stdout(io.StringIO()):
            classifier.train(
                [row["text"] for row in train_rows],
                [row["label"] for row in train_rows],
                epochs=epochs,
                verbose=False,
            )
        for row in test_rows:
            guess, _confidence = classifier.classify(row["text"])
            pairs.append((row["label"], guess))
    return _classification_metrics(pairs, classes) if pairs else None


def _data_fingerprint(dataset_dir: Path) -> str:
    """数据集指纹：文件字节的 sha1 前 12 位，换数据就能看出来。"""
    import hashlib

    path = Path(dataset_dir) / "dataset.jsonl"
    if not path.is_file():
        return ""
    return "ds-" + hashlib.sha1(path.read_bytes()).hexdigest()[:12]


def _promote(model_path: Path, card: Dict[str, Any]) -> Dict[str, Any]:
    """晋级闸门：CV 不升就不覆盖 latest；人只按「晋级/回滚」。"""
    import shutil

    directory = Path(model_path).parent
    latest = directory / "latest.json"
    latest_card = directory / "latest-card.json"
    previous = None
    if latest_card.is_file():
        try:
            previous = json.loads(latest_card.read_text("utf-8")).get("cv_accuracy")
        except json.JSONDecodeError:
            previous = None
    new_cv = card.get("cv_accuracy")
    promoted = previous is None or (new_cv is not None and new_cv >= previous)
    card["promotion"] = {"promoted": promoted, "previous_cv": previous, "latest": str(latest)}
    if promoted:
        for source, target in (
            (Path(model_path), latest),
            (Path(str(model_path).replace(".json", "_weights.json")), directory / "latest_weights.json"),
        ):
            if source.is_file():
                shutil.copyfile(source, target)
        latest_card.write_text(json.dumps(card, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return card["promotion"]


def _cv_metrics_linear(
    dataset_dir: Path, classes: Sequence[str], *, epochs: int, seed: int
) -> Any:
    from . import linear, textcnn
    from .eval import group_folds, load_records

    try:
        records = load_records(dataset_dir)
    except (OSError, ValueError):
        return None
    if len(records) < 20:
        return None
    index = {label: position for position, label in enumerate(classes)}
    folds = group_folds(records, folds=5, seed=seed)
    pairs: List[Tuple[str, str]] = []
    for number, test_indices in enumerate(folds, start=1):
        if not test_indices:
            continue
        test_set = set(test_indices)
        train_rows = [record for index_, record in enumerate(records) if index_ not in test_set]
        model = linear.fit(
            [row["text"] for row in train_rows],
            [index[row["label"]] for row in train_rows],
            epochs=epochs,
            seed=seed + number,
        )
        for row in [records[index_] for index_ in test_indices]:
            guess, _probability = linear.predict(model, row["text"])
            pairs.append((row["label"], classes[guess]))
    return _classification_metrics(pairs, classes) if pairs else None


def train_linear_model(
    dataset_dir: Path,
    model_path: Path,
    *,
    epochs: int = 40,
    seed: int = 0,
    promote: bool = False,
) -> Dict[str, Any]:
    """零依赖后端：字符 2-gram + 逻辑回归，模型卡与 MLP 同一套。"""
    from . import linear, textcnn

    splits, classes = _load_splits(Path(dataset_dir).expanduser())
    if len(classes) != 2:
        raise ValueError(f"linear 后端只支持二分类，当前 {len(classes)} 类")
    train_rows = splits["train"]
    dev_rows = splits["dev"] or splits["test"]
    if not train_rows:
        raise ValueError("训练集为空")
    index = {label: position for position, label in enumerate(classes)}
    model = linear.fit(
        [text for text, _label in train_rows],
        [label for _text, label in train_rows],
        epochs=epochs,
        seed=seed,
    )
    correct = 0
    for text, label in dev_rows:
        guess, _probability = linear.predict(model, text)
        correct += int(guess == label)
    cv_metrics = _cv_metrics_linear(Path(dataset_dir).expanduser(), classes, epochs=epochs, seed=seed)
    counts = [sum(1 for _text, label in dev_rows if label == value) for value in range(len(classes))]
    majority = max(counts) / len(dev_rows) if dev_rows else 0.0
    model_path = Path(model_path).expanduser()
    linear.save(model, model_path, classes)
    card = {
        "schema_version": 1,
        "backend": "paixu/linear",
        "labels": classes,
        "train": len(train_rows),
        "dev": len(dev_rows),
        "dev_accuracy": round(correct / len(dev_rows), 3) if dev_rows else None,
        "cv_accuracy": cv_metrics.get("accuracy") if cv_metrics else None,
        "cv_macro_f1": cv_metrics.get("macro_f1") if cv_metrics else None,
        "per_class": cv_metrics.get("per_class") if cv_metrics else None,
        "confusion": cv_metrics.get("confusion") if cv_metrics else None,
        "data_fingerprint": _data_fingerprint(Path(dataset_dir).expanduser()),
        "majority": round(majority, 3) if dev_rows else None,
        "epochs": epochs,
        "seed": seed,
        "dataset": str(Path(dataset_dir).expanduser()),
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": str(model_path),
    }
    if promote:
        _promote(model_path, card)
    (model_path.parent / f"{model_path.stem}-card.json").write_text(
        json.dumps(card, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return card


def _cv_metrics_textcnn(
    dataset_dir: Path, classes: Sequence[str], *, epochs: int, seed: int
) -> Any:
    from .eval import group_folds, load_records

    try:
        records = load_records(dataset_dir)
    except (OSError, ValueError):
        return None
    if len(records) < 20:
        return None
    index = {label: position for position, label in enumerate(classes)}
    folds = group_folds(records, folds=5, seed=seed)
    pairs: List[Tuple[str, str]] = []
    for number, test_indices in enumerate(folds, start=1):
        if not test_indices:
            continue
        test_set = set(test_indices)
        train_rows = [record for index_, record in enumerate(records) if index_ not in test_set]
        model = textcnn.fit(
            [row["text"] for row in train_rows],
            [index[row["label"]] for row in train_rows],
            len(classes),
            epochs=epochs,
            seed=seed + number,
        )
        for row in [records[index_] for index_ in test_indices]:
            guess, _probability = textcnn.predict(model, row["text"])
            pairs.append((row["label"], classes[guess]))
    return _classification_metrics(pairs, classes) if pairs else None


def train_textcnn_model(
    dataset_dir: Path,
    model_path: Path,
    *,
    epochs: int = 12,
    seed: int = 0,
    promote: bool = False,
) -> Dict[str, Any]:
    """TextCNN 后端：字符 embedding + 多尺度卷积 + max-pool。"""
    splits, classes = _load_splits(Path(dataset_dir).expanduser())
    train_rows = splits["train"]
    dev_rows = splits["dev"] or splits["test"]
    if len(classes) < 2:
        raise ValueError(f"训练需要至少 2 个类，当前 {len(classes)} 个")
    if not train_rows:
        raise ValueError("训练集为空")
    index = {label: position for position, label in enumerate(classes)}
    model = textcnn.fit(
        [text for text, _label in train_rows],
        [label for _text, label in train_rows],
        len(classes),
        epochs=epochs,
        seed=seed,
    )
    correct = 0
    for text, label in dev_rows:
        guess, _probability = textcnn.predict(model, text)
        correct += int(guess == label)
    cv_metrics = _cv_metrics_textcnn(Path(dataset_dir).expanduser(), classes, epochs=epochs, seed=seed)
    counts = [sum(1 for _text, label in dev_rows if label == value) for value in range(len(classes))]
    majority = max(counts) / len(dev_rows) if dev_rows else 0.0
    model_path = Path(model_path).expanduser()
    model["labels"] = classes
    textcnn.save(model, model_path)
    card = {
        "schema_version": 1,
        "backend": "paixu/textcnn",
        "labels": classes,
        "train": len(train_rows),
        "dev": len(dev_rows),
        "dev_accuracy": round(correct / len(dev_rows), 3) if dev_rows else None,
        "cv_accuracy": cv_metrics.get("accuracy") if cv_metrics else None,
        "cv_macro_f1": cv_metrics.get("macro_f1") if cv_metrics else None,
        "per_class": cv_metrics.get("per_class") if cv_metrics else None,
        "confusion": cv_metrics.get("confusion") if cv_metrics else None,
        "data_fingerprint": _data_fingerprint(Path(dataset_dir).expanduser()),
        "majority": round(majority, 3) if dev_rows else None,
        "epochs": epochs,
        "seed": seed,
        "dataset": str(Path(dataset_dir).expanduser()),
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": str(model_path),
    }
    if promote:
        _promote(model_path, card)
    (model_path.parent / f"{model_path.stem}-card.json").write_text(
        json.dumps(card, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return card


def _load_any(model_path: Path) -> Tuple[str, Any]:
    """先看 JSON 的 backend 字段：linear 不需要 easy_ai/numpy。"""
    path = Path(model_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"模型不存在: {path}")
    try:
        data = json.loads(path.read_text("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        data = {}
    if data.get("backend") == "paixu/linear":
        return "linear", data
    if data.get("backend") == "paixu/textcnn":
        return "textcnn", data
    return "mlp", _load_classifier(path)


def train_model(
    dataset_dir: Path,
    model_path: Path,
    *,
    epochs: int = 60,
    seed: int = 0,
    promote: bool = False,
) -> Dict[str, Any]:
    """在导出的数据集上训练判别器，存模型 + 模型卡。"""
    from easy_ai.ai.neural import NeuralIntentClassifier, check_numpy

    if not check_numpy():
        raise RuntimeError("peasy-ai 的 MLP 需要 numpy：pip install numpy")
    splits, classes = _load_splits(Path(dataset_dir).expanduser())
    train_rows = splits["train"]
    dev_rows = splits["dev"] or splits["test"]
    if len(classes) < 2:
        raise ValueError(f"训练需要至少 2 个类，当前 {len(classes)} 个：{'、'.join(classes)}")
    if not train_rows:
        raise ValueError("训练集为空")
    classifier = NeuralIntentClassifier(num_classes=len(classes), intents=classes)
    with contextlib.redirect_stdout(io.StringIO()):  # 训练/保存的 print 不混进结果
        classifier.train(
            [text for text, _label in train_rows],
            [classes[label] for _text, label in train_rows],
            epochs=epochs,
            verbose=False,
        )
    if not classifier.is_trained:
        raise RuntimeError("训练未生效（peasy-ai 报告未训练）——通常是缺 numpy")
    correct = 0
    for text, label in dev_rows:
        guess, _confidence = classifier.classify(text)
        correct += int(guess == classes[label])
    cv_metrics = _cv_metrics(Path(dataset_dir).expanduser(), classes, epochs=epochs, seed=seed)
    cv_accuracy = cv_metrics.get("accuracy") if cv_metrics else None
    majority = 0.0
    if dev_rows:
        counts = [sum(1 for _text, label in dev_rows if label == value) for value in range(len(classes))]
        majority = max(counts) / len(dev_rows)
    model_path = Path(model_path).expanduser()
    model_path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.redirect_stdout(io.StringIO()):
        classifier.save(str(model_path))
    card = {
        "schema_version": 1,
        "backend": "peasy-ai/NeuralIntentClassifier",
        "labels": classes,
        "train": len(train_rows),
        "dev": len(dev_rows),
        "dev_accuracy": round(correct / len(dev_rows), 3) if dev_rows else None,
        "cv_accuracy": cv_accuracy,
        "cv_macro_f1": cv_metrics.get("macro_f1") if cv_metrics else None,
        "per_class": cv_metrics.get("per_class") if cv_metrics else None,
        "confusion": cv_metrics.get("confusion") if cv_metrics else None,
        "data_fingerprint": _data_fingerprint(Path(dataset_dir).expanduser()),
        "majority": round(majority, 3) if dev_rows else None,
        "epochs": epochs,
        "seed": seed,
        "dataset": str(Path(dataset_dir).expanduser()),
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": str(model_path),
    }
    if promote:
        _promote(model_path, card)
    (model_path.parent / f"{model_path.stem}-card.json").write_text(
        json.dumps(card, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return card


def read_texts(path: Path) -> List[str]:
    """读待推理文本：目录读 dataset.jsonl；.jsonl 读 text 字段；.txt 一行一条。"""
    path = Path(path).expanduser()
    if path.is_dir():
        path = path / "dataset.jsonl"
        if not path.is_file():
            raise FileNotFoundError(f"{path.parent} 里没有 dataset.jsonl")
    texts: List[str] = []
    if path.suffix.lower() == ".jsonl":
        for line in path.read_text("utf-8-sig").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            text = row.get("text")
            if text:
                texts.append(str(text))
    elif path.suffix.lower() in {".txt", ".md", ".text"}:
        texts = [line.strip() for line in path.read_text("utf-8-sig").splitlines() if line.strip()]
    else:
        raise ValueError(f"不认识的输入类型: {path}（要目录 / .jsonl / .txt）")
    if not texts:
        raise ValueError(f"{path} 里没有可推理的文本")
    return texts


def predict_texts(model_path: Path, texts: Sequence[str]) -> List[Dict[str, Any]]:
    kind, model = _load_any(model_path)
    rows: List[Dict[str, Any]] = []
    for text in texts:
        if kind == "linear":
            guess, probability = linear.predict(model, text)
            label = model["labels"][guess]
            confidence = max(probability, 1 - probability)
        elif kind == "textcnn":
            guess, confidence = textcnn.predict(model, text)
            label = model["labels"][guess]
        else:
            label, confidence = model.classify(text)
        rows.append({"text": text, "label": label, "confidence": round(float(confidence), 4)})
    return rows


def uncertainty_rows(model_path: Path, texts: Sequence[str]) -> List[Dict[str, Any]]:
    """边际抽样：top1 − top2 越小越不确定（二分类比 least-confidence 更贴边界）。"""
    kind, model = _load_any(model_path)
    rows: List[Dict[str, Any]] = []
    for text in texts:
        if kind == "linear":
            guess, probability = linear.predict(model, text)
            labels = model["labels"]
            top = [(labels[guess], max(probability, 1 - probability)), (labels[1 - guess], min(probability, 1 - probability))]
            top.sort(key=lambda item: item[1], reverse=True)
        elif kind == "textcnn":
            probabilities = textcnn.predict_proba(model, text)
            order = probabilities.argsort()[::-1][:2]
            top = [(model["labels"][int(position)], float(probabilities[int(position)])) for position in order]
        else:
            top = model.classify_top_k(text, k=2)
        if not top:
            continue
        best_label, best_prob = top[0]
        margin = best_prob - (top[1][1] if len(top) > 1 else 0.0)
        rows.append(
            {
                "text": text,
                "label": best_label,
                "confidence": round(float(best_prob), 4),
                "margin": round(float(margin), 4),
                "uncertainty": round(1.0 - float(margin), 4),
            }
        )
    rows.sort(key=lambda row: row["uncertainty"], reverse=True)
    return rows


def absorb_labels(dataset_dir: Path, labels_path: Path) -> Dict[str, Any]:
    """把人工审过的标签并回数据集（环闭合的那一步）。

    只追加到 **train** 与 ``dataset.jsonl``，不动 dev/test ——
    人审样本是训练信号，不是评估集；混进去会让下一轮指标虚高。
    """
    directory = Path(dataset_dir).expanduser()
    class_path = directory / "class.txt"
    if not class_path.is_file():
        raise FileNotFoundError(f"{directory} 里没有 class.txt")
    classes = [line.strip() for line in class_path.read_text("utf-8").splitlines() if line.strip()]
    rows: List[Tuple[str, str]] = []
    for line in Path(labels_path).expanduser().read_text("utf-8-sig").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        text, label = str(row.get("text") or "").strip(), str(row.get("label") or "").strip()
        if text and label:
            rows.append((text, label))
    if not rows:
        raise ValueError(f"{labels_path} 里没有可吸收的 text/label")
    # 去重：同一句已经吸收过就别再追加，否则重训时权重会被同一条样本重复拉偏
    existing = set()
    dataset_path = directory / "dataset.jsonl"
    if dataset_path.is_file():
        for line in dataset_path.read_text("utf-8-sig").splitlines():
            try:
                existing.add(str(json.loads(line).get("text") or ""))
            except json.JSONDecodeError:
                continue
    unique_rows = [(text, label) for text, label in rows if text not in existing]
    skipped = len(rows) - len(unique_rows)
    if not unique_rows:
        return {"rows": 0, "skipped": skipped, "new_labels": [], "classes": classes, "dataset": str(directory)}
    rows = unique_rows
    added_labels = sorted({label for _text, label in rows if label not in classes})
    classes.extend(added_labels)
    class_path.write_text("\n".join(classes) + "\n", encoding="utf-8")
    index = {label: position for position, label in enumerate(classes)}
    train_path = directory / "train.txt"
    with train_path.open("a", encoding="utf-8") as handle:
        for text, label in rows:
            handle.write(f"{text}\t{index[label]}\n")
    with (directory / "dataset.jsonl").open("a", encoding="utf-8") as handle:
        for text, label in rows:
            handle.write(
                json.dumps({"text": text, "label": label, "group": "review"}, ensure_ascii=False) + "\n"
            )
    return {
        "rows": len(rows),
        "skipped": skipped,
        "new_labels": added_labels,
        "classes": classes,
        "dataset": str(directory),
    }


def summarize_absorb(info: Dict[str, Any]) -> List[str]:
    lines = [f"吸收完成: {info['rows']} 条并入 train（dataset.jsonl 同步追加）"]
    if info.get("skipped"):
        lines.append(f"  跳过 {info['skipped']} 条重复正文（已在数据集中）")
    if info["new_labels"]:
        lines.append(f"  新增类别: {'、'.join(info['new_labels'])}（class.txt 已更新）")
    lines.append(f"  下一步: 重新 --train 同一目录，模型卡里的 CV 就是新一轮的读数")
    return lines


def summarize_card(card: Dict[str, Any]) -> List[str]:
    lines = [
        f"训练完成: {card['train']} 条训练 / {card['dev']} 条验证，类 {len(card['labels'])} 个",
        f"  验证准确率 {card['dev_accuracy']}（多数类 {card['majority']}）"
        if card["dev_accuracy"] is not None
        else "  验证集为空，未评估",
        f"  模型: {card['model']}（模型卡: {Path(card['model']).stem}-card.json）",
    ]
    if card.get("cv_accuracy") is not None:
        lines.append(
            f"  5 折分组 CV 准确率 {card['cv_accuracy']} / macro F1 {card['cv_macro_f1']}"
            f"（单次 dev {card['dev_accuracy']}，方差大，以 CV 为准）"
        )
    per_class = card.get("per_class") or {}
    if per_class:
        parts = [
            f"{label} P{value['precision']:.2f} R{value['recall']:.2f} F1{value['f1']:.2f} (n={value['support']})"
            for label, value in per_class.items()
        ]
        lines.append("  逐类: " + " / ".join(parts))
        worst = min(per_class.items(), key=lambda item: item[1]["f1"])
        if worst[1]["f1"] < 0.8:
            lines.append(f"  最弱类: {worst[0]}（F1 {worst[1]['f1']:.2f}）—— 先看混淆矩阵，别只看总分")
    promotion = card.get("promotion")
    if promotion:
        if promotion["promoted"]:
            lines.append(f"  晋级: latest.json（上一版 CV {promotion['previous_cv']} → 本版 {card['cv_accuracy']}）")
        else:
            lines.append(
                f"  未晋级: CV {card['cv_accuracy']} < 上一版 {promotion['previous_cv']}，候选保留在 {card['model']}"
            )
    if card["dev_accuracy"] is not None and card["majority"] is not None:
        lift = card["dev_accuracy"] - card["majority"]
        lines.append(f"  相对多数类提升 {lift:+.3f} —— 提升接近 0 就是没学到东西，别急着上线")
    return lines
