#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量生成「生成器真实输出」负样本，用于补 quality 模型的最大缺口。

### 为什么只做这一类

金标 v2 的错分诊断显示：`generated`（生成器真实输出）识别率只有 **8.1%**，
而 `handwritten` 94.4%、`constructed` 81.2%。模型把生成器输出几乎全判成人写。

训练侧之前补的 160 条是 `build_quality_aug.py` **人工构造**的 8 类退化，
那不是生产里真会遇到的东西。生产里遇到的是本脚本产出的这种东西：

    群里那个机器人困吗？把复盘会开成了分锅会就对了。

结构完整、有场景、读起来像人写，但信息量为零。这类样本只能从生成器里捞。

    python tools/build_quality_gen_negatives.py --count 300
    python tools/build_quality_gen_negatives.py --count 300 --merge   # 合并进 train_aug

输出 `data/quality/gen_negatives.jsonl`（label=bad, source=generated_seed）。
`--merge` 会与 `data/quality/train_aug.jsonl` 合并写出 `train_gen.jsonl`，
不覆盖 `train_aug.jsonl`（那是远端已入库的基线，改了无法追溯）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from build_gold_candidates import MAX_LEN, MIN_LEN, acceptable  # noqa: E402

OUT = ROOT / "data" / "quality" / "gen_negatives.jsonl"
PAIXU = ROOT / "packages" / "paixu"
PY = sys.executable


def generate(seed: int) -> str:
    result = subprocess.run(
        [PY, "-m", "paixu.textgen", "-n", "1", "--seed", str(seed), "--unique"],
        cwd=str(PAIXU), capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        return ""
    lines = [l for l in (result.stdout or "").splitlines() if l.strip()]
    return lines[-1].strip() if lines else ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=300, help="尝试的种子数")
    parser.add_argument("--start", type=int, default=1000, help="起始种子（避开金标已用的 1-40）")
    parser.add_argument("--merge", action="store_true")
    args = parser.parse_args()

    rows: list[dict] = []
    seen: set[str] = set()
    skipped_len = skipped_dup = failed = 0

    for seed in range(args.start, args.start + args.count):
        text = generate(seed)
        if not text:
            failed += 1
            continue
        if not (MIN_LEN <= len(text) <= MAX_LEN) or not acceptable(text):
            skipped_len += 1
            continue
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if digest in seen:
            skipped_dup += 1
            continue
        seen.add(digest)
        rows.append({"text": text, "label": "bad", "source": "generated_seed",
                     "seed": seed, "sha256": digest})

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"种子 {args.start}–{args.start + args.count - 1}："
          f"成 {len(rows)} 条，长度/格式不合 {skipped_len}，重复 {skipped_dup}，生成失败 {failed}")
    print(f"→ {OUT}")
    if rows:
        print(f"样本：{rows[0]['text'][:60]}")
        print(f"      {rows[-1]['text'][:60]}")

    if args.merge:
        base = ROOT / "data" / "quality" / "train_aug.jsonl"
        target = ROOT / "data" / "quality" / "train_gen.jsonl"
        base_rows = [json.loads(l) for l in base.read_text(encoding="utf-8").splitlines() if l.strip()]
        merged = base_rows + rows
        with target.open("w", encoding="utf-8", newline="\n") as handle:
            for row in merged:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"\n合并：{len(base_rows)}（train_aug）+ {len(rows)}（gen）= {len(merged)} → {target}")

        # 断言：新增样本与金标零重叠（否则等于把测试集喂进训练）
        gold = [json.loads(l) for l in (ROOT / "eval" / "gold.jsonl").read_text(
            encoding="utf-8").splitlines() if l.strip()]
        gold_texts = {r["text"].strip() for r in gold}
        overlap = [r for r in rows if r["text"].strip() in gold_texts]
        print(f"与 gold.jsonl 重叠 {len(overlap)} 条（必须为 0）")
        if overlap:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
