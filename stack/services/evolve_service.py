"""evolve 服务：把 review/select 结果变成进化信号（v0，只记录不改权重）。"""
from __future__ import annotations

import json
import time
from pathlib import Path

from cordis import Service


class EvolveService(Service):
    inject = ["peasy"]

    def __init__(self, ctx, config=None):
        super().__init__(ctx, "evolve")
        self.out = Path((config or {}).get("out", "output/pipeline")).resolve()

    def step(self) -> dict:
        selected = self.out / "selected.jsonl"
        roles = {"accept": 0, "audit": 0, "negative": 0, "top": 0}
        # 模板级产出率：哪个模板产出的 accept 多，是「回到生成器」的唯一依据。
        # 之前只记全局计数，等于知道「这轮还行」，但不知道「哪个模板行」。
        template_stats: dict[str, dict[str, int]] = {}
        if selected.is_file():
            for line in selected.read_text("utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    role = row.get("role")
                    if role in roles:
                        roles[role] += 1
                    template = str(row.get("template") or "")
                    if template:
                        slot = template_stats.setdefault(
                            template, {"accept": 0, "audit": 0, "negative": 0, "top": 0})
                        if role in slot:
                            slot[role] += 1
        if roles["accept"] > 0:
            action = "promote_accept"
        elif roles["top"] > 0:
            action = "review_top"
        elif roles["audit"] > 0:
            action = "expand_audit"
        else:
            action = "collect_quality_labels"
        state_path = self.out / "state.json"
        train = {}
        if state_path.is_file():
            train = json.loads(state_path.read_text("utf-8")).get("stages", {}).get("train", {}).get("result", {})
        record = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "roles": roles, "action": action,
                  "best_mode": train.get("best_mode"), "candidates": train.get("candidates"),
                  "template_stats": template_stats}
        history = self.out / "evolution.json"
        rows = json.loads(history.read_text("utf-8")) if history.is_file() else []
        rows.append(record)
        history.write_text(json.dumps(rows[-50:], ensure_ascii=False, indent=1), encoding="utf-8")
        return record
