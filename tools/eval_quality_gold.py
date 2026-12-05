"""金标评测（peasy.quality.v1 契约版）。

与 tools/eval_gold.py 的区别：老脚本依赖 easy_ai.ai.* 私有模块（1.0.1 的
calibration/model_store/rules 在 venv 里并不存在，实测 import 失败），
本脚本只走 peasy-ai 独立仓的 `peasy.quality.v1` 端口与 `QualityService`：
- 模型来自 app.paths.quality_model_dir()
- tokenizer 口径由 meta 里的 spec 决定，不由脚本猜
- 置信度阈值扫描复用 QualityService.route 的 accept/escalate 语义

用法：
    python tools/eval_quality_gold.py --peasy-src <PEASY_SRC>
    python tools/eval_quality_gold.py --peasy-src <PEASY_SRC> --sweep-thresholds
"""
from __future__ import annotations

import argparse
import os
import hashlib
import json
import sys
import time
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


def ece(probs, labels, bins: int = 10) -> float:
    """Expected Calibration Error：与老脚本同口径的直方图估计。"""
    import numpy as np
    probs = np.asarray(probs, dtype=float)
    labels = np.asarray(labels, dtype=int)
    total = 0.0
    for index in range(bins):
        low, high = index / bins, (index + 1) / bins
        mask = (probs >= low) & (probs < high)
        if not mask.any():
            continue
        avg_conf = float(probs[mask].mean())
        avg_acc = float((labels[mask] == 1).mean())
        total += float(mask.sum()) / len(probs) * abs(avg_conf - avg_acc)
    return round(total, 4)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--peasy-src", default=None)
    ap.add_argument("--gold", default=str(ROOT / "eval" / "gold.v3.jsonl"),
                    help="默认 v3（83 条）；旧基线用 --gold eval/gold.jsonl（32 条）")
    ap.add_argument("--min-accuracy", type=float, default=0.75)
    ap.add_argument("--sweep-thresholds", action="store_true")
    ap.add_argument("--no-report", action="store_true")
    args = ap.parse_args()

    peasy_src = resolve_peasy_src(args.peasy_src)
    if peasy_src is None:
        print("找不到 peasy-ai quality 实现：请 --peasy-src 指向独立仓 src", file=sys.stderr)
        return 2
    sys.path.insert(0, str(peasy_src))

    from easy_ai.quality.facade import QualityService  # noqa: E402
    from easy_ai.packs.quality.model_store import load_meta, load_version  # noqa: E402

    gold_path = Path(args.gold).resolve()
    rows = [json.loads(l) for l in gold_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    # 先把实际条数与分布打出来：交接文档曾把 83 行写成「200 条 good」，
    # 不打印就只能继续靠转述。
    from collections import Counter as _Counter
    print(f"[eval] gold={gold_path.name} n={len(rows)} "
          f"labels={dict(_Counter(r.get('label') for r in rows))}", file=sys.stderr)
    for row in rows:
        if row.get("label") not in ("good", "bad") or not row.get("text"):
            print(f"gold 行缺 label/text: {row.get('id')}", file=sys.stderr)
            return 2

    model_dir = quality_model_dir(ROOT)
    meta = load_meta(model_dir) or {}
    service = QualityService(model_dir=str(model_dir), tokenizer_spec=meta.get("tokenizer") or {"kind": "char"})
    if not service.available:
        print("no current model; run tools/train_quality_local.py first", file=sys.stderr)
        return 2

    golds = [r["label"] for r in rows]
    preds = []
    confs = []
    for row in rows:
        result = service.classify(row["text"])
        preds.append(result["label"])
        confs.append(result["confidence"])
    hits = sum(g == p for g, p in zip(golds, preds))
    accuracy = round(hits / len(rows), 4)

    correct_good = sum(1 for g, p in zip(golds, preds) if g == "good" and p == "good")
    pred_good = sum(1 for p in preds if p == "good")
    true_good = sum(1 for g in golds if g == "good")
    precision_good = round(correct_good / max(1, pred_good), 4)
    recall_good = round(correct_good / max(1, true_good), 4)

    # macro-F1：v3 是 good 30 / bad 53，只看 accuracy 会被 bad 主导。
    def _f1(positive: str) -> float:
        tp = sum(1 for g, p in zip(golds, preds) if g == positive and p == positive)
        fp = sum(1 for g, p in zip(golds, preds) if g != positive and p == positive)
        fn = sum(1 for g, p in zip(golds, preds) if g == positive and p != positive)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        return 2 * precision * recall / (precision + recall) if precision + recall else 0.0

    macro_f1 = round((_f1("good") + _f1("bad")) / 2, 4)

    if args.sweep_thresholds:
        lines = ["threshold  auto  coverage  precision  wrong  escalated",
                 "---------  ----  --------  ---------  -----  ---------"]
        for step in range(10):
            threshold = round(0.50 + step * 0.05, 2)
            auto = [i for i, c in enumerate(confs) if c >= threshold]
            correct = sum(1 for i in auto if preds[i] == golds[i])
            lines.append(
                f"{threshold:>9.2f}  {len(auto):>4}  {len(auto)/len(rows):>8.0%}  "
                f"{correct/max(1,len(auto)):>9.0%}  {len(auto)-correct:>5}  {len(rows)-len(auto):>9}"
            )
        print("\n".join(lines))
        return 0

    report = {
        "gold": len(rows),
        "accuracy": accuracy,
        "precision_good": precision_good,
        "recall_good": recall_good,
        "macro_f1": macro_f1,
        "gold_file": gold_path.name,
        "labels": dict(__import__("collections").Counter(golds)),
        "ece": ece([c if p == "good" else 1 - c for c, p in zip(confs, preds)],
                   [1 if g == "good" else 0 for g in golds]),
        "model_version": service.version,
        "best_mode": meta.get("mode"),
        "tokenizer": (meta.get("tokenizer") or {}).get("kind", "char"),
        "dataset_sha256": hashlib.sha256(gold_path.read_bytes()).hexdigest()[:16],
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "contract": "peasy.quality.v1",
    }
    print(json.dumps(report, ensure_ascii=False))
    if not args.no_report:
        target_dir = ROOT / "output" / "eval"
        target_dir.mkdir(parents=True, exist_ok=True)
        name = f"{time.strftime('%Y%m%d')}-v1-{service.version or 'unknown'}.json"
        (target_dir / name).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if accuracy >= args.min_accuracy else 1


if __name__ == "__main__":
    raise SystemExit(main())
