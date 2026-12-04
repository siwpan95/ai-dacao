"""write 服务：资产索引 / 引用问答 / 校验。"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from cordis import Service


class WriteService(Service):
    def __init__(self, ctx, config=None):
        super().__init__(ctx, "write")
        base = Path(__file__).resolve().parents[2]
        self.root = (base / (config or {}).get("root", "../write")).resolve()

    def summary(self) -> dict:
        index = json.loads((self.root / "PKM" / "index.json").read_text("utf-8"))
        return index.get("summary", {})

    def kb(self, query: str) -> str:
        result = subprocess.run(
            [sys.executable, "tools/kb_ask.py", query],
            cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return result.stdout.strip()

    def full_check(self) -> dict:
        result = subprocess.run(
            [shutil.which("npm") or shutil.which("npm.cmd") or "npm", "run", "check"], cwd=self.root, capture_output=True, text=True,
            encoding="utf-8", errors="replace",
        )
        output = (result.stdout or "") + (result.stderr or "")
        tail = output.strip().splitlines()[-3:]
        ok = result.returncode == 0 and "错误 0" in output and "PASS" in output
        return {"ok": ok, "returncode": result.returncode, "tail": tail}

    def check_world(self) -> str:
        result = subprocess.run(
            [sys.executable, "tools/checkers/world_bible_check.py", "--human"],
            cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return result.stdout.strip()
