#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证 textpipe 的 L0 口径与 `通用润色包/tools/count.py` 完全一致。

为什么必须对拍：口径的价值在「唯一」。我新写一套统计，如果与既有标准差一个字，
就会变成「两套数字都有人说对」——这正是要消灭的状况。

    python tools/test_normalize_parity.py
    python tools/test_normalize_parity.py --files 20

退出码：0 全部一致，1 有差异，2 依赖缺失。
"""
from __future__ import annotations

import argparse
import importlib.util
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))
sys.path.insert(0, str(ROOT / "tools"))

COUNT_PY = ROOT / "packages" / "write" / "通用润色包" / "tools" / "count.py"

# 句切分的边界用例：这些是「按标点裸切会切错」的地方
SEGMENT_CASES = [
    ("他推开门。」", ["他推开门。」"]),
    ("「走。」他说。", ["「走。」", "他说。"]),
    ("好……", ["好……"]),
    ("真的吗？！", ["真的吗？！"]),
    ("甲。乙！丙？", ["甲。", "乙！", "丙？"]),
    ("他读了《第 25 章》这本书。", ["他读了《第 25 章》这本书。"]),
]


def load_count():
    if not COUNT_PY.is_file():
        return None
    spec = importlib.util.spec_from_file_location("_write_count", COUNT_PY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--files", type=int, default=10, help="抽多少个真实文件对拍")
    args = parser.parse_args()

    from paixu.textpipe import measure, split_sentences

    count = load_count()
    if count is None:
        print(f"找不到 {COUNT_PY}，无法对拍", file=sys.stderr)
        return 2

    files = sorted(p for p in (ROOT / "packages" / "write").rglob("*.md")
                   if "正文" in p.parts)[:args.files]
    if not files:
        print("没有正文文件可对拍", file=sys.stderr)
        return 2

    print(f"对拍 {len(files)} 个文件（measure vs count.stats）")
    print(f"{'文件':<34}{'字段':>8}  count    ours   一致")
    mismatches = 0
    for path in files:
        text = path.read_text("utf-8-sig", errors="ignore")
        theirs = count.stats(str(path), 0)
        ours = measure(text)
        for field in ("han", "paren", "quote_l", "quote_r", "half", "cont", "paras", "titles"):
            same = theirs[field] == ours[field]
            if not same:
                mismatches += 1
                print(f"{path.name[:32]:<34}{field:>8}  {theirs[field]:>6}  {ours[field]:>6}  DIFF")
    if mismatches == 0:
        print("  全部一致（8 字段 × 每文件）")

    print("\n句切分用例：")
    failed = 0
    for text, expected in SEGMENT_CASES:
        got = split_sentences(text)
        ok = got == expected
        failed += 0 if ok else 1
        mark = "OK  " if ok else "FAIL"
        print(f"  {mark} {text!r}")
        if not ok:
            print(f"       期望 {expected}")
            print(f"       实际 {got}")

    print(f"\n对拍差异 {mismatches} 处，切分失败 {failed} 条")
    return 0 if mismatches == 0 and failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
