#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""风格指纹库：把「像谁写的」变成一组可比较的统计量。

计量文体学（stylometry）的做法是：不存原文，只存**分布**——
句长均值/中位/CV、短句与长句占比、标点密度、字种多样性、虚词频率、对话占比。
这些量能稳定区分作者，又不涉及具体表达，正好适合做「可复用的目标」。

为什么这对「去 AI 味」有用：AI 味的本质不是某个词，而是**分布的塌缩**——
句长均匀、标点单一、虚词比例稳定。给它一个具体的人写指纹当目标，
生成端就有了可优化的方向（而不是笼统的「自然一点」）。

版权边界（写在明处）：
- 指纹只存统计量，不存原文、不存句子；YAML 里没有任何可还原的文本。
- 名家语料请自行准备并确认版权（中国：作者去世满 50 年进入公有领域）；
  仓库不附带任何受版权保护的正文。
- 指纹是**相对参考**，不是「作者鉴定」；同一作者不同题材也会漂移。
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

from . import splitter

DEFAULT_DIR = Path("output/fingerprints")
FUNCTION_WORDS = ("的", "了", "是", "我", "他", "她", "不", "在", "有", "这", "那", "就", "都", "也")
BUCKETS = ((0, 24), (24, 32), (32, 40), (40, 52), (52, 72), (72, 10 ** 9))
DIALOGUE = re.compile(r"“[^”]*”|「[^」]*」")
# 距离权重：句长形态最重要，标点次之，词汇/虚词再次（虚词受题材影响大）
WEIGHTS = {
    "avg_chars": 2.0,
    "median_chars": 2.0,
    "cv_chars": 2.0,
    "short15_share": 1.5,
    "long35_share": 1.5,
    "comma_per_1000": 1.0,
    "period_per_1000": 1.0,
    "dash_per_1000": 1.0,
    "ellipsis_per_1000": 0.8,
    "question_per_1000": 0.8,
    "exclaim_per_1000": 0.8,
    "semicolon_per_1000": 0.6,
    "ttr": 1.0,
    "top_char_share": 0.8,
    "dialogue_share": 1.0,
    "func_per_1000": 0.5,
    "dash_share": 1.5,
}


def read_corpus(paths: Iterable[Path], *, max_chars: int = 300) -> List[str]:
    """读语料句子：按句末标点断，不过滤、不去重 —— 指纹要的是**真实分布**。

    seed 的收集器会去重并卡 6–40/120 字，那是给词库用的；拿它算指纹会把
    长句和重复句都切掉，分布就偏了。
    """
    sentences: List[str] = []
    for path in paths:
        path = Path(path).expanduser()
        files = sorted(path.rglob("*")) if path.is_dir() else [path]
        for file in files:
            if not file.is_file() or file.suffix.lower() not in {".txt", ".md", ".text"}:
                continue
            text = file.read_text("utf-8-sig", errors="ignore")
            for raw in splitter.split_sentences(text):
                sentence = raw.strip()
                if 2 <= len(sentence) <= max_chars:
                    sentences.append(sentence)
    if not sentences:
        raise ValueError(f"语料里没有可用句子: {[str(p) for p in paths]}")
    return sentences


def _percentile(sorted_values: Sequence[int], ratio: float) -> float:
    if not sorted_values:
        return 0.0
    position = (len(sorted_values) - 1) * ratio
    low, high = math.floor(position), math.ceil(position)
    if low == high:
        return float(sorted_values[low])
    return sorted_values[low] * (high - position) + sorted_values[high] * (position - low)


def measure(texts: Sequence[str]) -> Dict[str, float]:
    """一句话列表 → 一组分布统计量（全部按句/按字归一，便于跨语料比较）。"""
    sentences = [text.strip() for text in texts if text.strip()]
    if not sentences:
        raise ValueError("语料为空")
    lengths = sorted(len(sentence) for sentence in sentences)
    total_chars = sum(lengths) or 1
    mean = total_chars / len(lengths)
    variance = sum((length - mean) ** 2 for length in lengths) / len(lengths)
    joined = "".join(sentences)
    char_counts: Dict[str, int] = {}
    for char in joined:
        char_counts[char] = char_counts.get(char, 0) + 1
    distinct = len(char_counts)
    dialogue_chars = sum(len(match.group(0)) for match in DIALOGUE.finditer(joined))
    histogram = [0] * len(BUCKETS)
    for length in lengths:
        for position, (low, high) in enumerate(BUCKETS):
            if low <= length < high:
                histogram[position] += 1
                break
    total_sentences = len(lengths)
    func_hits = sum(joined.count(word) for word in FUNCTION_WORDS)
    return {
        "sentences": len(sentences),
        "chars": total_chars,
        "avg_chars": round(mean, 2),
        "median_chars": round(_percentile(lengths, 0.5), 2),
        "p10_chars": round(_percentile(lengths, 0.10), 2),
        "p90_chars": round(_percentile(lengths, 0.90), 2),
        "cv_chars": round((variance ** 0.5) / mean, 3) if mean else 0.0,
        "short15_share": round(sum(1 for length in lengths if length <= 15) / len(lengths), 3),
        "long35_share": round(sum(1 for length in lengths if length > 35) / len(lengths), 3),
        "comma_per_1000": round(joined.count("，") / total_chars * 1000, 2),
        "period_per_1000": round(joined.count("。") / total_chars * 1000, 2),
        "dash_per_1000": round(joined.count("——") / total_chars * 1000, 2),
        "ellipsis_per_1000": round(joined.count("……") / total_chars * 1000, 2),
        "question_per_1000": round(joined.count("？") / total_chars * 1000, 2),
        "exclaim_per_1000": round(joined.count("！") / total_chars * 1000, 2),
        "semicolon_per_1000": round(joined.count("；") / total_chars * 1000, 2),
        "ttr": round(distinct / total_chars, 3),
        "top_char_share": round(max(char_counts.values()) / total_chars, 3),
        "dialogue_share": round(dialogue_chars / total_chars, 3),
        "func_per_1000": round(func_hits / total_chars * 1000, 2),
        "dash_share": round(sum(1 for sentence in sentences if "——" in sentence) / total_sentences, 3),
        "length_hist": [round(count / total_sentences, 3) for count in histogram],
    }


