#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拉料后台：guji 拉书 + 虚阁网新作者，落到 output/raw，供拆解器消费。"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUJI = ROOT.parent / "guji_puller"
VENV = Path("C:/Users/psw/AppData/Local/Temp/gujienv/Scripts/python.exe")
AUTHORS = [("shencongwen", "scw"), ("yudafu", "ydf")]
LOG = ROOT / "output" / "pipeline" / "fetch.jsonl"


def log(record: dict) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def run(cmd: list[str], cwd: Path, timeout: int = 600) -> tuple[int, str]:
    try:
        result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return result.returncode, (result.stderr or result.stdout)[-200:]
    except Exception as exc:  # noqa: BLE001
        return 1, str(exc)[:200]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hours", type=float, default=2)
    parser.add_argument("--interval", type=int, default=600)
    parser.add_argument("--out", default="output/raw")
    args = parser.parse_args()

    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    python = str(VENV) if VENV.is_file() else sys.executable
    deadline = datetime.now() + timedelta(hours=args.hours)

    code, detail = run([python, "kanseki/pull.py", "pull", "--all"], GUJI, timeout=900)
    log({"ts": datetime.now().strftime("%H:%M:%S"), "step": "guji-pull-all", "code": code, "detail": detail})

    index = 0
    while datetime.now() < deadline:
        name, code_name = AUTHORS[index % len(AUTHORS)]
        target = out / name
        if not target.exists():
            code, detail = run(
                [python, "-m", "noveldown.cli", "fetch",
                 f"https://www.xuges.com/xdmj/{code_name}/index.htm",
                 "-o", str(target), "--formats", "txt", "-q"],
                GUJI / "noveldown",
                timeout=600,
            )
            log({"ts": datetime.now().strftime("%H:%M:%S"), "step": f"fetch:{name}", "code": code, "detail": detail})
        index += 1
        remaining = (deadline - datetime.now()).total_seconds()
        if remaining <= 0:
            break
        time.sleep(min(args.interval, remaining))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
