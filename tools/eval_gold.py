"""金标回归：固定 gold.jsonl，输出质量指标并按阈值退出。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

from easy_ai.ai.calibration import ece
from easy_ai.ai.model_store import load_current, load_meta
from easy_ai.ai.rules import rule_signal


def load_gold(path: Path):
    rows = [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]
    for row in rows:
        if row.get("label") not in ("good", "bad") or not row.get("text"):
            raise ValueError(f"gold 行缺少 label/text: {row.get('id')}")
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gold", default=str(ROOT / "eval" / "gold.jsonl"))
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--min-accuracy", type=float, default=0.75)
    parser.add_argument("--max-ece", type=float, default=0.35)
    args = parser.parse_args()
    rows = load_gold(Path(args.gold))
    if args.check_only:
        print(json.dumps({"gold": len(rows), "good": sum(r["label"] == "good" for r in rows),
                          "bad": sum(r["label"] == "bad" for r in rows)}, ensure_ascii=False))
        return 0

    model = load_current(ROOT / "output" / "models" / "peasy", ROOT)
    if model is None:
        print("no current model; run pipeline first", file=sys.stderr)
        return 2
    meta = load_meta(ROOT / "output" / "models" / "peasy") or {}
    # tokenizer 由环境变量提供，不烤盘符。未设置时不注入——
    # 这意味着 hybrid 模式会退回模型自带的 char 特征，指标口径随之变化，
    # 所以显式打一条 stderr 提示，避免「跑了但不知道跑的是哪套特征」。
    token_path = os.environ.get("AI_DACAO_TOKENIZER")
    mode = getattr(model, "_feature_mode", "char")
    # 口径必须写进报告：同一个模型在有/无 tokenizer 下 ECE 差 0.03，
    # 而这不是模型变化，是特征口径变化。报告里不带这一项，两次结果就没法比。
    tokenizer_tag = "none"
    if mode in ("token", "hybrid"):
        if token_path and Path(token_path).is_file():
            from paixu.textgen.tokenizer import get_tokenizer
            model._tokenizer = get_tokenizer(str(token_path))
            digest = hashlib.sha256(Path(token_path).read_bytes()).hexdigest()[:12]
            tokenizer_tag = f"sha256:{digest}"
            print(f"[eval] tokenizer={token_path} ({tokenizer_tag})", file=sys.stderr)
        else:
            print(
                f"[eval] 警告：模型特征模式为 {mode}，但未设置 AI_DACAO_TOKENIZER；"
                "本次评测退回 char 特征，指标与历史报告不可直接比较",
                file=sys.stderr,
            )

    labels = np.asarray([0 if row["label"] == "good" else 1 for row in rows])
    probs = np.asarray([model.predict_proba(row["text"]) for row in rows])
    pred = probs.argmax(axis=1)
    accuracy = float((pred == labels).mean())
    good_mask = labels == 0
    true_positive = int(((pred == 0) & (labels == 0)).sum())
    false_positive = int(((pred == 0) & (labels == 1)).sum())
    precision = true_positive / max(1, true_positive + false_positive)
    recall = true_positive / max(1, int(good_mask.sum()))
    reject = [rule_signal(row["text"])["reject"] for row in rows]
    system_pred = np.asarray([1 if flag else int(p) for flag, p in zip(reject, pred)])
    system_accuracy = float((system_pred == labels).mean())
    reject_tp = sum(1 for flag, label in zip(reject, labels) if flag and label == 1)
    result = {"gold": len(rows), "accuracy": round(accuracy, 3), "precision_good": round(precision, 3),
              "recall_good": round(recall, 3), "ece": round(ece(probs, labels), 3),
              "rule_reject": sum(reject), "rule_reject_precision": round(reject_tp / max(1, sum(reject)), 3),
              "system_accuracy": round(system_accuracy, 3),
              "model_version": meta.get("version"), "best_mode": meta.get("mode"),
              "tokenizer": tokenizer_tag}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if system_accuracy >= args.min_accuracy and result["ece"] <= args.max_ece else 1


if __name__ == "__main__":
    raise SystemExit(main())
