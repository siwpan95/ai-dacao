#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""骨架生成：句形从语料统计，槽位从**同一段落**取，再用 n-gram 重排。

与模板生成的区别：模板是人写的 33 个骨架 + 手写词库（所以只能写一个域）；
这里是纯统计 —— 换一本书，骨架分布与分句池自动变成那本书的。

    python tools/skeleton_gen.py -n 10 --corpus "packages/write/蜀山之撼天凡蚁登天路漫漫"
    python tools/skeleton_gen.py -n 5 --corpus <dir> --json

三条设计约束（都来自实测）：
1. **行级过滤**：`---# 第 25 章` 这类行不进语料（`textfilters.is_narrative_line`）；
2. **同段取样**：同一句的分句取自**同一段落**，而不是全库随机 —— 全库随机会让
   分句主题不连（原型 4 例里有 1 例因此语义勉强）；
3. **重排**：每条位子生成 k 倍候选，用 3-gram 对数似然挑最像该书的。

第四条约束（W8 加）：**选骨架要读产出率**。此前只按语料频次抽骨架，等于只会模仿，
不知道自己写得怎么样。现在把「频次」与「被采纳的比例」乘起来 —— 频次保证像这本书，
产出率让写得好的骨架多出现。少样本用贝叶斯平滑拉回先验，避免一轮噪声改掉分布。
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import pathlib
import random
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

from paixu.textpipe import build_document  # noqa: E402
from textfilters import acceptable, is_narrative_line, is_narrative_name  # noqa: E402

SPLIT = re.compile(r"[，。！？；：]")


SENTENCE_END = "。！？…"
CLOSERS = "」』”）"


def join_clauses(pieces: list[str]) -> str:
    """把子句拼成一句。

    **不能简单用「，」连接**：新的 L1 切分会把句号留在子句末尾
    （`他推开门。`），直接 `"，".join` 会拼出 `。，` 这种双标点。
    规则：前一片以句末标点或收尾引号结尾就不再插入逗号，末尾也不重复加句号。
    """
    out = ""
    for piece in pieces:
        text = piece.strip()
        if not text:
            continue
        if out and out[-1] not in SENTENCE_END + CLOSERS:
            out += "，"
        out += text
    if out and out[-1] not in SENTENCE_END + CLOSERS:
        out += "。"
    return out


def bucket(n: int) -> str:
    return "1-5" if n <= 5 else "6-10" if n <= 10 else "11-15" if n <= 15 else "16+"


def load_paragraphs(corpus, textpipe=None) -> list[list[str]]:
    """按段落返回分句列表；段落是「语义近似单位」，同段取样靠它。

    接受 str 或 Path：CLI 传 str、库调用传 Path，此前只有后者能跑
    （实测 load_paragraphs("packages/...") 直接 AttributeError）。

    `textpipe`：传一个 `Textpipe` 实例就先做 L0 规范化（默认不传 = 不做，
    与旧行为完全一致）。切分仍走本函数的既有逻辑 —— 换成 Document 会改变
    子句粒度（行级 vs 块级），那属于单独一批，要重新校准阈值。
    """
    corpus = pathlib.Path(corpus)
    paragraphs: list[list[str]] = []
    for path in sorted(corpus.rglob("*.md")):
        if "正文" not in path.parts or not is_narrative_name(path):
            continue
        text = path.read_text("utf-8-sig", errors="ignore")
        if textpipe is not None:
            text = textpipe.normalize(text).text
        # 切分改走 textpipe 的 L1（块 → 句 → 子句）。与旧实现在同款过滤下
        # 长度分布总变差 0.017（`tools/f2b_compare.py` 实测），所以替换是安全的；
        # 差异主要在「引号内的句号不再断句」——旧实现会把 `他说。` 并进前一句。
        document = build_document(
            text, path=str(path), line_filter=is_narrative_line,
            clause_filter=lambda piece: len(piece) >= 4 and acceptable(piece + "。"))
        for block in document.blocks:
            clauses = [clause.text.strip() for sentence in block.sentences
                       for clause in (sentence.clauses or []) if clause.text.strip()]
            if len(clauses) >= 2:
                paragraphs.append(clauses)
    return paragraphs


