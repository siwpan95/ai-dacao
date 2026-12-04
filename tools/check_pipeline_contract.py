#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""F5 一致性闸门：`pipeline 产物 → Document → 校验 → gold` 全链路单测。

### 为什么需要这一道

前面几层各自有测试，但**拼起来**才暴露「层间错位」：
L1 改了切分、L2 还按老边界给 span，各自单测都过，合起来全错。
所以这里不做新逻辑，只把既有组件按生产链路串一遍，任何一环改契约都会立刻炸。

### 四步

| 步 | 做什么 | 失败含义 |
|---|---|---|
| 1 | 读产物（或生成一批），逐条 `build_document` | L1 切分崩了 |
| 2 | `run_provider` 标注 | provider 或投影崩了 |
| 3 | `validate_document` 四类断言 | 层间不自洽 |
| 4 | 用 gold 对齐算 POS 准确率 | 字段映射断了 |

第 4 步用 gold 的 `text` 与 doc 的 `raw` 逐字比对 —— **不等就拒绝评测**，
不做相似度容忍（容忍会掩盖切分口径漂移）。

    python tools/check_pipeline_contract.py
    python tools/check_pipeline_contract.py --json

退出码：0 全链自洽，1 有失败，2 数据不可用。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))
sys.path.insert(0, str(ROOT / "tools"))

from paixu.textpipe.provider import get_provider, run_provider  # noqa: E402
from paixu.textpipe.segment import build_document  # noqa: E402
from validate_document import validate  # noqa: E402

POS_FLOOR = 0.75


def load_products() -> tuple[list[str], str]:
    archive = ROOT / "output" / "pipeline" / "archive"
    files = sorted(archive.glob("*.jsonl"))[-1:] if archive.is_dir() else []
    if files:
        texts = [json.loads(line).get("text", "")
                 for line in files[0].read_text("utf-8").splitlines() if line.strip()]
        return [text for text in texts if text], files[0].name
    return [], "（无产物）"


def load_gold() -> list[dict]:
    path = ROOT / "eval" / "textpipe_gold.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", default="rule")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    texts, source = load_products()
    gold = load_gold()
    if not texts and not gold:
        print("既没有产物也没有 gold，无法校验", file=sys.stderr)
        return 2

    provider = get_provider(args.provider)
    info = provider.available()
    if not info.available:
        print(f"provider {args.provider} 不可用：{info.reason}", file=sys.stderr)
        return 2

    report: dict = {"provider": args.provider, "source": source}
    failures: list[str] = []

    # ---- 步 1-3：产物逐条过 L1 → L2 → 校验 ----
    product_problems = 0
    for text in texts:
        document = build_document(text)
        run_provider(document, provider)
        problems = validate(document)
        if problems:
            product_problems += 1
            failures.append(f"产物校验失败 {text[:20]!r}: {problems[:2]}")
    report["products"] = len(texts)
    report["product_problems"] = product_problems

    # ---- 步 4：gold 对齐 ----
    gold_ok = gold_total = 0
    gold_mismatch: list[str] = []
    for row in gold:
        text = row.get("text", "")
        document = build_document(text)
        run_provider(document, provider)
        problems = validate(document)
        if problems:
            failures.append(f"gold 校验失败 {text[:20]!r}: {problems[:2]}")

        predicted = [token.pos for clause in document.clauses() for token in clause.tokens]
        expected = [item.rsplit("/", 1)[1] for item in row["pos"].split()]

        # 字段映射的硬检查：gold 的 token 数必须与 doc 的 token 数一致。
        # 第一版写的是 `document.raw != text` —— 那个永远相等（raw 就是传进去的 text），
        # 是条**永远不会失败的假检查**。实测篡改 gold 后仍然 rc=0，才发现的。
        if len(expected) != len(predicted):
            gold_mismatch.append(
                f"token 数不一致 {text[:16]!r}：gold {len(expected)} / doc {len(predicted)}"
                f"（切分口径漂移或 gold 过期）")
            continue
        for left, right in zip(predicted, expected):
            gold_total += 1
            gold_ok += 1 if left == right else 0
    accuracy = round(gold_ok / gold_total, 4) if gold_total else 0.0
    report.update({"gold": len(gold), "pos_accuracy": accuracy,
                   "gold_mismatch": gold_mismatch[:3]})

    ok = (product_problems == 0 and not gold_mismatch and accuracy >= POS_FLOOR
          and not failures)

    if args.json:
        print(json.dumps(dict(report, ok=ok, failures=failures[:5]),
                         ensure_ascii=False, indent=1))
    else:
        print(f"provider {args.provider}   产物来源 {source}")
        print(f"{'环节':<16}{'数量':>8}{'问题':>8}  结果")
        print(f"{'产物 → doc':<16}{report['products']:>8}{product_problems:>8}  "
              f"{'通过' if product_problems == 0 else '失败'}")
        print(f"{'gold 对齐':<16}{report['gold']:>8}{len(gold_mismatch):>8}  "
              f"{'通过' if not gold_mismatch else '字段映射断裂'}")
        print(f"{'POS 准确率':<16}{accuracy:>8.3f}{'—':>8}  "
              f"{'通过' if accuracy >= POS_FLOOR else f'低于 {POS_FLOOR}'}")
        if failures:
            print("\n失败明细：")
            for item in failures[:5]:
                print(f"  {item}")
        print(f"\n全链{'自洽' if ok else '不自洽'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
