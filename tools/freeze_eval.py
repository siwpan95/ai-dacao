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


def clusters_of(texts: list[str], n: int = 8) -> list[list[int]]:
    """按 8-gram 重叠做并查集，返回同源簇的下标列表。"""
    parent = list(range(len(texts)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    owner: dict[str, int] = {}
    for index, text in enumerate(texts):
        for gram in ngrams(text, n):
            if gram in owner:
                a, b = find(owner[gram]), find(index)
                if a != b:
                    parent[b] = a
            else:
                owner[gram] = index
    buckets: dict[int, list[int]] = {}
    for index in range(len(texts)):
        buckets.setdefault(find(index), []).append(index)
    return list(buckets.values())


def cluster_drop(rows: list[dict], max_share: float) -> tuple[list[dict], list[dict]]:
    """剔除占比超过阈值的同源簇；返回 (保留行, 被剔簇信息)。

    实测 gold.v2 的 53 条 bad 里有 37 条共享同一尾句（70%），不剔掉的话
    评估指标会被这一批模板换皮样本主导——`docs/CALIBRATION-GOLD-V2-2026-12-07.json`
    已量化：全量 acc 0.6720，剔除后 0.9091。
    """
    if not rows:
        return [], []
    kept: list[dict] = []
    dropped: list[dict] = []
    for cluster in clusters_of([str(row.get("text", "")) for row in rows]):
        share = len(cluster) / len(rows)
        if len(cluster) > 1 and share > max_share:
            dropped.append(
                {
                    "size": len(cluster),
                    "share": round(share, 4),
                    "ids": [rows[index].get("id") for index in cluster],
                }
            )
            continue
        kept.extend(rows[index] for index in cluster)
    return kept, dropped


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    ap.add_argument("--out", default="eval_frozen_v1.jsonl", help="输出文件名（相对 eval/）")
    ap.add_argument("--report", default="freeze_report.json", help="报告文件名（相对 eval/）")
    ap.add_argument("--include-v2-bad", action="store_true",
                    help="从 docs/archive/eval-gold/gold.v2.jsonl 补 bad 负例（剔除同源大簇）")
    ap.add_argument("--v2", default="docs/archive/eval-gold/gold.v2.jsonl")
    ap.add_argument("--max-cluster-share", type=float, default=0.5,
                    help="同源簇占比上限，超过即整簇剔除（默认 0.5）")
    ap.add_argument("--split", default=None, help="split 字段；省略时按是否补负例推断")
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
    split_name = args.split or ("frozen_eval_v2" if args.include_v2_bad else "frozen_eval_v1")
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
            "split": split_name,
            "lineage": {
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "seed_id": row.get("id"),
                "gen_model": "human",
                "gen_version": "handwritten-2026-11",
                "filter_verdicts": ["source=handwritten", "grade=recomputable", "overlap=0"],
            },
        })

    # 补负例：手写金标只有 good，没有 bad —— 冻结集 n_neg=0 时 accuracy 再高也
    # 证明不了判别力（实测：仅 handwritten 72 条 spec=0.000、kappa=-0.001）。
    # 负例只能从 gold.v2 的 generated/constructed 里取，且必须先剔同源大簇。
    v2_bad_info: dict = {}
    if args.include_v2_bad:
        v2_path = root / args.v2
        if not v2_path.is_file():
            print(f"缺 {v2_path}", file=sys.stderr)
            return 2
        v2_rows = [json.loads(x) for x in v2_path.read_text(encoding="utf-8").splitlines() if x.strip()]
        bads = [row for row in v2_rows if row.get("label") == "bad"]
        kept_bads, cluster_drops = cluster_drop(bads, args.max_cluster_share)

        good_grams: set[str] = set()
        for item in out:
            good_grams |= ngrams(item["text"])

        added = 0
        for row in kept_bads:
            text = str(row.get("text", ""))
            if ngrams(text) & good_grams:
                dropped.append({"id": row.get("id"), "reason": "8gram_conflict_with_good"})
                continue
            out.append(
                {
                    "id": row.get("id"),
                    "text": text,
                    "label": "bad",
                    "source": str(row.get("source") or "generated"),
                    "split": split_name,
                    "lineage": {
                        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                        "seed_id": row.get("id"),
                        "gen_model": str(row.get("source") or "generated"),
                        "gen_version": "gold.v2-2026-12-07",
                        "filter_verdicts": [
                            "source=gold.v2",
                            f"cluster_share<={args.max_cluster_share}",
                            "no_8gram_conflict_with_good",
                        ],
                    },
                }
            )
            added += 1
        v2_bad_info = {
            "candidates": len(bads),
            "kept": added,
            "dropped_clusters": cluster_drops,
        }

    target = eval_dir / args.out
    with target.open("w", encoding="utf-8") as f:
        for row in out:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    positives = sum(1 for row in out if row.get("label") == "good")
    report = {
        "frozen_at": "2026-12-07",
        "source": "eval/gold-graded.jsonl",
        "excluded_v3": "eval/gold.v3.jsonl (homogeneous, uncalibrated)",
        "kept": len(out),
        "positives": positives,
        "negatives": len(out) - positives,
        "dropped": dropped,
        "v2_bad": v2_bad_info,
        "note": "v3 的 0.9398 是同源构造集准确率，不可外推；本冻结集是最小可证伪基线，非标注完成态。"
        + ("" if args.include_v2_bad else " 未补负例时 n_neg=0，不能用来评估判别力。"),
    }
    report_path = eval_dir / args.report
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"kept={len(out)}（good {positives} / bad {len(out) - positives}）"
        f" dropped={len(dropped)} -> {target}"
    )
    if args.include_v2_bad:
        print(
            f"  v2 bad：候选 {v2_bad_info['candidates']}，"
            f"保留 {v2_bad_info['kept']}，剔除同源簇 "
            + "、".join(str(item["size"]) for item in v2_bad_info["dropped_clusters"])
        )
    for d in dropped:
        print(f"  drop {d['id']}: {d['reason']}")
    print("P0-1 仍需人工 300 条 + 100 偏好对（模板见 docs/ANNOTATION-TEMPLATE.md）——本冻结集非完整金标")
    return 0


if __name__ == "__main__":
    sys.exit(main())
