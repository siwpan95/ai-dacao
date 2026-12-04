#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拆解后台：每 5 分钟扫一遍正文/古籍/新拉物料，增量出 L4/L5 卡。"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "output" / "pipeline" / "decompose.jsonl"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hours", type=float, default=2)
    parser.add_argument("--interval", type=int, default=300)
    parser.add_argument("--out", default="output/cards/auto.jsonl")
    args = parser.parse_args()

    deadline = datetime.now() + timedelta(hours=args.hours)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    while datetime.now() < deadline:
        result = subprocess.run(
            [
                sys.executable, "tools/decompose.py",
                "--src", str(ROOT.parent / "write"),
                "--src", str(ROOT.parent / "guji_puller" / "kanseki" / "library"),
                "--src", str(ROOT / "output" / "raw"),
                "--out", str(ROOT / args.out),
            ],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
        )
        line = (result.stdout or result.stderr).strip().splitlines()[-1] if (result.stdout or result.stderr) else ""
        with LOG.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"ts": datetime.now().strftime("%H:%M:%S"), "code": result.returncode, "line": line}, ensure_ascii=False) + "\n")
        remaining = (deadline - datetime.now()).total_seconds()
        if remaining <= 0:
            break
        time.sleep(min(args.interval, remaining))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
