#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地模型缓存台账（复用 peasy-ai 的发现模块，不重写扫描逻辑）。

    python tools/model_cache.py --peasy-src ../peasy-ai/src        # 人读表格
    python tools/model_cache.py --peasy-src ../peasy-ai/src --json # JSON 台账
    python tools/model_cache.py --peasy-src ../peasy-ai/src --ready-only --repo qwen/Qwen2.5-0.5B

只读：不下载、不改权重、不改 data/ledger.json。探测根走 HF_HOME /
MODELSCOPE_CACHE（或 ~/.cache 标准位置），脚本不写盘符。

来源口径只写 HF / ModelScope 二选一；带 `*.incomplete` 的快照 ready=false。
导出 JSON 里每条带 `tokenizer` 字段：causal_lm 快照里 tokenizer.json 的相对路径
（若存在），可直接喂给 AI_DACAO_TOKENIZER。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_cache_module(peasy_src: str):
    src = Path(peasy_src).expanduser().resolve()
    if not (src / "easy_ai" / "models" / "cache.py").is_file():
        print(
            f"找不到 easy_ai.models.cache：{src}\n"
            "用 --peasy-src 指向 peasy-ai 的 src，或设 PEASY_SRC 环境变量。",
            file=sys.stderr,
        )
        raise SystemExit(2)
    sys.path.insert(0, str(src))
    from easy_ai.models import cache  # noqa: E402

    return cache


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--peasy-src", default=os.environ.get("PEASY_SRC") or str(ROOT.parent / "peasy-ai" / "src"),
        help="peasy-ai 的 src 目录（默认同级仓或 PEASY_SRC）",
    )
    parser.add_argument("--json", action="store_true", help="输出 JSON 台账")
    parser.add_argument("--ready-only", action="store_true", help="只列就绪快照")
    parser.add_argument("--repo", default=None, help="只看指定 repo id（大小写不敏感）")
    parser.add_argument("--tokenizer", action="store_true", help="JSON 每条附 tokenizer 相对路径")
    args = parser.parse_args()

    cache = load_cache_module(args.peasy_src)
    rows = cache.discover()
    if args.repo:
        rows = [r for r in rows if r.repo.lower() == args.repo.lower()]
    if args.ready_only:
        rows = [r for r in rows if r.ready]

    if args.json:
        payload = []
        for row in rows:
            item = row.to_dict()
            if args.tokenizer and row.kind == "causal_lm":
                tokenizer = Path(row.path) / "tokenizer.json"
                item["tokenizer"] = str(tokenizer) if tokenizer.is_file() else None
            payload.append(item)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"{'来源':11} {'repo':38} {'快照':12} {'类型':12} {'就绪':4} 体积")
    for row in rows:
        print(
            f"{row.source:11} {row.repo[:38]:38} {row.snapshot[:12]:12} "
            f"{row.kind:12} {'yes' if row.ready else 'NO':4} {row.size_bytes / 1048576:.0f}MB"
        )
        if row.incomplete:
            print(f"    ! {len(row.incomplete)} 个 .incomplete 残留")
    if not rows:
        print(f"(空；探测根={[str(p) for _, p in cache.default_roots()]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
