#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""F4 投影算法的自测：用**假 provider** 验证边界裁决，不依赖 hanlp。

为什么必须能脱离外部库测试：投影层是 F4 里唯一有判断逻辑的地方
（provider 只是转发模型输出）。没装 hanlp 就测不了它，等于把最关键的一段
留到「以后有人装了再说」。

    python tools/test_provider_projection.py
    python tools/test_provider_projection.py --json

退出码：0 全过，1 有失败。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

from paixu.textpipe.provider import L2Provider, ProviderInfo, run_provider  # noqa: E402
from paixu.textpipe.segment import build_document, verify_spans  # noqa: E402


class FakeProvider(L2Provider):
    """把预设的切分结果原样吐出，模拟「模型分词与 L1 不同」。"""

    name = "fake"

    def __init__(self, table: dict[str, list[tuple[str, str]]]) -> None:
        self.table = table

    def available(self) -> ProviderInfo:
        return ProviderInfo(name=self.name, available=True)

    def analyze(self, text: str) -> list[tuple[str, str]]:
        return self.table.get(text, [])


CASES = [
    {
        "id": "same_split",
        "text": "他把册子放在案上。",
        "table": {"他把册子放在案上。": [("他", "r"), ("把", "p"), ("册", "q"),
                                        ("子", "n"), ("放", "v"), ("在", "p"),
                                        ("案", "n"), ("上", "n"), ("。", "w")]},
        "expect_pos": ["r", "p", "q", "n", "v", "p", "n", "n", "w"],
        "expect_splits": 0,
        "expect_skipped": 0,
        "note": "模型切分与 L1 一致：逐字对齐，无 split",
    },
    {
        "id": "coarse_split",
        "text": "他推开门。",
        "table": {"他推开门。": [("他", "r"), ("推开", "v"), ("门", "n"), ("。", "w")]},
        "expect_pos": ["r", "v", "v", "n", "w"],
        "expect_splits": 2,
        "expect_skipped": 0,
        "note": "模型把「推开」当一个词：L1 的「推」「开」各取 v，各标 split",
    },
    {
        "id": "shifted_split",
        "text": "他推开门。",
        "table": {"他推开门。": [("他", "r"), ("推", "v"), ("开门", "v"), ("。", "w")]},
        "expect_pos": ["r", "v", "v", "v", "w"],
        "expect_splits": 2,
        "expect_skipped": 0,
        "note": "模型切成「推/开门」：跨边界的两字都得 v，边界仍以 L1 为准",
    },
    {
        "id": "partial_cover",
        "text": "他推开门。",
        # 只覆盖前三个字，「门」「。」留给投影层标 UNK
        "table": {"他推开门。": [("他", "r"), ("推", "v"), ("开", "v")]},
        "expect_pos": ["r", "v", "v", "UNK", "UNK"],
        "expect_splits": 0,
        "expect_skipped": 0,
        "note": "未覆盖的 token 必须标 UNK —— 不猜",
    },
    {
        "id": "missing_fragment",
        "text": "他推开门。",
        "table": {"他推开门。": [("他", "r"), ("不存在", "v"), ("推", "v"),
                                 ("开", "v"), ("门", "n"), ("。", "w")]},
        "expect_pos": ["r", "v", "v", "n", "w"],
        "expect_splits": 0,
        "expect_skipped": 1,
        "note": "模型吐出原文里没有的片段：跳过并计数，不污染对齐",
    },
]


def run_case(case: dict) -> dict:
    document = build_document(case["text"])
    provider = FakeProvider(case["table"])
    stats = run_provider(document, provider)
    positions = [token.pos for clause in document.clauses() for token in clause.tokens]
    problems = []
    if positions != case["expect_pos"]:
        problems.append(f"pos 期望 {case['expect_pos']} 实际 {positions}")
    if stats["splits"] != case["expect_splits"]:
        problems.append(f"splits 期望 {case['expect_splits']} 实际 {stats['splits']}")
    if stats["skipped"] != case["expect_skipped"]:
        problems.append(f"skipped 期望 {case['expect_skipped']} 实际 {stats['skipped']}")
    problems.extend(verify_spans(document))
    return {"id": case["id"], "ok": not problems, "problems": problems,
            "pos": positions, "splits": stats["splits"], "skipped": stats["skipped"]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    results = [run_case(case) for case in CASES]
    failed = [item for item in results if not item["ok"]]

    if args.json:
        print(json.dumps({"cases": len(CASES), "failed": len(failed), "results": results},
                         ensure_ascii=False, indent=1))
    else:
        print(f"投影用例 {len(CASES)} 条")
        for case, result in zip(CASES, results):
            mark = "OK  " if result["ok"] else "FAIL"
            print(f"  {mark} {result['id']:<14} split {result['splits']} "
                  f"skip {result['skipped']}  {case['note']}")
            if not result["ok"]:
                for problem in result["problems"]:
                    print(f"       {problem}")
        print(f"\n{len(CASES) - len(failed)} 通过 / {len(failed)} 失败")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
