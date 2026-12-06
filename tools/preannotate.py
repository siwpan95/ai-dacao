#!/usr/bin/env python3
"""金标预标注：把 300 条人工标注从「从零写」压成「复核」（2026-12-06）。

依据（联网调研）：
- LIMA：种子阶段拼信噪比，300 条精选足够；
- CFM 案例：LLM/模型预标注 + 人工复核，单条从 30s → 5–10s（人工量压到 30%）；
- Snorkel 弱监督：规则投票，分歧大的样本才交人；
- superengine `visualgate` 纪律：**预标注绝不自动成为基线**，必须人工显式确认。

产出（`eval/annotation/`，gitignore）：
- `preannotated_300.csv`：id / text / 预标 / labeler_a / labeler_b / verdict / reason
  两位标注者各自独立填，分歧由第三人填 verdict；**预标列只作参考，不参与 κ 计算**
- `preannotate_manifest.json`：抽样策略、预标规则版本、分歧率

用法：
    python tools/preannotate.py
"""
from __future__ import annotations

import argparse, csv, hashlib, json, random, re, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TARGET = 300

# 预标注规则（版本化，便于复现；只作参考列，不参与 κ）
RULES = [
    ("json_residue", lambda t: bool(re.search(r'[{}":]\s*"?\w+"?\s*:', t))),
    ("too_short", lambda t: len(t.strip()) < 12),
    ("dup_tail", lambda t: len(t) > 40 and t[-12:] in t[:-12]),
    ("no_punct_end", lambda t: not t.strip().endswith(("。", "！", "？", "…", '"', "」"))),
]


def prelabel(text: str) -> tuple[str, str]:
    hits = [name for name, fn in RULES if fn(text)]
    if hits:
        return "bad", ",".join(hits)
    return "good", "no_rule_hit"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=TARGET)
    ap.add_argument("--seed", type=int, default=23)
    args = ap.parse_args()
    rng = random.Random(args.seed)

    rows = [json.loads(x) for x in (ROOT / "data" / "train.jsonl").read_text("utf-8").splitlines() if x.strip()]
    pools = {
        "human": [r for r in rows if r.get("source") == "human"],
        "machine": [r for r in rows if r.get("source") == "machine"],
        "degraded": [r for r in rows if r.get("source") == "degraded"],
        "feedback": [r for r in rows if r.get("source") == "feedback"],
    }
    # 分层抽样：human 50%（目标域真实文本）/ 对抗与机器 40% / 回流 10%
    plan = {"human": int(args.target * 0.5), "machine": int(args.target * 0.25),
            "degraded": int(args.target * 0.15), "feedback": args.target}
    picked: list[dict] = []
    for name, want in plan.items():
        pool = pools.get(name) or []
        if not pool:
            continue
        take = min(want, len(pool))
        picked.extend(rng.sample(pool, take))
    rng.shuffle(picked)
    picked = picked[:args.target]

    out_dir = ROOT / "eval" / "annotation"
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "preannotated_300.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "source", "text", "prelabel", "prelabel_reason",
                         "labeler_a", "labeler_b", "verdict", "reason"])
        for index, row in enumerate(picked, 1):
            text = str(row.get("text", "")).replace("\n", " ")
            label, why = prelabel(text)
            writer.writerow([f"h{index:03d}", row.get("source", ""), text, label, why,
                             "", "", "", ""])

    manifest = {
        "generated_at": "2026-12-06",
        "target": args.target,
        "picked": len(picked),
        "strata": plan,
        "prelabel_rules_version": "v1-2026-12-06",
        "prelabel_rule_names": [name for name, _ in RULES],
        "prelabel_distribution": dict(Counter(prelabel(str(r.get("text", "")))[0] for r in picked)),
        "discipline": "预标列只作参考，不参与 κ；双人独立标注 labeler_a/b 后由第三人填 verdict；"
                      "预标注绝不自动成为基线（superengine visualgate 纪律）",
        "next": "双人独立标 300 条 → 计算 Cohen's κ（≥0.7）→ 分歧第三人裁决 → "
                "python tools/freeze_eval.py 重新冻结",
    }
    (out_dir / "preannotate_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False))
    print(f"\n→ {csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
