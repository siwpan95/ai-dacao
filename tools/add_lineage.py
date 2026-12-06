#!/usr/bin/env python3
"""P0-2：给已有训练集补 lineage 并做污染审计（2026-12-06）。

为什么单独一个工具而不是改 build_dataset：正规重建需要 `packages/write/正文`
（submodule，当前未检出）；已有 `data/train.jsonl` 是既成事实，不能因为源缺失就丢。
本工具**不改原文件**，输出 `data/train.lineage.jsonl` + `data/lineage_audit.json`。

口径（承接《AI能力缺口评估与改造路线》P0-2 + 生产去重实践）：
- 每条强制 {sha256, seed_id, gen_model, gen_version, filter_verdicts[], split}；
- 精确重复按 sha256 剔除，8-gram 与 `eval_frozen_v1` 重叠（阈值 0）剔除并记账；
- 合成占比上限 ≤ 50%，超限只报告不静默通过（`within_cap=false`）。

用法：python tools/add_lineage.py [--write]
"""
from __future__ import annotations

import argparse, hashlib, json, sys
from collections import Counter
from pathlib import Path

ROOT_DEFAULT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REQUIRED = ("sha256", "seed_id", "gen_model", "gen_version", "filter_verdicts", "split")


def grams(text: str, n: int = 8) -> set[str]:
    s = "".join(str(text).split()).lower()
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    ap.add_argument("--write", action="store_true", help="写出 train.lineage.jsonl")
    args = ap.parse_args()
    root = Path(args.root)
    src = root / "data" / "train.jsonl"
    frozen = root / "eval" / "eval_frozen_v1.jsonl"
    if not src.is_file():
        print(f"缺 {src}", file=sys.stderr)
        return 2

    fz_hashes, fz_grams = set(), set()
    if frozen.is_file():
        for line in frozen.read_text("utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                text = str(item.get("text", ""))
                fz_hashes.add(hashlib.sha256(text.encode("utf-8")).hexdigest())
                fz_grams |= grams(text)

    rows = [json.loads(x) for x in src.read_text("utf-8").splitlines() if x.strip()]
    out, dropped, seen = [], [], set()
    for row in rows:
        text = str(row.get("text", ""))
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        source = str(row.get("source") or "unknown")
        if sha in seen:
            dropped.append({"sha256": sha[:16], "reason": "exact_dup", "source": source})
            continue
        if sha in fz_hashes:
            dropped.append({"sha256": sha[:16], "reason": "exact_leak_frozen_eval", "source": source})
            continue
        if grams(text) & fz_grams:
            dropped.append({"sha256": sha[:16], "reason": "8gram_overlap_frozen_eval", "source": source})
            continue
        seen.add(sha)
        out.append({
            "text": text,
            "label": row.get("label"),
            "source": source,
            "split": row.get("split") or "train",
            "sha256": sha[:16],
            "lineage": {
                "seed_id": f"{source}:{sha[:12]}",
                "gen_model": "human" if source in ("human", "degraded") else source,
                "gen_version": "build_dataset-2026-12-06",
                "filter_verdicts": [f"source={source}", "frozen_eval_overlap=0", "lineage_backfilled=2026-12-06"],
            },
        })

    counts = Counter(r["source"] for r in out)
    total = max(1, len(out))
    synthetic = counts.get("machine", 0) + counts.get("degraded", 0)
    # 字段完整性：seed_id/gen_model/gen_version/filter_verdicts 嵌在 lineage 子对象里，
    # sha256/split 在顶层——两处都要查，否则会误报「缺字段」（2026-12-06 修复）。
    nested = ("seed_id", "gen_model", "gen_version", "filter_verdicts")
    top = ("sha256", "split")
    missing = [k for k in top if not all(k in r for r in out)]
    missing += [f"lineage.{k}" for k in nested if not all(k in r.get("lineage", {}) for r in out)]
    audit = {
        "source_file": "data/train.jsonl",
        "rows_in": len(rows), "rows_out": len(out),
        "dropped": dropped[:200], "dropped_total": len(dropped),
        "sources": dict(counts),
        "synthetic_ratio": round(synthetic / total, 4),
        "within_cap_50": synthetic <= total * 0.5,
        "required_fields": list(REQUIRED),
        "missing_fields": missing,
        "note": "源正文（packages/write/正文）未检出，本工具只增量补 lineage，不重造数据集；"
                "合成占比超 50% 是既有事实，如实记录不静默通过。",
    }
    if args.write:
        target = root / "data" / "train.lineage.jsonl"
        target.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in out), encoding="utf-8")
        (root / "data" / "lineage_audit.json").write_text(
            json.dumps(audit, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"wrote {target} rows={len(out)} dropped={len(dropped)}")
    print(json.dumps({k: audit[k] for k in ("rows_in", "rows_out", "sources", "synthetic_ratio", "within_cap_50", "missing_fields")},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
