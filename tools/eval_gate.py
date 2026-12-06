#!/usr/bin/env python3
"""评测门禁：基线签名 + 分项报差异 + 失败绝不自动更新（2026-12-06）。

范式来源：`superengine/visualgate.py` 的三条纪律（实测沉淀，直接迁移）：
1. **只比可复现的数据层** —— 不把模型文件大小、时间戳等环境量混进签名；
2. **分项报差异** —— overall 降 vs good 类降 vs bad 类降 vs 分来源降，分开说「变了什么」；
3. **失败绝不自动更新基线** —— `--record` 必须由人显式触发；自动回写等于让期望值跟着实现走。

与 `_record_eval_history`（pipeline 内，连续两轮下降→停训）分工：
本工具管「基线签名与分项差异」，那条管「飞轮刹车」。

    python tools/eval_gate.py --check     # 与基线比对，输出分项差异
    python tools/eval_gate.py --record    # 人工确认后写基线（会打印警告）
"""
from __future__ import annotations

import argparse, hashlib, json, sys
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASELINE = ROOT / "eval" / "eval_baseline.json"
FROZEN = ROOT / "eval" / "eval_frozen_v1.jsonl"
RESULT = ROOT / "output" / "eval" / "last_eval.json"

TOLERANCE = {"overall": 0.01, "class": 0.02, "source": 0.03}


def frozen_signature() -> Dict[str, Any]:
    """冻结集签名：行数 + 逐条 (id,label) 排序后的哈希 + label 分布。"""
    if not FROZEN.is_file():
        return {"rows": 0, "sha256": "", "labels": {}}
    lines = [l for l in FROZEN.read_text("utf-8").splitlines() if l.strip()]
    pairs = []
    labels: Dict[str, int] = {}
    for line in lines:
        item = json.loads(line)
        label = str(item.get("label", ""))
        pairs.append(f"{item.get('id')}:{label}")
        labels[label] = labels.get(label, 0) + 1
    return {
        "rows": len(lines),
        "sha256": hashlib.sha256("\n".join(sorted(pairs)).encode()).hexdigest()[:16],
        "labels": labels,
    }


def classify_delta(base: Dict[str, Any], cur: Dict[str, Any]) -> list[str]:
    """分项差异：overall / class / source 三类，各自阈值不同。"""
    findings: list[str] = []
    b, c = base.get("accuracy"), cur.get("accuracy")
    if b is not None and c is not None:
        delta = round(float(c) - float(b), 4)
        if delta < -TOLERANCE["overall"]:
            findings.append(f"overall 下降 {delta:+.4f}（阈值 -{TOLERANCE['overall']}）")
        elif delta > TOLERANCE["overall"]:
            findings.append(f"overall 提升 {delta:+.4f}")
        else:
            findings.append(f"overall 持平（{delta:+.4f}，容差 ±{TOLERANCE['overall']}）")
    for key in ("by_label", "by_source"):
        bsec, csec = base.get(key) or {}, cur.get(key) or {}
        for name in sorted(set(bsec) & set(csec)):
            d = round(float(csec[name]) - float(bsec[name]), 4)
            level = "class" if key == "by_label" else "source"
            if d < -TOLERANCE[level]:
                findings.append(f"{key}.{name} 下降 {d:+.4f}（阈值 -{TOLERANCE[level]}）")
            elif abs(d) > TOLERANCE[level]:
                findings.append(f"{key}.{name} 变化 {d:+.4f}")
    return findings


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--record", action="store_true")
    ap.add_argument("--accuracy", type=float, default=None, help="本次准确率（不传则读 last_eval.json）")
    ap.add_argument("--force-reset", action="store_true", help="允许下调基线（棘轮例外，须配 --reason）")
    ap.add_argument("--reason", default="", help="下调基线的理由（写入审计字段）")
    args = ap.parse_args()

    if not (args.check or args.record):
        print("需要 --check 或 --record", file=sys.stderr)
        return 2

    sig = frozen_signature()
    current: Dict[str, Any] = {"accuracy": args.accuracy}
    if current["accuracy"] is None:
        if RESULT.is_file():
            payload = json.loads(RESULT.read_text("utf-8"))
            current.update({k: payload.get(k) for k in ("accuracy", "by_label", "by_source")})
        else:
            print(f"没有评测结果：{RESULT}（先跑 eval）；或用 --accuracy 显式给值", file=sys.stderr)
            return 2

    if args.record:
        # 三纪律之三：必须人显式触发；把签名与指标一起写入，便于事后追责
        # 范式补充（govrule 基线棘轮）：基线**只允许单调不降**——想降必须 --force-reset 写理由，
        # 否则「模型变差→顺手调低基线」会把门禁变成橡皮图章。
        previous = json.loads(BASELINE.read_text("utf-8")) if BASELINE.is_file() else None
        new_acc = current.get("accuracy")
        if (
            previous is not None and not args.force_reset
            and previous.get("accuracy") is not None and new_acc is not None
            and float(new_acc) < float(previous["accuracy"]) - TOLERANCE["overall"]
        ):
            print(
                f"⛔ 棘轮拒绝：新基线 {new_acc:.4f} 低于旧基线 {previous['accuracy']:.4f}。\n"
                f"   基线只能升不能降；确需下调请加 --force-reset --reason \"...\"（会写入审计字段）。",
                file=sys.stderr)
            return 3
        baseline = {
            "recorded_at": "2026-12-06",
            "recorded_by": "human-explicit",
            "frozen_eval": sig,
            "accuracy": new_acc,
            "by_label": current.get("by_label") or {},
            "by_source": current.get("by_source") or {},
            "tolerance": TOLERANCE,
            "ratchet": {
                "previous_accuracy": (previous or {}).get("accuracy"),
                "forced_reset": bool(args.force_reset),
                "reset_reason": args.reason or "",
            },
        }
        BASELINE.write_text(json.dumps(baseline, ensure_ascii=False, indent=1), encoding="utf-8")
        print("⚠ 已写基线（--record 由人显式触发）。请确认这不是「让期望值跟着实现走」。")
        print(json.dumps({"frozen_eval": sig, "accuracy": baseline["accuracy"],
                          "ratchet": baseline["ratchet"]}, ensure_ascii=False))
        return 0

    if not BASELINE.is_file():
        print("没有基线：先人工确认后执行 --record", file=sys.stderr)
        return 2
    baseline = json.loads(BASELINE.read_text("utf-8"))
    base_sig = baseline.get("frozen_eval") or {}

    errors: list[str] = []
    if base_sig.get("sha256") and sig.get("sha256") != base_sig.get("sha256"):
        errors.append(
            f"冻结集变了（基线 {base_sig.get('sha256')} → 现场 {sig.get('sha256')}）："
            "改冻结集必须重跑标注与校准，不能悄悄替换")
    findings = classify_delta(baseline, current)
    regression = [f for f in findings if "下降" in f]

    report = {
        "gate": "fail" if (errors or regression) else "pass",
        "frozen_eval_match": not errors,
        "errors": errors,
        "findings": findings,
        "tolerance": TOLERANCE,
        "discipline": "失败绝不自动更新基线；--record 须人显式触发",
    }
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["gate"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