class NgramScorer:
    """3-gram 平均对数似然：分高 = 更像该语料。用于在一批候选里挑最顺的。"""

    def __init__(self, sentences: list[str], order: int = 3) -> None:
        self.order = order
        self.chain: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        for sentence in sentences:
            padded = "^" * (order - 1) + sentence + "$"
            for i in range(len(padded) - order + 1):
                self.chain[padded[i:i + order - 1]][padded[i + order - 1]] += 1

    def score(self, text: str) -> float:
        if not text:
            return -99.0
        padded = "^" * (self.order - 1) + text + "$"
        total, hits = 0.0, 0
        for i in range(len(padded) - self.order + 1):
            nxt = self.chain.get(padded[i:i + self.order - 1])
            if nxt:
                count = sum(nxt.values())
                total += math.log(max(nxt.get(padded[i + self.order - 1], 0), 1e-6) / count)
                hits += 1
        return total / max(hits, 1)


# role → 收益分。top/audit 记 0.5 而不是 0：它们是「还没定」，不是「坏」。
ROLE_REWARD = {"accept": 1.0, "top": 0.5, "audit": 0.5, "negative": 0.0}


def shape_id(shape) -> str:
    """骨架的稳定 id，必须与 archive 里 template 字段的后半段一致。"""
    n_clause, buckets = shape
    return f"{n_clause}分句/" + "+".join(buckets)


