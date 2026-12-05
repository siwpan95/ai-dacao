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
import time
from pathlib import Path

# 仓根靠「向上找 stack/cordis.yml」定位，不数层数：装到 site-packages 后
# 按层数算出来的根是 Python 安装目录，vendor/eval/data 全指错。
# 找不到就直接给操作指引，而不是抛一串 ModuleNotFoundError。
from stack.paths import require_root  # noqa: E402

try:
    ROOT = require_root(Path(__file__))
except RuntimeError as _exc:  # 只在这一处兜底：仓根缺失时没有可用的日志系统
    print(str(_exc), file=sys.stderr)
    raise SystemExit(2) from None

sys.path.insert(0, str(ROOT))

from stack.main import mount  # noqa: E402

SERVICE_IDS = ("write", "paixu", "peasy", "span", "pipeline", "evolve", "textpipe")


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
        span = ctx.span.check_file(str(ROOT / "packages" / "methods" / "零件库" / "02-制度型零件.md"))
        print("services:", services)
        print("write:", {"docs": summary.get("docs"), "links": summary.get("total_links")})
        print("paixu:", ctx.paixu.scan().splitlines()[0])
        print("peasy:", peasy)
        # 零件库已上提到 methods 库（2026-12-05）；卡片计数跟着走，否则永远 0。
        print("cards_total:", ctx.span.count_cards(str(ROOT / "packages" / "methods")))
        print("span(sample):", span)
        # textpipe 的装配状态：关着也要报出来。配置写了没人读、或读了不生效，
        # 是本项目已中过两次的缺陷类型（input_hash 指向不存在文件、tokens 写死旧词表）
        print("textpipe:", ctx.textpipe.describe())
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

    if args.command == "trace":
        return _cmd_trace(args)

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

    if args.command == "audit":
        if args.audit_cmd == "list":
            rows = ctx.peasy.audit_list(args.limit)
            if not rows:
                print("没有待复核的 audit 条目")
                return 0
            print(f"{'id':<18}{'p_good':>7}{'模板':<22}text")
            for row in rows:
                text = str(row.get("text", ""))[:36]
                print(f"{row.get('id', ''):<18}{float(row.get('p_good') or 0):>7.3f}"
                      f"{str(row.get('template', '')):<22}{text}")
            print(f"\n共 {len(rows)} 条待复核（上限 {args.limit}）")
            return 0
        try:
            result = ctx.peasy.audit_set(args.item_id, args.audit_cmd)
        except ValueError as exc:
            print(f"失败：{exc}", file=sys.stderr)
            return 1
        print(result)
        return 0 if result.get("updated") else 1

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


def _cmd_trace(args) -> int:
    """按 trace 汇总 pipeline 运行记录。

    格式与 `peasy-ai trace doctor` 相同（都是 easy_ai.telemetry 的 jsonl），
    同一份文件两边工具都能读。
    """
    import json
    from collections import defaultdict

    path = Path(args.path or (ROOT / "output" / "traces.jsonl"))
    if not path.is_file():
        print(f"没有 trace 文件：{path}（先跑一次 pipeline）")
        return 1

    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    grouped = defaultdict(list)
    for row in rows:
        grouped[row.get("trace_id", "?")].append(row)

    items = sorted(grouped.items(), key=lambda kv: kv[1][0].get("start", ""), reverse=True)
    if args.limit:
        items = items[: args.limit]

    def readable(value) -> str:
        # telemetry 的 start 是 Unix 时间戳（float）；直接打印是一串没人能读的数字
        try:
            return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(value)))
        except (TypeError, ValueError):
            return str(value)[:19]

    print(f"{'trace':<14}{'spans':>6}{'total_ms':>10}  started")
    for trace_id, spans in items:
        total = sum(float(span.get("duration_ms") or 0) for span in spans)
        print(f"{trace_id[:12]:<14}{len(spans):>6}{total:>10.0f}  {readable(spans[0].get('start'))}")

    if args.detail and items:
        print()
        trace_id, spans = items[0]
        print(f"trace {trace_id[:12]}：")
        for span in sorted(spans, key=lambda s: s.get("start", "")):
            print(f"  {str(span.get('name')):<22}{float(span.get('duration_ms') or 0):>8.1f}ms  "
                  f"{span.get('status')}")
    return 0


def cli() -> int:
    parser = argparse.ArgumentParser(prog="ai-dacao")
    sub = parser.add_subparsers(dest="command", required=True)
    trace = sub.add_parser("trace", help="查看 pipeline 的 trace")
    trace.add_argument("--path", default=None, help="traces.jsonl 路径，默认 output/traces.jsonl")
    trace.add_argument("--limit", type=int, default=10, help="显示最近 N 条")
    trace.add_argument("--detail", action="store_true", help="展开最近一条的 span")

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
    audit = sub.add_parser("audit", help="复核 select 分出的 audit 档")
    audit_sub = audit.add_subparsers(dest="audit_cmd", required=True)
    audit_sub.add_parser("list").add_argument("--limit", type=int, default=20)
    for decision, help_text in (("accept", "判为好，转入采纳"), ("negative", "判为坏，转入负样本")):
        child = audit_sub.add_parser(decision, help=help_text)
        child.add_argument("--id", dest="item_id", required=True)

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
