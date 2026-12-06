#!/usr/bin/env python3
"""阶段 0：冻结 eval_frozen_v1（eval 诚实化，2026-12-06）。

口径（承接《AI能力缺口评估与改造路线》P0-1/P0-2）：
- 只收非同源人工标注（gold-graded.jsonl，source=handwritten，grade=recomputable）；
- 与 gold.v3（同源构造）做精确重复 + 8-gram 重叠检查，泄漏一律剔除并出入档；
- 每条补 lineage 字段 {sha256, seed_id, gen_model, gen_version, filter_verdicts, split}；
- 输出 eval_frozen_v1.jsonl + freeze_report.json（gitignored 生成物）。

用法：python tools/freeze_eval.py [--root <ai-dacao repo root>]
"""
from __future__ import annotations

import argparse, hashlib, json, sys
from pathlib import Path

ROOT_DEFAULT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def norm(text: str) -> str:
    return "".join(text.split()).lower()


def ngrams(text: str, n: int = 8) -> set[str]:
    s = norm(text)
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    args = ap.parse_args()
    root = Path(args.root)
    eval_dir = root / "eval"
    src = eval_dir / "gold-graded.jsonl"
    v3 = eval_dir / "gold.v3.jsonl"
    if not src.is_file():
        print(f"缺 {src}", file=sys.stderr)
        return 2

    graded = [json.loads(x) for x in src.read_text(encoding="utf-8").splitlines() if x.strip()]
    v3rows = [json.loads(x) for x in v3.read_text(encoding="utf-8").splitlines() if x.strip()] if v3.is_file() else []
    v3_norm = {norm(r.get("text", "")) for r in v3rows}
    v3_grams = set().union(*(ngrams(r.get("text", "")) for r in v3rows)) if v3rows else set()

    out, dropped = [], []
    seen: set[str] = set()
    for row in graded:
        text = str(row.get("text", ""))
        ntext = norm(text)
        overlaps = ngrams(text) & v3_grams
        reason = None
        if row.get("source") != "handwritten":
            reason = "not_handwritten"
        elif row.get("grade") != "recomputable":
            reason = "not_recomputable"
        elif ntext in v3_norm:
            reason = "exact_leak_from_v3"
        elif overlaps:
            reason = f"8gram_overlap_from_v3({len(overlaps)})"
        elif ntext in seen:
            reason = "duplicate"
        if reason:
            dropped.append({"id": row.get("id"), "reason": reason})
            continue
        seen.add(ntext)
        out.append({
            "id": row.get("id"),
            "text": text,
            "label": row.get("label"),
            "source": "handwritten",
            "split": "frozen_eval_v1",
            "lineage": {
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "seed_id": row.get("id"),
                "gen_model": "human",
                "gen_version": "handwritten-2026-11",
                "filter_verdicts": ["source=handwritten", "grade=recomputable", "overlap=0"],
            },
        })

    target = eval_dir / "eval_frozen_v1.jsonl"
    with target.open("w", encoding="utf-8") as f:
        for row in out:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    report = {
        "frozen_at": "2026-12-06",
        "source": "eval/gold-graded.jsonl",
        "excluded_v3": "eval/gold.v3.jsonl (homogeneous, uncalibrated)",
        "kept": len(out),
        "dropped": dropped,
        "note": "v3 的 0.9398 是同源构造集准确率，不可外推；本冻结集是最小可证伪基线，非标注完成态。",
    }
    report_path = eval_dir / "freeze_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"kept={len(out)} dropped={len(dropped)} -> {target}")
    for d in dropped:
        print(f"  drop {d['id']}: {d['reason']}")
    print("P0-1 仍需人工 300 条 + 100 偏好对（模板见 docs/ANNOTATION-TEMPLATE.md）——本冻结集非完整金标")
    return 0


if __name__ == "__main__":
    sys.exit(main())
