"""govrule 适配器：只消费四值 verdict，不引入 DSL 依赖。"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from cordis import Service

VERDICTS = {0: "Pass", 1: "Fail", 2: "Unknown", 3: "Unknown"}


class GovruleService(Service):
    def __init__(self, ctx, config=None):
        super().__init__(ctx, "govrule")
        cfg = config or {}
        self.root = Path(cfg.get("root", "../govrule")).expanduser().resolve()
        self.rules = cfg.get("rules", "rules")

    def available(self) -> bool:
        import importlib.util
        return importlib.util.find_spec("govrule") is not None or (self.root / "pyproject.toml").is_file()

    def status(self) -> dict:
        return {"available": self.available(), "root": str(self.root),
                "verdicts": "Pass/Fail/Skip/Unknown"}

    def run(self) -> dict:
        if not self.available():
            return {"verdict": "Skip", "reason": "govrule 未安装；pip install govrule 或配置 root"}
        result = subprocess.run(
            [sys.executable, "-m", "govrule", "run", "--rules", self.rules, "--root", "."],
            cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return {"verdict": VERDICTS.get(result.returncode, "Unknown"),
                "exit_code": result.returncode,
                "tail": (result.stdout or result.stderr).strip().splitlines()[-3:]}
