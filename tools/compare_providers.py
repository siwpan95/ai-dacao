#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""F4 灰度对比：同一批样本跑多个 provider，出对照表。

    python tools/compare_providers.py                      # 默认 rule,hanlp,ltp
    python tools/compare_providers.py --providers rule
    python tools/compare_providers.py --json

未安装的 provider **不报错退出**，而是标 `不可用` 并给出原因（含许可提示）——
灰度报告的价值恰在于「告诉你现在能用哪几个」。

四个指标：

| 指标 | 含义 |
|---|---|
| UNK 比例 | provider 没覆盖到的 L1 单元占比。越低越好，但要警惕「全猜 n」式的虚低 |
| split 次数 | 外部切分与 L1 不一致的次数。反映两个分词体系的错位程度 |
| 与 rule 一致率 | 该 provider 与规则版标签相同的比例。用来判断「换 provider 会带来多大变化」 |
| chunk 数 | 投影后由规则算出的短语块数量 |

退出码：0 至少一个 provider 可用，1 全部不可用，2 数据缺失。
"""
from __future__ import annotations

import argparse
import collections
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

from paixu.textpipe.provider import available_providers, get_provider, run_provider  # noqa: E402
from paixu.textpipe.segment import build_document, verify_spans  # noqa: E402


def load_texts() -> list[str]:
    texts: list[str] = []
    gold = ROOT / "eval" / "textpipe_gold.jsonl"
    if gold.is_file():
        for line in gold.read_text(encoding="utf-8").splitlines():
            if line.strip():
                texts.append(json.loads(line)["text"])
    edge = ROOT / "eval" / "textpipe_edge.jsonl"
    if edge.is_file():
        for line in edge.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            text = json.loads(line).get("text", "")
            if text and len(text) < 200:      # 超长单句只测健壮性，不进对比统计
                texts.append(text)
    return texts


def analyze_one(name: str, texts: list[str]) -> dict:
    provider = get_provider(name)
    info = provider.available()
    if not info.available:
        return {"provider": name, "available": False, "reason": info.reason,
                "license": info.license_note}

    labels = collections.Counter()
    total = unknown = splits = skipped = problems = 0
    per_text: list[list[str]] = []

    for text in texts:
        document = build_document(text)
        stats = run_provider(document, provider)
        splits += stats["splits"]
        skipped += stats["skipped"]
        problems += len(verify_spans(document))
        positions = [token.pos for clause in document.clauses() for token in clause.tokens]
        per_text.append(positions)
        for pos in positions:
            total += 1
            labels[pos] += 1
            if pos == "UNK":
                unknown += 1

    return {"provider": name, "available": True, "license": info.license_note, "tokens": total,
            "unk": unknown, "unk_rate": round(unknown / total, 4) if total else 0.0,
            "splits": splits, "skipped": skipped, "span_problems": problems,
            "labels": dict(labels.most_common(8)), "per_text": per_text}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--providers", default="rule,hanlp,stanza,ltp")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    texts = load_texts()
    if not texts:
        print("没有样本（eval/ 下的 gold / edge 都为空）", file=sys.stderr)
        return 2

    names = [item.strip() for item in args.providers.split(",") if item.strip()]
    results = [analyze_one(name, texts) for name in names]
    usable = [item for item in results if item["available"]]

    if len(usable) > 1:
        base = next((item for item in usable if item["provider"] == "rule"), usable[0])
        base_map = {index: positions for index, positions in enumerate(base["per_text"])}
        for item in usable:
            if item is base:
                item["agree_with_rule"] = 1.0
                continue
            same = total = 0
            for index, positions in enumerate(item["per_text"]):
                reference = base_map.get(index, [])
                for left, right in zip(positions, reference):
                    total += 1
                    same += 1 if left == right else 0
            item["agree_with_rule"] = round(same / total, 4) if total else 0.0

    if args.json:
        printable = [{k: v for k, v in item.items() if k != "per_text"} for item in results]
        print(json.dumps({"texts": len(texts), "providers": printable},
                         ensure_ascii=False, indent=1))
    else:
        print(f"样本 {len(texts)} 条")
        print(f"{'provider':<10}{'可用':>6}{'token':>8}{'UNK%':>8}{'split':>8}"
              f"{'skip':>6}{'与rule一致':>12}")
        for item in results:
            if not item["available"]:
                print(f"{item['provider']:<10}{'否':>6}   {item['reason'][:48]}")
                continue
            agree = f"{item.get('agree_with_rule', 0):.3f}" if "agree_with_rule" in item else "—"
            print(f"{item['provider']:<10}{'是':>6}{item['tokens']:>8}"
                  f"{item['unk_rate'] * 100:>7.1f}%{item['splits']:>8}"
                  f"{item['skipped']:>6}{agree:>12}")
        for item in results:
            if item["available"] and item["provider"] != "rule":
                note = item.get("license") or "未记录"
                print(f"\n{item['provider']} 的许可提示：{note}")
        print("\n标签分布（可用 provider）：")
        for item in usable:
            print(f"  {item['provider']}: {item['labels']}")
    return 0 if usable else 1


if __name__ == "__main__":
    raise SystemExit(main())
