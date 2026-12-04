#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨仓 tokenizer 一致性：同一份词表、同一段文本，两边必须给出同一串 id。

为什么需要它：ai-dacao 的 lexer 在 `paixu.textgen.tokenizer`，peasy 的 lexer 在
`easy_ai.quality.tokenizer.HFTokenizer`，两份独立实现。它们**必然**会漂移
（一次正则改动、一次 rank 语义调整就够），而漂移的后果是「训练用一套 id、
推理用另一套」，指标看起来正常但毫无意义。

所以把「一致」做成可执行的检查，而不是文档里的一句承诺：

    python tools/tokenizer_parity.py                    # 用 output/ 下的词表
    python tools/tokenizer_parity.py --vocab <path>
    python tools/tokenizer_parity.py --json

退出码：0 完全一致，1 有差异（打印首个分歧位置），2 词表或依赖不可用。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

CASES = [
    "",
    "春天来了，院子里的玉兰开得很安静。",
    "他闭着眼睛也写得出，看完用手指在那行字上按了一下。",
    "「你听见没有？」她问，声音压得很低——低到几乎听不见。",
    "The quick brown fox jumps over 13 lazy dogs.",
    "GPT-2 的 BPE 把 256 个字节映射成可见字符，所以中文也能逐字节切。",
    "2026 年 12 月 5 日 05:20，pipeline 跑完 12 个 stage。",
    "　　全角空格开头的一句话，末尾是全角句号。",
    "混合：markdown **加粗**、`code`、[链接](https://example.com)。",
    "换行\n分段\r\n都试一遍\t制表符也算。",
]


def load_paixu(path: pathlib.Path):
    from paixu.textgen.tokenizer import Tokenizer

    return Tokenizer(str(path))


def load_peasy(path: pathlib.Path):
    from easy_ai.quality.tokenizer import HFTokenizer

    return HFTokenizer.load(str(path))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--vocab", default=str(ROOT / "output" / "tokenizer" / "qwen2-1.5b-tokenizer.json"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    vocab = pathlib.Path(args.vocab)
    if not vocab.is_file():
        print(f"词表不存在：{vocab}\n先跑 python tools/fetch_tokenizer.py", file=sys.stderr)
        return 2

    try:
        left = load_paixu(vocab)
    except Exception as exc:  # noqa: BLE001
        print(f"加载 paixu tokenizer 失败：{type(exc).__name__} {exc}", file=sys.stderr)
        return 2
    try:
        right = load_peasy(vocab)
    except Exception as exc:  # noqa: BLE001
        print(f"加载 peasy HFTokenizer 失败：{type(exc).__name__} {exc}", file=sys.stderr)
        return 2

    rows, failed = [], 0
    for text in CASES:
        a, b = left.encode(text), right.encode(text)
        same = a == b
        first_diff = None
        if not same:
            failed += 1
            for index in range(min(len(a), len(b))):
                if a[index] != b[index]:
                    first_diff = index
                    break
            if first_diff is None:
                first_diff = min(len(a), len(b))
        rows.append({
            "text": text[:30],
            "chars": len(text),
            "paixu": len(a),
            "peasy": len(b),
            "same": same,
            "first_diff": first_diff,
        })

    if args.json:
        print(json.dumps({"vocab": str(vocab), "cases": rows, "failed": failed},
                         ensure_ascii=False, indent=1))
    else:
        print(f"词表 {vocab}")
        print(f"{'字数':>4}{'paixu':>7}{'peasy':>7}  一致  文本")
        for row in rows:
            mark = "OK  " if row["same"] else f"diff@{row['first_diff']}"
            print(f"{row['chars']:>4}{row['paixu']:>7}{row['peasy']:>7}  {mark:<6}{row['text']}")
        print(f"\n{len(CASES)} 条用例，{failed} 条不一致")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
