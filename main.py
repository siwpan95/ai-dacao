#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI大操练：唯一入口。write / paixu / peasy-ai 由 Cordis 配置树挂载。"""
from __future__ import annotations

import argparse
import asyncio
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from stack.main import mount  # noqa: E402


async def run(args) -> int:
    ctx = await mount()
    if args.command == "status":
        summary = ctx.write.summary()
        print("services:", [name for name in ("write", "paixu", "peasy", "span", "pipeline") if getattr(ctx, name, None)])
        print("write:", {"docs": summary.get("docs"), "links": summary.get("total_links")})
        print("paixu:", ctx.paixu.scan().splitlines()[0])
        print("peasy:", ctx.peasy.status())
        print("span:", ctx.span.check_file(str(ROOT / "packages" / "write" / "零件库" / "02-制度型零件.md")))
    elif args.command == "check":
        print(ctx.write.check_world())
    elif args.command == "generate":
        print(ctx.paixu.generate(args.n, args.seed))
    elif args.command == "pipeline":
        print(ctx.pipeline.run(args.n, args.seed, args.resume))
    elif args.command == "feedback":
        print(ctx.peasy.add_feedback(args.role, args.limit))
    elif args.command == "route":
        print(ctx.peasy.route(args.text))
    elif args.command == "bench":
        subprocess.run(
            [sys.executable, str(ROOT / "packages" / "paixu" / "tools" / "benchmark_backends.py"),
             "--data", args.data, "--pretrain", args.pretrain],
            cwd=ROOT / "packages" / "paixu",
        )
    return 0


def cli() -> int:
    parser = argparse.ArgumentParser(prog="ai-dacao")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("check")
    generate = sub.add_parser("generate")
    generate.add_argument("-n", type=int, default=10)
    generate.add_argument("--seed", type=int, default=1)
    pipeline = sub.add_parser("pipeline")
    pipeline.add_argument("-n", type=int, default=5)
    pipeline.add_argument("--seed", type=int, default=1)
    pipeline.add_argument("--resume", action="store_true")
    feedback = sub.add_parser("feedback")
    feedback.add_argument("--role", choices=("good", "bad"), default="good")
    feedback.add_argument("--limit", type=int, default=5)
    route_parser = sub.add_parser("route")
    route_parser.add_argument("--text", required=True)
    bench = sub.add_parser("bench")
    bench.add_argument("--data", required=True)
    bench.add_argument("--pretrain", default="output/pretrain")
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(cli())
