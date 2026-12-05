"""多维度评测本地质量模型（只读，不改模型）。

维度来自联网调研的五维框架 + 长文本分类实践：
- 整体性能：accuracy / macro-F1（域内 test + 外部 gold）
- 类别均衡：per-class precision/recall/F1
- 子群体差异：gold 按 source 分组
- 输入长度敏感性：20/50/100/200/400 字 chunk + 长文拼接
- 扰动鲁棒性：无标点 / 插入"的" / 重复尾巴 / 同义模板（只扰 gold，不改标签）
- 校准与延迟：ECE / Brier / 置信度阈值覆盖 / P50/P95 延迟

用法：python tools/score_quality_model.py --peasy-src <PEASY_SRC>
"""
from __future__ import annotations

import argparse
import os
import hashlib
import json
import random
import re
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.paths import quality_model_dir  # noqa: E402


def resolve_peasy_src(explicit: str | None) -> Path | None:
    candidates = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    candidates += [ROOT.parent / "peasy-ai" / "src"]   # 平级放置即可，不写死盘符
    env = os.environ.get("PEASY_SRC")
    if env:
        candidates.insert(0, Path(env).expanduser())
    for path in candidates:
        if (path / "easy_ai" / "quality" / "facade.py").is_file():
            return path.resolve()
    return None


def prf(golds, preds, positive):
    tp = sum(1 for g, p in zip(golds, preds) if g == positive and p == positive)
    fp = sum(1 for g, p in zip(golds, preds) if g != positive and p == positive)
    fn = sum(1 for g, p in zip(golds, preds) if g == positive and p != positive)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(f1, 4), "support": tp + fn}


def score(golds, preds):
    return {
        "n": len(golds),
        "accuracy": round(sum(g == p for g, p in zip(golds, preds)) / len(golds), 4) if golds else 0.0,
        "per_class": {label: prf(golds, preds, label) for label in ("good", "bad")},
        "macro_f1": round(statistics.mean(prf(golds, preds, x)["f1"] for x in ("good", "bad")), 4),
    }


def ece_brier(service, rows):
    confs, labels = [], []
    for row in rows:
        result = service.classify(row["text"])
        conf = result["confidence"]
        positive = 1 if result["label"] == "good" else 0
        confs.append(conf if positive else 1 - conf)
        labels.append(1 if row["label"] == "good" else 0)
    bins = 10
    ece = 0.0
    for i in range(bins):
        lo, hi = i / bins, (i + 1) / bins
        mask = [j for j, c in enumerate(confs) if lo <= c < hi]
        if not mask:
            continue
        avg_conf = statistics.mean(confs[j] for j in mask)
        avg_acc = statistics.mean(1 if labels[j] == 1 else 0 for j in mask)
        ece += len(mask) / len(rows) * abs(avg_conf - avg_acc)
    brier = statistics.mean((c - y) ** 2 for c, y in zip(confs, labels))
    return {"ece": round(ece, 4), "brier": round(brier, 4)}


