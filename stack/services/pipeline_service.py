"""pipeline 服务：显式阶段 + 检查点 + 幂等。

阶段：scan → generate → check → span。每阶段写 state.json；失败不重跑上游。
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from cordis import Service


class PipelineService(Service):
    inject = ["write", "paixu", "span"]

    def __init__(self, ctx, config=None):
        super().__init__(ctx, "pipeline")
        self.out = Path((config or {}).get("out", "output/pipeline")).resolve()

    def _save(self, state: dict) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")

    def run(self, n: int = 5, seed: int = 1, resume: bool = False) -> dict:
        previous = {}
        if resume and (self.out / "state.json").is_file():
            previous = json.loads((self.out / "state.json").read_text("utf-8"))
        state = previous or {"run_id": time.strftime("%Y%m%d-%H%M%S"), "stages": {}, "ok": False}
        stages = [
            ("scan", lambda: self.ctx.paixu.scan().splitlines()[0]),
            ("generate", lambda: self.ctx.paixu.generate(n, seed, str(self.out / "archive"))),
            ("check", lambda: self.ctx.write.check_world()),
            ("review", lambda: self.ctx.paixu.auto_review(
                str(self.out / "archive"), os.environ["AI_DACAO_MODEL"], str(self.out))
             if os.environ.get("AI_DACAO_MODEL") else {"skipped": "AI_DACAO_MODEL 未设置"}),
            ("span", lambda: self.ctx.span.check_file(str(self.ctx.write.root / "零件库" / "02-制度型零件.md"))),
        ]
        for name, fn in stages:
            if resume and state.get("stages", {}).get(name, {}).get("ok"):
                continue
            started = time.perf_counter()
            try:
                result = fn()
                state["stages"][name] = {"ok": True, "result": result,
                                          "ms": round((time.perf_counter() - started) * 1000, 1)}
            except Exception as exc:  # noqa: BLE001
                state["stages"][name] = {"ok": False, "error": str(exc)[:300],
                                          "ms": round((time.perf_counter() - started) * 1000, 1)}
                self._save(state)
                return state
            self._save(state)
        state["ok"] = True
        self._save(state)
        return state
