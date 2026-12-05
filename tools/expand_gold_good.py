#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扩金标的 good 侧：v2 的 72 条 → 200+，并排除资料型文本。

### 为什么只扩 good

v2 诊断（`docs/GEN-NEGATIVES-RESULT.md`）：
- generated 补完后 78.4%，handwritten 88.9%
- **但 handwritten 只有 72 条，8 条错误 = 11%，95% 置信区间约 ±7%**
- 不足以支撑「误杀率 ≤5%」这个放行条件

要让误杀率的估计站得住，good 侧至少 200 条。

### 为什么要排除资料型

`tools/analyze_books.py` 实测：战锤42（对话 0.0 / 句长 32.1）、奇门遁甲（0.0 / 96.5）
不是小说叙述，是设定与资料。把它们当「good 小说文本」会污染金标 ——
模型会学到「资料型 = 好」，与写作场景的需求相反。

排除规则用 genre 三档里的 `setting`：`dialogue < 0.02 且 句长 > 30`。

    python tools/expand_gold_good.py --per-book 20
    python tools/expand_gold_good.py --per-book 20 --eval
"""
from __future__ import annotations

import argparse
import collections
import json
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))

from build_gold_candidates import MAX_LEN, MIN_LEN, acceptable, sentences  # noqa: E402

V2 = ROOT / "eval" / "gold.v2.jsonl"
OUT = ROOT / "eval" / "gold.v3.jsonl"

# 资料型作品（analyze_books 实测 dialogue≈0 且句长>30），不进小说金标
SETTING_BOOKS = {"战锤42拔智齿", "二十一世纪奇门遁甲"}
# 目录名误判成「书」的容器，跳过
CONTAINER_NAMES = {"正文"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-book", type=int, default=20)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--eval", action="store_true")
    args = parser.parse_args()

    if not V2.is_file():
        print(f"缺少 {V2}", file=sys.stderr)
        return 2

    v2_rows = [json.loads(l) for l in V2.read_text(encoding="utf-8").splitlines() if l.strip()]
    bad_rows = [r for r in v2_rows if r["label"] == "bad"]
    print(f"沿用 v2 的 bad {len(bad_rows)} 条")

    pools: dict[str, list[str]] = collections.defaultdict(list)
    for path in (ROOT / "packages" / "write").rglob("*.md"):
        if "正文" not in path.parts:
            continue
        book = path.parent.parent.name or path.parent.name or path.stem
        if book in SETTING_BOOKS or book in CONTAINER_NAMES:
            continue
        found = sentences(path)
        if found:
            pools[book].extend(found)

    rng = random.Random(args.seed)
    good_rows: list[dict] = []
    per_book_actual: dict[str, int] = {}
    for book in sorted(pools):
        items = pools[book]
        rng.shuffle(items)
        picked = items[: args.per_book]
        per_book_actual[book] = len(picked)
        for text in picked:
            good_rows.append({"text": text, "label": "good",
                              "source": "handwritten", "book": book})
    rng.shuffle(good_rows)

    print(f"good 取样（每本上限 {args.per_book}）：")
    for book, count in sorted(per_book_actual.items(), key=lambda kv: -kv[1]):
        print(f"  {book[:26]:<28}{count:>4}")
    print(f"合计 good {len(good_rows)} 条 / bad {len(bad_rows)} 条 = {len(good_rows) + len(bad_rows)}")

    rows = good_rows + bad_rows
    rng.shuffle(rows)
    with OUT.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"→ {OUT}")

    # 与 v2 的 good 重叠检查（重叠说明取样没变，扩标无效）
    v2_good = {r["text"].strip() for r in v2_rows if r["label"] == "good"}
    v3_good = {r["text"].strip() for r in good_rows}
    overlap = v2_good & v3_good
    print(f"与 v2 good 重叠 {len(overlap)}/{len(v2_good)} 条"
          f"（重叠多说明随机种子没换，扩标等于原地踏步）")

    if args.eval:
        import subprocess

        for gold in (V2, OUT):
            result = subprocess.run(
                [sys.executable, "tools/eval_quality_gold.py", "--gold", str(gold), "--no-report"],
                cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace")
            line = [l for l in (result.stdout or "").splitlines() if l.startswith("{")]
            if line:
                data = json.loads(line[-1])
                print(f"{gold.name}: n={data['gold']} accuracy={data['accuracy']} "
                      f"precision_good={data['precision_good']} recall_good={data['recall_good']} "
                      f"ece={data['ece']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
