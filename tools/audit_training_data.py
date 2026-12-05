"""训练数据只读审计：lineage / 多样性 / 长度 / 污染 四张体检表。

背景（docs/AI-DACAO-NORTH-STAR.md §四）：本仓要走「种子 → 生成 → 过滤 → 混合」的
数据飞轮，但现有 jsonl **没有 lineage**（不知道某条来自哪本书哪一章、哪版生成器、
过了哪条过滤判据）。没有 lineage 就无法调试「模型为什么学坏了」。

本脚本**只读**，不改任何数据。它回答四个问题：
  1. 这些数据从哪来？（source 分布 + 缺哪些 lineage 字段）
  2. 有多少重复？（精确 sha256 + 近似 8-gram）
  3. 长度分布是否匹配目标推理长度？
  4. 训练集与冻结 eval 集有没有污染（重叠会让分数失真）？

用法：
    python tools/audit_training_data.py
    python tools/audit_training_data.py --json
    python tools/audit_training_data.py --report docs/TRAINING-DATA-AUDIT.json
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import re
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TRAIN_FILES = [
    "data/train.jsonl",
    "data/quality/train_gen.jsonl",
    "data/quality/train_aug.jsonl",
]
EVAL_FILES = [
    "eval/gold.jsonl",
    "eval/gold.v3.jsonl",
]
REQUIRED_LINEAGE = ("seed_id", "gen_version", "filter_verdict")
NGRAM = 8

# 脏文本特征（2026-12-05 实测）：`source=machine` 的样本把整个 JSON 对象
# 序列化进了 text 字段，形如 `{收尾}", "text": "..."` 或 `", "slots": {"主角": ...`。
# 这类样本占训练集 24%，模型会学到 JSON 残渣当语言 —— 比 lineage 缺失更紧急。
DIRTY = re.compile(r'("\s*text\s*"\s*:|"slots"\s*:|\{\s*"|\A\s*\{)')


def load(path: str) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def quantiles(values: list[int]) -> dict:
    if not values:
        return {}
    s = sorted(values)
    def q(p: float) -> int:
        return s[min(len(s) - 1, int(len(s) * p))]
    return {"min": s[0], "p25": q(.25), "median": q(.5), "p75": q(.75),
            "p90": q(.90), "max": s[-1], "mean": round(statistics.mean(s), 1)}


def gram_set(texts: list[str], n: int = NGRAM) -> set[int]:
    out = set()
    for t in texts:
        s = "".join(t.split())
        for i in range(max(0, len(s) - n + 1)):
            out.add(hash(s[i:i + n]) & 0xFFFFFFFFFFFFFFFF)
    return out


def overlap_ratio(texts: list[str], reference: set[int], n: int = NGRAM) -> float:
    """有多少比例的样本，其任一 n-gram 出现在 reference 里。"""
    if not texts:
        return 0.0
    hit = 0
    for t in texts:
        s = "".join(t.split())
        if len(s) < n:
            continue
        if any((hash(s[i:i + n]) & 0xFFFFFFFFFFFFFFFF) in reference
               for i in range(len(s) - n + 1)):
            hit += 1
    return round(hit / len(texts), 4)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    report: dict = {"files": {}, "lineage": {}, "contamination": {}}

    all_train_texts: list[str] = []
    all_train_hashes: collections.Counter = collections.Counter()

    for rel in TRAIN_FILES:
        path = os.path.join(ROOT, rel)
        if not os.path.isfile(path):
            report["files"][rel] = {"exists": False}
            continue
        rows = load(path)
        texts = [r.get("text", "") for r in rows]
        hashes = [r.get("sha256") or hashlib.sha256(t.encode()).hexdigest()[:16] for r, t in zip(rows, texts)]
        all_train_texts.extend(texts)
        all_train_hashes.update(hashes)
        lens = [len(t) for t in texts]
        report["files"][rel] = {
            "exists": True,
            "rows": len(rows),
            "labels": dict(collections.Counter(r.get("label") for r in rows)),
            "sources": dict(collections.Counter(r.get("source") for r in rows).most_common(8)),
            "splits": dict(collections.Counter(r.get("split") for r in rows)),
            "length": quantiles(lens),
            "exact_dup_rows": len(hashes) - len(set(hashes)),
            "dirty_json_rows": sum(1 for x in texts if DIRTY.search(x)),
            "dirty_by_source": dict(collections.Counter(
                r.get("source") for r in rows if DIRTY.search(r.get("text", "")))),
            "missing_lineage": [k for k in REQUIRED_LINEAGE if not any(k in r for r in rows)],
        }

    # 全局：跨文件精确重复
    dup_total = sum(v - 1 for v in all_train_hashes.values() if v > 1)
    report["lineage"] = {
        "required_fields": list(REQUIRED_LINEAGE),
        "present_in_any_file": {
            k: any(k in r for rel in TRAIN_FILES if os.path.isfile(os.path.join(ROOT, rel))
                   for r in load(os.path.join(ROOT, rel))[:50])
            for k in REQUIRED_LINEAGE
        },
        "note": "缺 lineage 时无法回溯「哪本书哪一章 → 哪版生成器 → 过了哪条过滤」",
        "scope": "本表只覆盖质量模型数据集（data/*.jsonl，schema = text/label/source/sha256）。"
                 "**SFT 数据集是另一套 schema，lineage 已完整**："
                 "source.doc_id（书+卷+章）+ source.span（字符偏移）+ "
                 "provenance.pipeline_commit（生成器版本）+ provider，见 output/sft/*.jsonl。",
    }
    report["diversity"] = {
        "total_rows": len(all_train_texts),
        "unique_exact": len(all_train_hashes),
        "cross_file_dup_rows": dup_total,
        "dup_ratio": round(dup_total / max(1, len(all_train_texts)), 4),
    }

    # 污染：训练集 vs 冻结 eval 集
    eval_texts: list[str] = []
    eval_detail = {}
    for rel in EVAL_FILES:
        path = os.path.join(ROOT, rel)
        if os.path.isfile(path):
            t = [r.get("text", "") for r in load(path)]
            eval_detail[rel] = len(t)
            eval_texts.extend(t)
    if eval_texts:
        ev_grams = gram_set(eval_texts)
        report["contamination"] = {
            "eval_rows": len(eval_texts),
            "eval_files": eval_detail,
            "train_samples_touching_eval_ngram": overlap_ratio(all_train_texts, ev_grams),
            "note": "比例 >0 说明训练与 eval 有重叠，分数会偏乐观；冻结 eval 应零重叠",
        }
    else:
        report["contamination"] = {"eval_rows": 0, "note": "没找到 eval 文件"}

    if args.report:
        out = os.path.join(ROOT, args.report)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"报告已写入 {out}", file=sys.stderr)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    # 人读摘要
    print("训练数据审计（只读）")
    print("=" * 60)
    for rel, info in report["files"].items():
        if not info.get("exists"):
            print(f"{rel}: 不存在")
            continue
        ln = info["length"]
        print(f"{rel}")
        print(f"  {info['rows']} 条 · label {info['labels']} · 精确重复 {info['exact_dup_rows']}")
        print(f"  长度 中位 {ln['median']} / p90 {ln['p90']} / max {ln['max']}")
        print(f"  来源 {list(info['sources'].items())[:4]}")
        if info.get("dirty_json_rows"):
            print(f"  ❌ 脏文本（JSON 残渣）{info['dirty_json_rows']} 条：{info['dirty_by_source']}")
        if info["missing_lineage"]:
            print(f"  ❌ 缺 lineage：{info['missing_lineage']}")
    d = report["diversity"]
    print(f"\n多样性：{d['total_rows']} 行 / {d['unique_exact']} 唯一 / 跨文件重复 {d['cross_file_dup_rows']}（{d['dup_ratio']:.1%}）")
    c = report["contamination"]
    print(f"污染：eval {c.get('eval_rows', 0)} 条 · 训练样本触碰 eval n-gram 比例 {c.get('train_samples_touching_eval_ngram', '—')}")
    print("\n结论：本表覆盖的是**质量模型数据集**——它无 lineage（只有 source 大类）。")
    print("      **SFT 数据集不需要补**：已有 source.doc_id（书+卷+章）/ span / pipeline_commit。")
    print("      质量样本若要可回溯，建议补 doc_id + span（来自 write 的哪一章哪一句）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
