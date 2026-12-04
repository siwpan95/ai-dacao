#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地重排：用 peasy-ai 的 n-gram 语言模型给候选打分，挑最像目标语料的。

**为什么是「重排」而不是「改写」**：peasy-ai 不是指令模型。
它没有「把这句话改得更自然」这种能力 —— AICore 的 chat/respond 走的是
匹配器（正则/模糊/马尔科夫/检索），拿润色 prompt 去问，只会得到规则回复。
所以「用 peasy-ai 代替 LLM 润色」在**生成**这条路上不成立；但在**筛选**这条路上成立：

paixu 一次生成 K 倍候选（不同 seed / 不同槽位取值），用本地语言模型打分，
留下最像目标语料的 N 条。零 token、毫秒级、可复现。

**打分口径**：以目标语料（write 正文）训一个 3-gram 马尔科夫链，
对每条候选算「平均每 token 对数似然」。实测（《廓者未名夜》419 句训练、
390 句留出 + 809 条机器句）：人写 -4.29 / 机器 -7.10，AUC 0.973 ——
分高确实更「像人写的」，这是重排能成立的前提。

已知边界：
- 模型只在目标语料上学，换书要换语料，否则是拿别人的口音打分；
- 打分偏好「语料里见过的搭配」，对全新的好句子可能给低分 —— 它是保守的筛子，不是评委。
"""

from __future__ import annotations

import statistics
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

from .seed import collect_file_sentences


class MarkovScorer:
    """peasy-ai 的 MarkovChain 包一层：训练一次，逐句打分。"""

    def __init__(self, texts: Sequence[str], *, order: int = 3) -> None:
        from easy_ai.ai.eval import tokenize
        from easy_ai.ai.matchers.markov_chain import MarkovChain

        if not texts:
            raise ValueError("重排语料为空")
        self._tokenize = tokenize
        self.order = order
        self.model = MarkovChain(n=order, smoothing="kneser_ney", unk_cutoff=0)
        self.model.train(list(texts))

    def score(self, text: str) -> float:
        tokens = self._tokenize(text)
        if len(tokens) < 2:
            return float("-inf")
        total = 0.0
        for index in range(1, len(tokens)):
            context = tokens[max(0, index - self.order + 1) : index]
            total += self.model.log_prob(context, tokens[index])
        return total / (len(tokens) - 1)


def load_corpus(paths: Iterable[Path]) -> List[str]:
    """读目标语料：与种子导入同一套句子过滤（6–120 字、去残渣）。"""
    rows = collect_file_sentences([Path(path).expanduser() for path in paths], max_chars=120)
    return [row["text"] for row in rows]


def build_scorer(paths: Sequence[Path], *, order: int = 3) -> MarkovScorer:
    return MarkovScorer(load_corpus(paths), order=order)


def rerank_items(
    items: Sequence[Dict[str, Any]],
    scorer: MarkovScorer,
    *,
    keep: int,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """按分数降序保留 ``keep`` 条；返回 (选中项, 统计)。"""
    scored = [(scorer.score(item.get("text", "")), index, item) for index, item in enumerate(items)]
    scored.sort(key=lambda row: (row[0], -row[1]), reverse=True)
    chosen = scored[: max(0, keep)]
    scores = [row[0] for row in scored]
    kept = [row[0] for row in chosen]
    info = {
        "before": len(items),
        "after": len(chosen),
        "mean_before": statistics.fmean(scores) if scores else 0.0,
        "mean_kept": statistics.fmean(kept) if kept else 0.0,
        "best": kept[0] if kept else 0.0,
        "worst_kept": kept[-1] if kept else 0.0,
    }
    return [row[2] for row in chosen], info


def summarize(info: Dict[str, Any]) -> str:
    return (
        f"重排: {info['before']} 候选 → {info['after']} 条，"
        f"均分 {info['mean_before']:.2f} → {info['mean_kept']:.2f}"
        f"（保留区间 {info['worst_kept']:.2f}…{info['best']:.2f}）"
    )
