#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 125 条 gold.v2 校准质量判官：看「同源金标虚高」在 peasy 侧会不会重现。

背景（ai-dacao `docs/archive/eval-gold/README.md`）：
  32 条金标 accuracy 0.9062，换 125 条 v2 掉到 0.672（generated 类仅 8.1%）。
  53 条 bad 里 37 条共享同一尾句，多样性被高估。

本脚本做三件事：
1. 用 `QualityService` 对 125 条逐条分类，算 accuracy / sensitivity / specificity；
2. 用 8-gram 同源簇剔掉最大簇，看指标怎么变——如果剔除后反而升高，
   说明原指标被「同一模板换皮」拖累；如果降低，说明剔除的簇本来就是有效样本；
3. 用 `CalibratedJudge` 做 Rogan-Gladen 校正，给出真实患病率估计。

    python tools/calibrate_gold_v2.py --peasy-src ../peasy-ai/src
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]


def grams(text: str, n: int = 8) -> set:
    s = "".join(str(text).split()).lower()
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def clusters_of(texts: list, n: int = 8) -> list:
    parent = list(range(len(texts)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    owner: dict = {}
    for index, text in enumerate(texts):
        for gram in grams(text, n):
            if gram in owner:
                a, b = find(owner[gram]), find(index)
                if a != b:
                    parent[b] = a
            else:
                owner[gram] = index

    buckets: dict = {}
    for index in range(len(texts)):
        buckets.setdefault(find(index), []).append(index)
    return list(buckets.values())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--peasy-src", default="../peasy-ai/src")
    parser.add_argument("--model-dir", default="output/models/peasy")
    parser.add_argument("--data", default="docs/archive/eval-gold/gold.v2.jsonl")
    args = parser.parse_args()

    peasy_src = (ROOT / args.peasy_src).resolve()
    sys.path.insert(0, str(peasy_src))

    from easy_ai.evaluation.dataset import EvalCase
    from easy_ai.evaluation.judge import CalibratedJudge, Judge, JudgeVerdict
    from easy_ai.quality import QualityService

    data_path = (ROOT / args.data).resolve()
    rows = [json.loads(line) for line in data_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    print(f"数据：{data_path.name}（{len(rows)} 条）")
    print(f"标签：{dict(Counter(row['label'] for row in rows))}")

    service = QualityService(model_dir=str((ROOT / args.model_dir).resolve()))
    if not service.available:
        print("模型不可用：检查 --model-dir", file=sys.stderr)
        return 2
    print(f"模型：{service.manifest().get('model_version')}")

    class QualityJudge(Judge):
        name = "quality-model"

        def judge(self, case, output: str) -> JudgeVerdict:
            result = service.classify(output)
            return JudgeVerdict(result["label"], result["confidence"], result.get("model_version", ""))

    judge = QualityJudge()
    calibrated = CalibratedJudge(judge)

    def evaluate(label: str, subset: list) -> dict:
        cases = [EvalCase(id=row["id"], input=row["text"][:40], expected="") for row in subset]
        outputs = [row["text"] for row in subset]
        human = [row["label"] for row in subset]
        stats = calibrated.calibrate(cases, outputs, human)
        correct = stats["tp"] + stats["tn"]
        accuracy = round(correct / stats["n"], 4)
        print(
            f"{label:<22} n={stats['n']:<4} acc={accuracy:<7.4f} "
            f"sens={stats['sensitivity']:<6.3f} spec={stats['specificity']:<6.3f} "
            f"kappa={stats['cohen_kappa']:<7.3f} 校正={stats['rogan_gladen_corrected']}"
        )
        return {"group": label, "accuracy": accuracy, **stats}

    print()
    print(f"三组对照（判官 = 本机质量模型；金标 = {data_path.name}）")
    print("-" * 96)
    results = [evaluate(f"全量 {len(rows)}", rows)]

    clusters = sorted(clusters_of([row["text"] for row in rows]), key=len, reverse=True)
    biggest = set(clusters[0])
    kept = [row for index, row in enumerate(rows) if index not in biggest]
    print(f"（最大同源簇 {len(biggest)} 条，剔除后剩 {len(kept)} 条）")
    results.append(evaluate("剔除最大簇", kept))

    handwritten = [row for row in rows if row.get("source") == "handwritten"]
    results.append(evaluate("仅 handwritten", handwritten))

    print()
    # README 的 0.672 只对 gold.v2 这份快照成立；换成别的数据集比是错的。
    if data_path.name == "gold.v2.jsonl":
        readme = 0.672
        actual = results[0]["accuracy"]
        delta = round(actual - readme, 4)
        print("与 ai-dacao README 的对照：")
        print("  README 记录（125 条 v2）：0.672")
        print(f"  本次复跑（同一份快照）：{actual:.4f}（差 {delta:+.4f}）")
        if abs(delta) > 0.03:
            print("  → 差异超过 3 个百分点：检查模型版本、分词器或标签口径是否一致")
        else:
            print("  → 与记录一致，0.672 的坑在 peasy 侧可复现")
    else:
        print(f"（{data_path.name} 不是 gold.v2 快照，跳过 0.672 对照——不同数据集之间没有可比性）")

    print()
    print("判定：")
    print("  - CalibratedJudge 的 passed 需要 n>=300，本批 125 条永远为 false，这是设计，不是缺陷")
    print("  - 看 corrected：它估计「去掉判官误差后的真实 bad 比例」，与 observed 差得越多说明判官偏得越厉害")

    # 输出名跟随数据源，避免换数据集跑时把上一份结果覆盖掉。
    stem = data_path.stem.replace(".", "-").upper()
    out = ROOT / "docs" / f"CALIBRATION-{stem}-2026-12-07.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n结果已写入：{out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
