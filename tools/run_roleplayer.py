#!/usr/bin/env python3
"""批量跑 roleplayer 战役，产出真实行动数据（2026-12-07）。

关键发现（读源码后）：`Simulator.run()` 走 encounter 捷径，**不产生 actions**；
真正的「agent 提议 → director 裁定」在 `encounter.noncombat(kind=exploration)` 里，
每次 `director.resolve(action)` 都会 `log.record_action()`，带 `_outcome{applied,skipped}`。
所以批量产数据的正确姿势是**直接驱动 noncombat 循环**，不是调 run()。

产出两类：
1. `data/sft_roleplayer.jsonl`：场景状态 → 行动叙事（真实模拟，非人工构造）
2. `data/roleplayer_actions.jsonl`：原始动作流水（供后续做偏好对/分析）

纪律：
- 全部标 seed + scene + actor，可精确复现；
- 只收 `applied` 非空的动作（真落地过），skipped 单独记账；
- 与冻结 eval 8-gram 门禁。

    python tools/run_roleplayer.py --seeds 120 --scenes 5 --beats 4
"""
from __future__ import annotations

import argparse, hashlib, json, sys, traceback
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RP = Path(r"G:\repos\roleplayer")
sys.path.insert(0, str(RP))
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

INSTRUCTION = "你是跑团队友。根据当前场景，说明你这一轮的行动，一句话，只写行动本身。"


def grams(text: str, n: int = 8) -> set[str]:
    s = "".join(str(text).split()).lower()
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def scene_context(sim, spec: dict) -> str:
    """把场景压成一句话上下文（供 SFT prompt 用）。"""
    try:
        where = sim.ctx.world.here().name if sim.ctx.world.here() else "未知地点"
    except Exception:
        where = "未知地点"
    party = "、".join(list(sim.ctx.director.roster().keys())[:4]) or "队伍"
    return f"地点：{where}；场景：{spec.get('title','行动')}（{spec.get('kind','exploration')}）；队伍：{party}。"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=120)
    ap.add_argument("--scenes", type=int, default=5)
    ap.add_argument("--beats", type=int, default=4)
    ap.add_argument("--out-sft", default="data/sft_roleplayer.jsonl")
    ap.add_argument("--out-raw", default="data/roleplayer_actions.jsonl")
    args = ap.parse_args()

    from troupe import Simulator
    from troupe.modules import get_module

    frozen = ROOT / "eval" / "eval_frozen_v1.jsonl"
    fz: set[str] = set()
    if frozen.is_file():
        for line in frozen.read_text("utf-8").splitlines():
            if line.strip():
                fz |= grams(json.loads(line).get("text", ""))

    sft, raw, dropped = [], [], Counter()
    seeds_ok = 0
    for seed in range(1, args.seeds + 1):
        try:
            sim = Simulator.quick(seed=seed, ruleset="dnd5e",
                                  module=get_module("border_shrine"), level=3, count=3)
            sim.ctx.state.finished = False
            seeds_ok += 1
        except Exception:
            dropped["sim_init_failed"] += 1
            continue
        for scene_no in range(args.scenes):
            spec = {"kind": "exploration", "title": f"探索{scene_no+1}", "max_beats": args.beats}
            ctx_text = scene_context(sim, spec)
            before = len(sim.ctx.log.actions)
            try:
                sim.ctx.encounter.noncombat(spec)
            except Exception as exc:
                dropped[f"scene_error:{type(exc).__name__}"] += 1
                continue
            new_actions = sim.ctx.log.actions[before:]
            for act in new_actions:
                outcome = act.get("_outcome") or {}
                applied = outcome.get("applied") or {}
                skipped = outcome.get("skipped") or []
                narrative = (act.get("payload") or {}).get("narrative", "")
                if not narrative or len(narrative) < 6:
                    dropped["empty_narrative"] += 1
                    continue
                if grams(narrative) & fz:
                    dropped["frozen_overlap"] += 1
                    continue
                record = {
                    "seed": seed, "scene": scene_no + 1, "actor": act.get("actor", ""),
                    "verb": act.get("verb", ""), "kind": act.get("kind", ""),
                    "narrative": narrative, "rationale": act.get("rationale", ""),
                    "applied": bool(applied), "skipped": skipped,
                    "request": act.get("request") or {},
                }
                raw.append(record)
                if not applied:
                    dropped["no_effect"] += 1
                    continue
                sft.append({
                    "messages": [
                        {"role": "system", "content": "你是跑团队友，只写你这一轮的行动，一句话。"},
                        {"role": "user", "content": f"{INSTRUCTION}\n\n{ctx_text}"},
                        {"role": "assistant", "content": narrative},
                    ],
                    "task": "troupe_action",
                    "domain": "trpg",
                    "lineage": {
                        "seed_id": hashlib.sha256(f"{seed}:{scene_no}:{act.get('actor')}:{narrative}".encode()).hexdigest()[:12],
                        "gen_model": "roleplayer-simulator",
                        "gen_version": "run_roleplayer-2026-12-07",
                        "source_repo": "roleplayer",
                        "filter_verdicts": ["simulated_play", "applied=true", "frozen_eval_overlap=0"],
                    },
                })

    for path, rows in ((ROOT / args.out_sft, sft), (ROOT / args.out_raw, raw)):
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    verbs = Counter(r["verb"] for r in raw)
    manifest = {
        "generated_at": "2026-12-07",
        "seeds_requested": args.seeds, "seeds_ok": seeds_ok,
        "scenes_per_seed": args.scenes, "beats_per_scene": args.beats,
        "actions_total": len(raw), "sft_rows": len(sft),
        "applied": sum(1 for r in raw if r["applied"]),
        "verbs_top": dict(verbs.most_common(8)),
        "dropped": dict(dropped),
        "engine_path": "encounter.noncombat(exploration) → agent.propose → director.resolve → log.record_action",
        "note": "run() 不产 actions（走 encounter 捷径），本脚本直驱 noncombat 循环才拿到动作流水",
    }
    (ROOT / "data" / "roleplayer_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