def build(paths: Iterable[Path], *, name: str, fingerprint_id: str | None = None) -> Dict[str, Any]:
    texts = read_corpus(paths)
    features = measure(texts)
    return {
        "id": fingerprint_id or name,
        "name": name,
        "source": " / ".join(str(Path(path)) for path in paths),
        "note": "仅统计量，不含原文；语料版权由使用者确认",
        "features": features,
        "constraints": to_constraints(features),
        "banned": [],
    }


def to_constraints(features: Dict[str, float]) -> Dict[str, Dict[str, float]]:
    """把指纹翻成 `--style-check` 能吃的约束（带宽 = 目标 ± 容差）。"""
    avg = features.get("avg_chars", 0.0)
    short = features.get("short15_share", 0.0)
    long_share = features.get("long35_share", 0.0)
    cv = features.get("cv_chars", 0.0)
    if not avg:
        return {}
    constraints: Dict[str, Dict[str, float]] = {
        "avg_chars": {"min": round(avg * 0.85, 1), "max": round(avg * 1.15, 1)},
        "short_share_15": {"threshold": 15, "min": round(max(0.0, short - 0.05), 3)},
        "cv": {"min": round(max(0.0, cv - 0.10), 2), "max": round(cv + 0.10, 2)},
    }
    if long_share > 0:
        constraints["long_share_35"] = {"threshold": 35, "max": round(min(1.0, long_share + 0.05), 3)}
    return constraints


def save(fingerprint: Dict[str, Any], directory: Path = DEFAULT_DIR) -> Path:
    import yaml

    directory = Path(directory).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{fingerprint['id']}.yaml"
    path.write_text(yaml.safe_dump(fingerprint, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


def load(path_or_id: Path | str, directory: Path = DEFAULT_DIR) -> Dict[str, Any]:
    import yaml

    path = Path(path_or_id).expanduser()
    if not path.is_file():
        path = Path(directory).expanduser() / f"{path_or_id}.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"找不到指纹: {path_or_id}（找过 {path}）")
    return yaml.safe_load(path.read_text("utf-8"))


def list_fingerprints(directory: Path = DEFAULT_DIR) -> List[Dict[str, Any]]:
    import yaml

    directory = Path(directory).expanduser()
    if not directory.is_dir():
        return []
    items = []
    for path in sorted(directory.glob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text("utf-8")) or {}
        except yaml.YAMLError:
            continue
        items.append({"id": data.get("id", path.stem), "name": data.get("name", ""), "path": str(path)})
    return items


def distance(a: Dict[str, float], b: Dict[str, float]) -> Tuple[float, List[Tuple[str, float, float, float]]]:
    """加权相对距离（0 = 同分布）；返回 (总分, 偏差最大的前 5 项)。"""
    total = weight_sum = 0.0
    deviations: List[Tuple[str, float, float, float]] = []
    for name, weight in WEIGHTS.items():
        if name not in a or name not in b:
            continue
        base = abs(b[name]) or 1e-6
        relative = min(1.0, abs(a[name] - b[name]) / base)
        total += relative * weight
        weight_sum += weight
        deviations.append((name, a[name], b[name], relative))
    if "length_hist" in a and "length_hist" in b:
        spread = sum(abs(x - y) for x, y in zip(a["length_hist"], b["length_hist"])) / 2
        total += spread * 2.0
        weight_sum += 2.0
        deviations.append(("length_hist", 0.0, 0.0, spread))
    score = total / weight_sum if weight_sum else 0.0
    deviations.sort(key=lambda row: row[3], reverse=True)
    return round(score, 3), [row for row in deviations if row[3] > 0.01][:5]