def perturb(text: str, kind: str, rnd: random.Random) -> str:
    if kind == "strip_punct":
        return re.sub(r"[，。！？；：、]", "", text)
    if kind == "insert_de":
        chars = list(text)
        for _ in range(4):
            pos = rnd.randrange(len(chars) + 1)
            chars.insert(pos, "的")
        return "".join(chars)
    if kind == "repeat_tail":
        return text + text[-8:]
    if kind == "shuffle_sentences":
        parts = [p for p in re.split(r"(?<=[。！？])", text) if p.strip()]
        if len(parts) < 2:
            return text
        rnd.shuffle(parts)
        return "".join(parts)
    raise ValueError(kind)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--peasy-src", default=None)
    ap.add_argument("--out", default=str(ROOT / "docs" / "QUALITY-MODEL-SCORE.json"))
    args = ap.parse_args()

    peasy_src = resolve_peasy_src(args.peasy_src)
    if peasy_src is None:
        print("--peasy-src 未找到", file=sys.stderr)
        return 2
    sys.path.insert(0, str(peasy_src))

    from easy_ai.quality.facade import QualityService  # noqa: E402

    service = QualityService(model_dir=str(quality_model_dir(ROOT)),
                             tokenizer_spec={"kind": "char"})
    if not service.available:
        print("无可用模型", file=sys.stderr)
        return 2

    data = [json.loads(l) for l in (ROOT / "data" / "train.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    gold = [json.loads(l) for l in (ROOT / "eval" / "gold.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    test = [r for r in data if r.get("split") == "test"]

    def predict(rows):
        return [service.classify(r["text"])["label"] for r in rows]

    result = {
        "scope": {"contract": "peasy.quality.v1", "model_version": service.version,
                  "note": "数值均为本机时点实测；换机/换数据/换版本需复测。"},
        "performance": {"in_domain_test": score([r["label"] for r in test], predict(test)),
                        "external_gold": score([r["label"] for r in gold], predict(gold))},
    }

    # 子群体：gold 按 source
    groups = {}
    for src in sorted({r["source"] for r in gold}):
        subset = [r for r in gold if r["source"] == src]
        groups[src] = score([r["label"] for r in subset], predict(subset))
    result["subgroups"] = groups

    # 输入长度：按字符截断（不扰标签，只看同一样本在不同长度下的判定）
    length_bands = {}
    for width in (20, 50, 100, 200, 400):
        subset = [dict(r, text=r["text"][:width]) for r in gold]
        length_bands[f"head_{width}"] = score([r["label"] for r in subset], predict(subset))
    good_texts = [r["text"] for r in gold if r["label"] == "good"]
    bad_texts = [r["text"] for r in gold if r["label"] == "bad"]
    long_rows = []
    for label, texts in (("good", good_texts), ("bad", bad_texts)):
        for i in range(8):
            base = texts[i % len(texts)]
            long_rows.append({"label": label, "text": (base + " ") * 6})
    length_bands["concat_6x"] = score([r["label"] for r in long_rows], predict(long_rows))
    # 金标最长仅 56 字，head_50 以上等于没截 —— 必须补真实长度分层，
    # 否则会把「截断无效」误读成「长度鲁棒」。样本来自 test 分集（与金标不同源）。
    real_pool_good = [r["text"] for r in test if r["label"] == "good"]
    real_pool_bad = [r["text"] for r in test if r["label"] == "bad"]
    rnd_len = random.Random(11)
    for width in (100, 200, 400, 800):
        rows = []
        for label, pool in (("good", real_pool_good), ("bad", real_pool_bad)):
            for _ in range(20):
                text = ""
                while len(text) < width:
                    text += rnd_len.choice(pool)
                rows.append({"label": label, "text": text[:width]})
        length_bands[f"real_{width}"] = score([r["label"] for r in rows], predict(rows))
    result["input_length"] = length_bands
    result["input_length_caveat"] = (
        f"gold 最长 {max(len(r['text']) for r in gold)} 字，head_50/100/200/400 与原文相同；"
        "长度结论以 real_* 为准。"
    )

    # 扰动鲁棒性
    rnd = random.Random(7)
    robustness = {}
    for kind in ("strip_punct", "insert_de", "repeat_tail", "shuffle_sentences"):
        subset = [dict(r, text=perturb(r["text"], kind, rnd)) for r in gold]
        robustness[kind] = score([r["label"] for r in subset], predict(subset))
    result["robustness"] = robustness

    # 校准 + 延迟
    result["calibration"] = ece_brier(service, gold)
    latencies = []
    for _ in range(3):
        for row in gold:
            start = time.perf_counter()
            service.classify(row["text"])
            latencies.append((time.perf_counter() - start) * 1000)
    latencies.sort()
    result["latency_ms"] = {
        "p50": round(latencies[len(latencies) // 2], 3),
        "p95": round(latencies[int(len(latencies) * 0.95)], 3),
        "n": len(latencies),
    }

    # 数据泄漏：gold 与训练/增强集文本零重叠
    aug = [json.loads(l) for l in (ROOT / "data" / "quality" / "train_aug.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    gold_texts = {r["text"] for r in gold}
    result["leakage"] = {
        "gold_vs_base_overlap": len(gold_texts & {r["text"] for r in data}),
        "gold_vs_augmented_overlap": len(gold_texts & {r["text"] for r in aug}),
    }
    result["dataset_sha256"] = {
        "gold": hashlib.sha256((ROOT / "eval" / "gold.jsonl").read_bytes()).hexdigest()[:16],
        "augmented": hashlib.sha256((ROOT / "data" / "quality" / "train_aug.jsonl").read_bytes()).hexdigest()[:16],
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "out": str(out),
        "in_domain_accuracy": result["performance"]["in_domain_test"]["accuracy"],
        "gold_accuracy": result["performance"]["external_gold"]["accuracy"],
        "gold_macro_f1": result["performance"]["external_gold"]["macro_f1"],
        "ece": result["calibration"]["ece"],
        "leakage": result["leakage"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
