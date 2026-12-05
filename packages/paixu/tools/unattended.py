#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""无人值守一轮：write 索引 → 生成 → 自动评审 → 汇总。

没有「等人审」这一步：accept/reject 自动进 ledger，不确定的进 parked，不阻塞。
    python tools/unattended.py --write ../methods --model model.json --out output/unattended
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from paixu.textgen.write_assets import scan_write, summarize  # noqa: E402

PY = sys.executable


def run(*args: str) -> str:
    result = subprocess.run(
        [PY, "-m", "paixu.textgen", *args],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        raise SystemExit(f"失败: {' '.join(args)}\n{result.stderr[-500:]}")
    return result.stdout


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--policy", default=None)
    parser.add_argument("--out", default="output/unattended")
    parser.add_argument("-n", type=int, default=30)
    args = parser.parse_args()

    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)

    report = scan_write(Path(args.write).expanduser())
    print("\n".join(summarize(report)))

    archive = out / "archive"
    run("-n", str(args.n), "--seed", "77", "--unique", "--archive", str(archive))

    ledger = out / "ledger.jsonl"
    parked = out / "parked.jsonl"
    cmd = [PY, "tools/auto_review.py", "--archive", str(archive), "--model", args.model,
           "--ledger", str(ledger), "--parked", str(parked)]
    if args.policy:
        cmd += ["--policy", args.policy]
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise SystemExit(result.stderr[-500:])
    summary = json.loads(result.stdout)
    summary.update({"ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "auto-review"})
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print(f"无人值守完成：accept {summary['accept']} / reject {summary['reject']} / park {summary['park']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
