"""金标回归：固定 gold.jsonl，输出质量指标并按阈值退出。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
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


def sweep(probs, labels) -> str:
    """置信度阈值扫描：给定「自动判定」的置信度门槛，看精度与覆盖率怎么换。

    为什么要这个：accept / escalate 两个阈值现在是拍脑袋定的（0.75 / 0.55）。
    曲线给出的是「放行多少条、错多少条」的显式权衡，选阈值时有据可依，
    而不是等线上发现误判再回头调。

    口径：取两类概率的最大值作为 confidence；>= 阈值才算自动判定，
    其余算升级人工（escalate）。precision 只统计自动判定里的正确率。
    """
    confidence = probs.max(axis=1)
    pred = probs.argmax(axis=1)
    total = len(labels)
    lines = [
        f"阈值  自动判定  覆盖  精度  错判  升级人工",
        f"----  --------  ----  ----  ----  --------",
    ]
    for step in range(10):
        threshold = round(0.50 + step * 0.05, 2)
        auto = confidence >= threshold
        n_auto = int(auto.sum())
        correct = int(((pred == labels) & auto).sum())
        precision = correct / n_auto if n_auto else 0.0
        coverage = n_auto / total if total else 0.0
        lines.append(
            f"{threshold:.2f}  {n_auto:>8}  {coverage:>4.0%}  {precision:>4.0%}"
            f"  {n_auto - correct:>4}  {total - n_auto:>8}"
        )
    return "\n".join(lines)


def compare_with_baseline(current: dict, baseline_path: Path) -> int:
    """与基线比较。三条规则，顺序即优先级。

    1. 口径不同（tokenizer 不同）→ **拒绝比较**，退出码 2。
       拿 char 口径的结果去比 hybrid 口径的基线，差值没有意义。
    2. 准确率跌 > 0.02 或 ECE 涨 > 0.05 → 劣化，退出码 1。
       阈值按金标规模定：32 条时一条样本就是 3 个百分点，所以 0.02 是「至少一条」；
       金标扩到 120 条后这个阈值可以收紧。
    3. 否则通过。
    """
    if not baseline_path.is_file():
        print(f"[eval] 基线不存在：{baseline_path}", file=sys.stderr)
        return 2
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))

    if current.get("tokenizer") != baseline.get("tokenizer"):
        print(
            f"[eval] 拒绝比较：口径不同（当前 {current.get('tokenizer')} / "
            f"基线 {baseline.get('tokenizer')}）",
            file=sys.stderr,
        )
        return 2

    # 金标本身换了也不能比：32 条和 125 条上的 0.78 不是同一件事。
    if baseline.get("dataset_sha256") and current.get("dataset_sha256") != baseline["dataset_sha256"]:
        print(
            f"[eval] 拒绝比较：金标不同（当前 {current.get('dataset_sha256')} / "
            f"基线 {baseline['dataset_sha256']}）",
            file=sys.stderr,
        )
        return 2

    problems = []
    delta_accuracy = current["accuracy"] - baseline.get("accuracy", 0.0)
    delta_ece = current["ece"] - baseline.get("ece", 0.0)
    if delta_accuracy < -0.02:
        problems.append(f"accuracy {baseline['accuracy']:.3f} → {current['accuracy']:.3f}（跌 {abs(delta_accuracy):.3f}）")
    if delta_ece > 0.05:
        problems.append(f"ece {baseline['ece']:.3f} → {current['ece']:.3f}（涨 {delta_ece:.3f}）")

    tag = "（临时基线，未经人工复核）" if baseline.get("provisional") else ""
    if problems:
        print(f"[eval] 回归失败{tag}：", file=sys.stderr)
        for item in problems:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print(f"[eval] 基线通过{tag}：accuracy {delta_accuracy:+.3f} / ece {delta_ece:+.3f}",
          file=sys.stderr)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gold", default=str(ROOT / "eval" / "gold.jsonl"))
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--min-accuracy", type=float, default=0.75)
    parser.add_argument("--max-ece", type=float, default=0.35)
    parser.add_argument("--sweep-thresholds", action="store_true",
                        help="在 0.50–0.95 上扫置信度阈值，输出 precision/coverage 曲线")
    parser.add_argument("--baseline", default=None, help="与基线报告比较；劣化则退出码 1，口径不同则 2")
    parser.add_argument("--write-baseline", default=None, help="把本次结果写成基线文件")
    parser.add_argument("--no-report", action="store_true", help="不落盘到 output/eval")
    parser.add_argument("--model-version", default=None,
                        help="评测指定版本（versions/ 下的 pkl），默认评现役")
    args = parser.parse_args()
    rows = load_gold(Path(args.gold))
    if args.check_only:
        print(json.dumps({"gold": len(rows), "good": sum(r["label"] == "good" for r in rows),
                          "bad": sum(r["label"] == "bad" for r in rows)}, ensure_ascii=False))
        return 0

    from app.paths import quality_model_dir

    model_dir = quality_model_dir(ROOT)
    if args.model_version:
        from easy_ai.packs.quality.model_store import load_version

        model = load_version(model_dir, args.model_version)
        if model is None:
            print(f"指定版本不存在：{args.model_version}", file=sys.stderr)
            return 2
    else:
        model = load_current(model_dir, ROOT)
    if model is None:
        print("no current model; run pipeline first", file=sys.stderr)
        return 2
    meta = load_meta(model_dir) or {}
    if args.model_version:
        meta = {**meta, "version": args.model_version}
    # tokenizer 由 manifest 的 spec 决定，不由评测脚本猜。
    #
    # 之前是「只要模型是 token/hybrid 就注入仓内 GGUF 词表」，结果是
    # **训练用 char、评测用 GGUF**，特征口径不一致，金标分数被系统性压低。
    # 现在按 spec 走：char → 不注入（用模型自带的字符特征）；file → 按记录的路径与哈希加载。
    # 环境变量 `AI_DACAO_TOKENIZER` 仍可强制覆盖，用于对照实验。
    spec = (meta.get("tokenizer") or {})
    spec_kind = str(spec.get("kind") or "char")
    mode = getattr(model, "_feature_mode", "char")
    token_path = os.environ.get("AI_DACAO_TOKENIZER")
    if not token_path and spec_kind == "file" and spec.get("path"):
        token_path = spec["path"]
    if not token_path and spec_kind == "char":
        token_path = None
    # 口径必须写进报告：同一个模型在有/无 tokenizer 下 ECE 差 0.03，
    # 而这不是模型变化，是特征口径变化。报告里不带这一项，两次结果就没法比。
    tokenizer_tag = "none"
    if mode in ("token", "hybrid") and token_path:
        if Path(token_path).is_file():
            from paixu.textgen.tokenizer import get_tokenizer
            model._tokenizer = get_tokenizer(str(token_path))
            digest = hashlib.sha256(Path(token_path).read_bytes()).hexdigest()[:12]
            tokenizer_tag = f"sha256:{digest}"
            print(f"[eval] tokenizer={token_path} ({tokenizer_tag})", file=sys.stderr)
        else:
            print(
                f"[eval] 警告：spec 指向 {token_path} 但文件不存在；改用模型自带 char 特征",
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
    if args.sweep_thresholds:
        print(sweep(probs, labels))
        return 0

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
    result["created_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    result["dataset_sha256"] = hashlib.sha256(Path(args.gold).read_bytes()).hexdigest()[:16]
    print(json.dumps(result, ensure_ascii=False))

    if not args.no_report:
        report_dir = ROOT / "output" / "eval"
        report_dir.mkdir(parents=True, exist_ok=True)
        name = f"{time.strftime('%Y%m%d')}-{str(result.get('model_version') or 'unknown')}.json"
        (report_dir / name).write_text(json.dumps(result, ensure_ascii=False, indent=1),
                                       encoding="utf-8")

    if args.write_baseline:
        target = Path(args.write_baseline)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = dict(result)
        payload["baseline_of"] = str(Path(args.gold).name)
        payload["provisional"] = "v2" in Path(args.gold).name
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[eval] 基线已写入 {target}", file=sys.stderr)

    if args.baseline:
        return compare_with_baseline(result, Path(args.baseline))

    return 0 if system_accuracy >= args.min_accuracy and result["ece"] <= args.max_ece else 1


if __name__ == "__main__":
    raise SystemExit(main())
