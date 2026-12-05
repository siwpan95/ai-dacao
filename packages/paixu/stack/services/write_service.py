"""write 服务：资产索引 / 引用问答 / 校验。"""
from __future__ import annotations

import json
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
        # 索引缓存 2026-12-05 起落 output/pkm/（PKM/ 只放知识资产）；
        # 这里保留旧路径回退，兼容他机未重建的状态。
        cache = self.root / "output" / "pkm" / "index.json"
        legacy = self.root / "PKM" / "index.json"
        index = json.loads((cache if cache.is_file() else legacy).read_text("utf-8"))
        return index.get("summary", {})

    def kb(self, query: str) -> str:
        result = subprocess.run(
            [sys.executable, "tools/kb_ask.py", query],
            cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return result.stdout.strip()

    def check_world(self) -> str:
        result = subprocess.run(
            [sys.executable, "tools/checkers/world_bible_check.py", "--human"],
            cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return result.stdout.strip()
