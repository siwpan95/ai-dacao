"""pipeline 服务：显式阶段 + 检查点 + 幂等。

阶段：scan → generate → check → span。每阶段写 state.json；失败不重跑上游。
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from cordis import Service
from stack.services.lock import PipelineLock

ROOT = Path(__file__).resolve().parents[2]


class PipelineService(Service):
    inject = ["write", "paixu", "peasy", "span", "evolve"]

    def __init__(self, ctx, config=None):
        super().__init__(ctx, "pipeline")
        self.out = Path((config or {}).get("out", "output/pipeline")).resolve()

    def _save(self, state: dict) -> None:
        # 落盘前过契约：state.json 是所有 stage 的交接面，写坏了后面的 resume 就是错的。
        # 默认只告警（改造期兼容旧结构），PEASY_STRICT=1 时抛错终止。
        from contracts import guard

        guard("pipeline-state", state)
        self.out.mkdir(parents=True, exist_ok=True)
        target = self.out / "state.json"
        temp = self.out / "state.json.tmp"
        temp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temp, target)

    def _fingerprint(self, n: int, seed: int) -> str:
        digest = hashlib.sha1(f"{n}:{seed}".encode())
        gold = ROOT / "eval" / "gold.jsonl"
        if gold.is_file():
            digest.update(gold.read_bytes())
        try:
            digest.update(subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).strip())
        except Exception:
            digest.update(b"no-git")
        return digest.hexdigest()[:12]

    def _eval(self) -> dict:
        result = subprocess.run([sys.executable, str(ROOT / "tools" / "eval_gold.py")],
                                cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode != 0:
            raise RuntimeError(f"gold eval failed: {result.stdout[-300:]} {result.stderr[-200:]}")
        return json.loads(result.stdout.strip().splitlines()[-1])

    def _gate(self) -> dict:
        result = self.ctx.write.full_check()
        if not result.get("ok"):
            raise RuntimeError(f"write gate failed: {result.get('tail')}")
        return result

    def run(self, n: int = 5, seed: int = 1, resume: bool = False) -> dict:
        with PipelineLock(self.out / "state.lock"):
            return self._run(n, seed, resume)

    def _run(self, n: int = 5, seed: int = 1, resume: bool = False) -> dict:
        fingerprint = self._fingerprint(n, seed)
        previous = {}
        if resume and (self.out / "state.json").is_file():
            previous = json.loads((self.out / "state.json").read_text("utf-8"))
            if previous.get("fingerprint") != fingerprint:
                previous = {}
        state = previous or {"run_id": time.strftime("%Y%m%d-%H%M%S"), "stages": {},
                             "ok": False, "fingerprint": fingerprint}
        stages = [
            ("scan", lambda: self.ctx.paixu.scan().splitlines()[0]),
            ("generate", lambda: self.ctx.paixu.generate(n, seed, str(self.out / "archive"))),
            ("check", lambda: self.ctx.write.check_world()),
            ("gate", lambda: self._gate()),
            ("train", lambda: self.ctx.peasy.train_reviewer(
                str(ROOT / "packages" / "write"),
                str(ROOT / "output" / "dacao-gen.txt"))
             if (ROOT / "output" / "dacao-gen.txt").is_file() else {"skipped": "训练语料缺失"}),
            ("eval", lambda: self._eval()),
            ("review", lambda: self.ctx.peasy.review_archive(str(self.out / "archive"))),
            ("select", lambda: self.ctx.peasy.select(str(self.out / "archive"), str(self.out))),
            ("evolve", lambda: self.ctx.evolve.step()),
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
