#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""三合一 Cordis 栈：write / paixu / peasy-ai / span。

    python stack/main.py            # 挂载并打印服务
    python stack/main.py --demo     # 跑一轮 write → paixu → span

Cordis 运行时来自 allin 的 vendor（CORDIS_SRC 可覆盖）。
"""
from __future__ import annotations

import argparse
import asyncio
import importlib
import os
import sys
import time
from pathlib import Path

from stack.paths import require_root

ROOT = require_root(Path(__file__))
# Cordis 运行时默认取仓内 vendor（2026-11 起仓已自带，不再依赖同级 allin）；
# 其他布局用 CORDIS_SRC 覆盖。
_local = ROOT / "vendor" / "cordis" / "src"
_sibling = ROOT.parent / "allin" / "vendor" / "cordis" / "src"
CORDIS_SRC = Path(os.environ.get("CORDIS_SRC") or (_local if _local.is_dir() else _sibling))
sys.path.insert(0, str(CORDIS_SRC))
sys.path.insert(0, str(ROOT))

from cordis import Context  # noqa: E402
import yaml  # noqa: E402
from stack.registry import resolve  # noqa: E402


async def mount() -> Context:
    ctx = Context()
    config = yaml.safe_load((ROOT / "stack" / "cordis.yml").read_text("utf-8"))
    for entry in config["services"]:
        module_name, class_name = resolve(entry["id"]).split(":")
        cls = getattr(importlib.import_module(module_name), class_name)
        ctx.plugin(cls, entry.get("config") or {})
    wanted = [entry["id"] for entry in config["services"]]
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        await asyncio.sleep(0.01)
        if all(getattr(ctx, name, None) is not None for name in wanted):
            return ctx
    missing = [name for name in wanted if getattr(ctx, name, None) is None]
    raise RuntimeError(f"服务未就绪: {missing}")


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    ctx = await mount()
    services = [name for name in ("write", "paixu", "peasy", "span") if getattr(ctx, name, None)]
    print(f"mounted: {services}")
    if args.demo:
        print("write.summary:", ctx.write.summary())
        print("paixu.scan:", ctx.paixu.scan().splitlines()[0])
        print("peasy.status:", ctx.peasy.status())
        print("span.check:", ctx.span.check_file(str(ROOT / "packages" / "write" / "零件库" / "02-制度型零件.md")))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
