"""paixu 服务：索引 / 生成 / 自动评审。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from cordis import Service

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packages" / "paixu"))
from paixu.textgen.write_assets import scan_write, summarize  # noqa: E402


class PaixuService(Service):
    def __init__(self, ctx, config=None):
        super().__init__(ctx, "paixu")
        base = Path(__file__).resolve().parents[2]
        self.root = (base / (config or {}).get("root", "..")).resolve()

    def scan(self) -> str:
        report = scan_write(self.root.parent / "methods")
        return "\n".join(summarize(report))

    def generate(self, n: int = 10, seed: int = 1, archive: str | None = None) -> str:
        result = subprocess.run(
            [sys.executable, "-m", "paixu.textgen", "-n", str(n), "--seed", str(seed), "--unique"]
            + (["--archive", archive] if archive else []),
            cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if result.returncode != 0:
            raise RuntimeError(f"generate failed ({result.returncode}): {result.stderr[-200:]}")
        return result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""

    def auto_review(self, archive: str, model: str, out: str) -> dict:
        result = subprocess.run(
            [sys.executable, "tools/auto_review.py", "--archive", archive, "--model", model,
             "--ledger", f"{out}/ledger.jsonl", "--parked", f"{out}/parked.jsonl"],
            cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if result.returncode != 0:
            raise RuntimeError(f"auto_review failed ({result.returncode}): {result.stderr[-200:]}")
        return json.loads(result.stdout) if result.stdout.strip() else {}
