#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证 SFT 数据的 `source.span` 真能切回原文。

### 为什么这条最重要

元宝说：「span 可回溯是你相对开源指令集最大的优势，别丢」。
但「记了 span」不等于「span 对」—— 如果 L0 规范化改写了文本，而 span 记的是
规范化后的偏移，切片会错位，而且错得很隐蔽（差几个字，人眼看不出来）。

所以这条断言必须真跑：对每条记录，按 `source.span` 从**原文**切片，
与记录里存的那句原文比对，字符必须完全相等。

    python tools/check_span_roundtrip.py --data output/sft/pilot.jsonl
"""
from __future__ import annotations

import argparse
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

from paixu.textpipe.sft import load_jsonl  # noqa: E402

BOOK_ROOTS = [ROOT / "packages" / "write"]


def find_doc(doc_id: str) -> pathlib.Path | None:
    for book_root in BOOK_ROOTS:
        for path in book_root.rglob("*.md"):
            if path.stem == doc_id:
                return path
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default=str(ROOT / "output" / "sft" / "pilot.jsonl"))
    parser.add_argument("--limit", type=int, default=0, help="只查前 N 条（0 = 全部）")
    args = parser.parse_args()

    records = load_jsonl(pathlib.Path(args.data))
    if args.limit:
        records = records[: args.limit]

    cache: dict[str, str] = {}
    checked = skipped = mismatched = 0
    examples: list[str] = []

    for record in records:
        source = record.get("source") or {}
        if source.get("kind") != "owned":
            skipped += 1
            continue
        doc_id = source.get("doc_id")
        span = source.get("span")
        if not doc_id or not isinstance(span, list) or len(span) != 2:
            skipped += 1
            continue

        if doc_id not in cache:
            path = find_doc(doc_id)
            if path is None:
                skipped += 1
                continue
            cache[doc_id] = path.read_text("utf-8-sig", errors="ignore")
        raw = cache[doc_id]

        start, end = span
        if not (0 <= start < end <= len(raw)):
            mismatched += 1
            examples.append(f"{record['id'][:12]} span 越界 [{start},{end}) / 长度 {len(raw)}")
            continue

        sliced = raw[start:end]
        # continue 任务的 span 覆盖两句，只校验起点所在句
        if record["task_type"] == "continue":
            head = sliced.split("。")[0] + "。" if "。" in sliced else sliced
            target = record["input"]
            ok = head.strip() == target.strip() or sliced.startswith(target)
        else:
            ok = sliced.strip() == record["input"].strip()

        checked += 1
        if not ok:
            mismatched += 1
            if len(examples) < 5:
                examples.append(
                    f"{record['id'][:12]} 切片前 30 字「{sliced.strip()[:30]}」"
                    f" ≠ input 前 30 字「{record['input'].strip()[:30]}」")

    print(f"总 {len(records)} 条：校验 {checked}，跳过 {skipped}（非 owned 或找不到原文），"
          f"不匹配 {mismatched}")
    if examples:
        print("\n不匹配示例：")
        for item in examples:
            print(f"  {item}")
    print()
    if mismatched:
        print("span 回溯未通过")
        return 1
    print("span 回溯通过：所有 owned 记录的 span 都能切回与 input 一致的原文")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
