#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""三小时冒烟浸泡：每 5 分钟跑一次 tools/smoke.py，记录通过率与耗时。

    python tools/soak.py --hours 3 --interval 300
    python tools/soak.py --report          # 只出汇总

日志：output/soak/<date>.jsonl（一行一轮）
汇总：output/soak/<date>-summary.md
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "output" / "soak"
PY = sys.executable


def run_once() -> dict:
    started = time.time()
    try:
        result = subprocess.run(
            [PY, "tools/smoke.py"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        ok = result.returncode == 0
        error = "" if ok else (result.stderr or result.stdout)[-400:]
    except subprocess.TimeoutExpired:
        ok, error = False, "timeout >180s"
    return {
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "ok": ok,
        "seconds": round(time.time() - started, 2),
        "error": error,
    }


def append(record: dict) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = LOG_DIR / f"{datetime.now():%Y-%m-%d}.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def report() -> int:
    path = LOG_DIR / f"{datetime.now():%Y-%m-%d}.jsonl"
    rows = []
    if path.is_file():
        for line in path.read_text("utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    if not rows:
        print("没有冒烟记录")
        return 1
    ok = [row for row in rows if row["ok"]]
    durations = [row["seconds"] for row in rows]
    lines = [
        "# 三小时冒烟战果",
        "",
        f"- 窗口: {rows[0]['ts']} → {rows[-1]['ts']}",
        f"- 轮次: {len(rows)}，通过 {len(ok)}，失败 {len(rows) - len(ok)}，通过率 {len(ok) / len(rows):.1%}",
        f"- 单轮耗时: 中位 {statistics.median(durations):.1f}s / 最大 {max(durations):.1f}s",
    ]
    failures = [row for row in rows if not row["ok"]]
    if failures:
        lines.append("")
        lines.append("## 失败样本")
        for row in failures[-5:]:
            lines.append(f"- {row['ts']} ({row['seconds']}s): {row['error'][:160]}")
    out = LOG_DIR / f"{datetime.now():%Y-%m-%d}-summary.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hours", type=float, default=3)
    parser.add_argument("--interval", type=int, default=300)
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if args.report:
        return report()
    if args.once:
        record = run_once()
        append(record)
        print(json.dumps(record, ensure_ascii=False))
        return 0 if record["ok"] else 1

    deadline = datetime.now() + timedelta(hours=args.hours)
    while datetime.now() < deadline:
        record = run_once()
        append(record)
        print(json.dumps(record, ensure_ascii=False), flush=True)
        remaining = (deadline - datetime.now()).total_seconds()
        if remaining <= 0:
            break
        time.sleep(min(args.interval, remaining))
    return report()


if __name__ == "__main__":
    raise SystemExit(main())
