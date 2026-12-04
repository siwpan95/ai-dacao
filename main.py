#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI大操练：唯一入口。write / paixu / peasy-ai 由 Cordis 配置树挂载。

退出码：0 成功 / 1 判据失败 / 2 工具或环境错误。
"""
from __future__ import annotations

import argparse
import asyncio
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from stack.main import mount  # noqa: E402

SERVICE_IDS = ("write", "paixu", "peasy", "span", "pipeline", "evolve")


async def run(args) -> int:
    try:
        ctx = await mount()
    except Exception as exc:  # noqa: BLE001
        print(f"mount failed: {exc}", file=sys.stderr)
        return 2

    if args.command == "status":
        services = [name for name in SERVICE_IDS if getattr(ctx, name, None)]
        summary = ctx.write.summary()
        peasy = ctx.peasy.status()
        span = ctx.span.check_file(str(ROOT / "packages" / "write" / "零件库" / "02-制度型零件.md"))
        print("services:", services)
        print("write:", {"docs": summary.get("docs"), "links": summary.get("total_links")})
        print("paixu:", ctx.paixu.scan().splitlines()[0])
        print("peasy:", peasy)
        print("cards_total:", ctx.span.count_cards(str(ROOT / "packages" / "write")))
        print("span(sample):", span)
        return 0 if len(services) == len(SERVICE_IDS) and peasy.get("available") and span.get("ok") else 2

    if args.command == "check":
        level = getattr(args, "check_level", "fast")
        if level == "world":
            text = ctx.write.check_world()
            print(text)
            return 0 if "0 ERROR" in text and "通过" in text else 1
        result = ctx.write.full_check(level)
        print(result)
        return 0 if result["ok"] else 1

    if args.command == "generate":
        text = ctx.paixu.generate(args.n, args.seed)
        print(text)
        return 0 if text else 1

    if args.command == "pipeline":
        if getattr(args, "list_stages", False):
            for name, desc in ctx.pipeline._stage_specs():
                print(f"{name:<10}{desc}")
            return 0
        only = [item.strip() for item in (args.stage or "").split(",") if item.strip()] or None
        state = ctx.pipeline.run(args.n, args.seed, args.resume, only)
        print(state)
        # 只跑部分 stage 时，只要这些 stage 都 ok 就算成功
        if only:
            ok = all(state["stages"].get(name, {}).get("ok") for name in only)
        else:
            ok = bool(state.get("ok"))
        return 0 if ok else 1

    if args.command == "feedback":
        result = ctx.peasy.add_feedback(args.role, args.limit)
        print(result)
        return 0 if result.get("added") else 1

    if args.command == "eval":
        # 直接透传 argv：之前用 nargs=REMAINDER + parse_known_args，实测会把
        # `--gold x` 拆成 extra=["--gold"] 与 rest=["x"]，值丢失后 eval_gold 报
        # "expected one argument"。透传最稳，也不用维护两份参数表。
        result = subprocess.run([sys.executable, str(ROOT / "tools" / "eval_gold.py"), *sys.argv[2:]])
        return result.returncode

    if args.command == "ledger":
        result = subprocess.run([sys.executable, str(ROOT / "tools" / "ledger.py")])
        return result.returncode

    if args.command == "route":
        print(ctx.peasy.route(args.text))
        return 0

    if args.command == "bench":
        result = subprocess.run(
            [sys.executable, str(ROOT / "packages" / "paixu" / "tools" / "benchmark_backends.py"),
             "--data", args.data, "--pretrain", args.pretrain],
            cwd=ROOT / "packages" / "paixu",
        )
        return result.returncode

    return 2


def cli() -> int:
    parser = argparse.ArgumentParser(prog="ai-dacao")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    check = sub.add_parser("check")
    check.add_argument(
        "--level", dest="check_level", choices=("fast", "deep", "hygiene", "all", "world"),
        default="fast",
        help="fast=内容门（默认）/ deep=dse / hygiene=git 同步 / all=全量 / world=世界观 SSOT",
    )
    generate = sub.add_parser("generate")
    generate.add_argument("-n", type=int, default=10)
    generate.add_argument("--seed", type=int, default=1)
    pipeline = sub.add_parser("pipeline")
    pipeline.add_argument("-n", type=int, default=5)
    pipeline.add_argument("--seed", type=int, default=1)
    pipeline.add_argument("--resume", action="store_true")
    pipeline.add_argument("--stage", default="", help="只跑指定 stage，逗号分隔（eval 或 eval,train）")
    pipeline.add_argument("--list-stages", dest="list_stages", action="store_true",
                          help="列出全部 stage 与依赖说明")
    feedback = sub.add_parser("feedback")
    feedback.add_argument("--role", choices=("good", "bad"), default="good")
    feedback.add_argument("--limit", type=int, default=5)
    sub.add_parser("eval")  # 参数直接透传给 tools/eval_gold.py
    sub.add_parser("ledger")
    route_parser = sub.add_parser("route")
    route_parser.add_argument("--text", required=True)
    bench = sub.add_parser("bench")
    bench.add_argument("--data", required=True)
    bench.add_argument("--pretrain", default="output/pretrain")
    namespace, _extra = parser.parse_known_args()
    return asyncio.run(run(namespace))


if __name__ == "__main__":
    raise SystemExit(cli())