def load_feedback(path) -> dict[str, dict]:
    """统计每个骨架的产出结果。path 可以是单个文件，也可以是目录。

    传目录时扫 `selected*.jsonl`：template 与 skeleton 各自写一份
    （`selected.jsonl` / `selected-skeleton.jsonl`），只读其中一份会漏掉
    另一个模式的证据 —— 实测默认指向 `selected.jsonl` 时，骨架证据攒到
    43 条、`adjusted_shapes` 仍然是 0。

    用 selected 而不是 evolution.json：后者是每轮快照，跨轮累加会重复计数；
    selected 是当前集合去重后的结果，role 是人工改档后的最终结论。
    """
    path = pathlib.Path(path)
    if path.is_dir():
        files = sorted(path.glob("selected*.jsonl"))
    elif path.is_file():
        files = [path]
    else:
        return {}

    stats: dict[str, dict] = {}
    for source in files:
        for line in source.read_text("utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            template = str(row.get("template") or "")
            if not template.startswith("skeleton:"):
                continue
            role = row.get("role")
            if role not in ROLE_REWARD:
                continue
            slot = stats.setdefault(template.split(":", 1)[1],
                                    {"reward": 0.0, "total": 0, "accept": 0, "negative": 0})
            slot["reward"] += ROLE_REWARD[role]
            slot["total"] += 1
            slot["accept"] += 1 if role == "accept" else 0
            slot["negative"] += 1 if role == "negative" else 0
    return stats


def shape_weights(shapes, feedback: dict, alpha: float = 5.0, gain: float = 1.5,
                  min_samples: int = 5) -> tuple[dict, dict]:
    """把语料频次与产出率合成「抽哪个骨架」的权重。

    两条极端都要避免：
    - 只用频次：只会模仿语料，写得差的骨架照样高频出现（W7 的状态）；
    - 只用产出率：5 条样本里 1 条 negative 就把某个骨架判死，是拿噪声改分布。

    所以乘起来，并做贝叶斯平滑：样本越少，平滑后的产出率越贴近全局先验；
    低于 min_samples 的骨架直接不调（保留频次），让证据先攒够。
    """
    total_reward = sum(s["reward"] for s in feedback.values())
    total_n = sum(s["total"] for s in feedback.values())
    prior = (total_reward / total_n) if total_n else 0.5

    weights: dict = {}
    adjusted = 0
    ratios: list[float] = []
    for shape, freq in shapes.items():
        key = shape_id(shape)
        slot = feedback.get(key)
        if not slot or slot["total"] < min_samples:
            weights[shape] = float(freq)
            continue
        shrunk = (slot["reward"] + alpha * prior) / (slot["total"] + alpha)
        factor = math.exp(gain * (shrunk - prior))
        weights[shape] = freq * factor
        ratios.append(factor)
        adjusted += 1

    # 信号质量：权重是否真的在区分好坏。
    # 实测教训：证据攒到 93 种骨架、adjusted=14，但 prior 0.928、p 全落在
    # 71%~100%，权重只变化 x0.93~x1.08 —— 机制通了，信号没有区分度。
    # 根因是判官过于宽松（对语法通顺但语义空转的文本给高分），不在权重公式。
    # 所以这里把「信号弱」显式报出来，而不是静默做一次看不出效果的调整。
    spread = (max(ratios) - min(ratios)) if ratios else 0.0
    if adjusted == 0:
        signal = "insufficient"      # 证据不足，未做调整
    elif spread < 0.20:
        signal = "weak"              # 有证据但区分度低，权重几乎不改变产出
    else:
        signal = "ok"

    info = {"prior": round(prior, 3), "evidence_shapes": len(feedback),
            "adjusted_shapes": adjusted, "alpha": alpha, "gain": gain,
            "min_samples": min_samples, "signal": signal,
            "factor_range": [round(min(ratios), 3), round(max(ratios), 3)] if ratios else []}
    if signal == "weak":
        info["advice"] = ("判官产出率过于集中（先验 %.2f），权重变化不足以改变产出分布；"
                          "要提升的是判官区分度，不是加大 gain" % prior)
    return weights, info


def build(paragraphs: list[list[str]], rng: random.Random, max_clauses: int = 6):
    """统计骨架频次，并按长度桶建全库池（段落内找不到时兜底）。

    第三个返回值是「骨架 → 段落下标」的倒排：没有它，compose 只能随机挑段落
    再检查桶是否齐全，实测失败率 30.8%，且随分句数上升（2 分句 16%、8 分句 71%）
    —— 等于系统性丢掉长句骨架，产出比语料更偏短句。
    """
    shapes: collections.Counter = collections.Counter()
    global_pool: dict[str, list[str]] = collections.defaultdict(list)
    by_shape: dict[tuple, list[int]] = collections.defaultdict(list)
    for index, clauses in enumerate(paragraphs):
        for clause in clauses:
            global_pool[bucket(len(clause))].append(clause)
        # 超过 max_clauses 的块不建骨架：实测语料最大「段落」有 65 个分句，
        # 那是每行一句、行间无空行的排版，被当成了一个段落。照它建骨架就会
        # 生成 15+ 分句的长句（CLI 实测出现过）。这些分句仍进 global_pool，
        # 只当槽位素材，不当句形样本。
        if len(clauses) > max_clauses:
            continue
        shape = (len(clauses), tuple(bucket(len(c)) for c in clauses))
        shapes[shape] += 1
        by_shape[shape].append(index)
    return shapes, global_pool, by_shape


def compose(shapes, paragraphs, global_pool, rng: random.Random, weights=None,
            by_shape=None):
    """按骨架权重拼一条；优先同段取样，找不到才退全库。

    weights 为空时退化为语料频次（与 W7 行为一致），方便做对照实验。
    by_shape 为空时退回「随机挑段落再检查」，只在外部没有倒排时用。
    """
    if not shapes and not weights:
        return None
    if not weights:
        weights = dict(shapes)
    shape = rng.choices(list(weights), weights=list(weights.values()), k=1)[0]
    n_clause, buckets = shape

    if by_shape and by_shape.get(shape):
        pool = paragraphs[rng.choice(by_shape[shape])]
    else:
        candidates = [p for p in paragraphs if len(p) >= n_clause]
        pool = rng.choice(candidates) if candidates else None
    if pool:
        by_bucket: dict[str, list[str]] = collections.defaultdict(list)
        for clause in pool:
            by_bucket[bucket(len(clause))].append(clause)
        picked, same_paragraph, used = [], True, set()
        for size in buckets:
            # 同一句里不能出现重复分句：实测未去重时产出
            # 「纸在空气里翻一个身，纸在空气里翻一个身。」
            options = [c for c in (by_bucket.get(size) or global_pool.get(size) or [])
                       if c not in used]
            if not options:
                return None
            if not by_bucket.get(size):
                same_paragraph = False
            pick = rng.choice(options)
            used.add(pick)
            picked.append(pick)
        return {"text": join_clauses(picked),
                "skeleton": f"{n_clause}分句/" + "+".join(buckets),
                "same_paragraph": same_paragraph}

    picked, used = [], set()
    for size in buckets:
        options = [c for c in (global_pool.get(size) or []) if c not in used]
        if not options:
            return None
        pick = rng.choice(options)
        used.add(pick)
        picked.append(pick)
    return {"text": join_clauses(picked),
            "skeleton": f"{n_clause}分句/" + "+".join(buckets),
            "same_paragraph": False}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", help="书目录（含 正文/ 子目录）")
    parser.add_argument("--list-books", action="store_true",
                        help="列出 write 下有可用叙事段落的书与段数")
    parser.add_argument("-n", type=int, default=5)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--rerank-k", type=int, default=3, help="每条位子生成几倍候选再挑")
    parser.add_argument("--feedback", default=str(ROOT / "output" / "pipeline"),
                        help="产出率来源：目录则扫 selected*.jsonl，文件则读该文件")
    parser.add_argument("--no-feedback", action="store_true", help="关掉产出率加权，做对照")
    parser.add_argument("--gain", type=float, default=1.5, help="产出率对权重的影响强度")
    parser.add_argument("--min-samples", type=int, default=5, help="骨架至少几条样本才参与调整")
    parser.add_argument("--max-clauses", type=int, default=6,
                        help="超过这个分句数的块不建骨架（排版噪音，不是句形）")
    parser.add_argument("--textpipe", action="store_true",
                        help="先用 textpipe 做 L0 规范化（默认关；也可 AI_DACAO_TEXTPIPE=1）")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.list_books:
        root = pathlib.Path(args.corpus or (ROOT / "packages" / "write"))
        rows = []
        for book in sorted(p for p in root.iterdir() if p.is_dir()):
            paragraphs = load_paragraphs(book)
            if paragraphs:
                rows.append((book.name, len(paragraphs)))
        print(f"{'书':<30}{'段落':>8}")
        for name, count in sorted(rows, key=lambda kv: -kv[1]):
            print(f"{name:<30}{count:>8}")
        print(f"\n可用 {len(rows)} 本")
        return 0

    if not args.corpus:
        print("需要 --corpus 或 --list-books", file=sys.stderr)
        return 2

    corpus = pathlib.Path(args.corpus)
    if not corpus.is_dir():
        print(f"语料目录不存在：{corpus}", file=sys.stderr)
        return 2

    pipe = None
    if args.textpipe or os.environ.get("AI_DACAO_TEXTPIPE"):
        # 别写成 `from paixu.textpipe import build`：会遮蔽本模块的 build()，
        # 后面 `build(paragraphs, ...)` 直接 UnboundLocalError（实测踩过）
        from paixu.textpipe import TextpipeConfig, build as build_pipe

        config = TextpipeConfig.from_env()
        pipe = build_pipe({"enabled": True,
                           "normalize": {"profile": config.normalize.profile}})
        print(f"textpipe: {pipe.describe()}", file=sys.stderr)
    paragraphs = load_paragraphs(corpus, textpipe=pipe)
    if not paragraphs:
        print(f"没有可用的叙事段落：{corpus}", file=sys.stderr)
        return 2

    shapes, global_pool, by_shape = build(paragraphs, random.Random(args.seed),
                                          max_clauses=args.max_clauses)
    scorer = NgramScorer([c for p in paragraphs for c in p])
    rng = random.Random(args.seed)

    feedback = {} if args.no_feedback else load_feedback(pathlib.Path(args.feedback))
    weights, weight_info = shape_weights(shapes, feedback, gain=args.gain,
                                         min_samples=args.min_samples)

    out = []
    for index in range(args.n):
        best = None
        for _ in range(max(1, args.rerank_k)):
            candidate = compose(shapes, paragraphs, global_pool, rng, weights, by_shape)
            if candidate is None:
                continue
            candidate["score"] = round(scorer.score(candidate["text"]), 3)
            if best is None or candidate["score"] > best["score"]:
                best = candidate
        if best:
            best["id"] = f"sk-{args.seed}-{index + 1:03d}"
            out.append(best)

    if args.json:
        print(json.dumps({"paragraphs": len(paragraphs),
                          "shapes": len(shapes),
                          "shape_index": len(by_shape),
                          "max_clauses": args.max_clauses,
                          "weighting": weight_info,
                          "items": out}, ensure_ascii=False, indent=1))
    else:
        for item in out:
            print(item["text"])
    return 0 if out else 1


if __name__ == "__main__":
    raise SystemExit(main())
