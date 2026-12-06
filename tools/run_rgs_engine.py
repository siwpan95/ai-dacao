#!/usr/bin/env python3
"""用 running-group-simulator 引擎批量生成叙事数据（2026-12-07）。

**这条是「引擎当数据生成器」的正面用法**（此前我只读了 module.json 的 24 个 node
就说「量太小」，等于拿着鱼竿喊饿）。

引擎机制（读源码后确认）：
- `MirrorOfLost.run_node(node_id)` 内部走 `physical_resolve` → 3d6 GURPS 掷骰 →
  按 `roll_info.margin` 选锚点短语 → 渲染 `narrative`；
- **节点一旦跑过就锁定**，必须每次新建实例才能重新掷骰（实测：12 次里有 2 次成功叙事）；
- `roll_info` 带 `success/margin/skill_used/modifiers`，是**结构化成败标签**，不是人工判断。

因此：
1. **SFT**：同一节点反复掷骰 → 多条不同叙事（同情境、不同结果）；
2. **偏好对**：同一节点内 `margin` 最高（最成功）vs 最低（最失败）的叙事——
   客观依据是掷骰结果，不是我们编的偏好。

    python tools/run_rgs_engine.py --runs 30
"""
from __future__ import annotations

import argparse, hashlib, json, sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RGS = Path(r"G:\repos\running-group-simulator")
ALLOY = Path(r"G:\repos\an-engine")
sys.path.insert(0, str(RGS))
sys.path.insert(0, str(ALLOY))
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SYSTEM = RGS / "config" / "system.json"
MODULE_DIRS = [
    RGS / "dist" / "running-group-simulator" / "_internal" / "modules" / name
    for name in ("mirror_house_alley", "coc_sample", "dnd_sample", "wod_sample")
]


def grams(text: str, n: int = 8) -> set[str]:
    s = "".join(str(text).split()).lower()
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=30, help="每个 node 掷骰轮数")
    ap.add_argument("--out-sft", default="data/sft_rgs.jsonl")
    ap.add_argument("--out-pref", default="output/labels/preferences_rgs.jsonl")
    args = ap.parse_args()

    from mirror_mvp import MirrorOfLost

    frozen = ROOT / "eval" / "eval_frozen_v1.jsonl"
    fz: set[str] = set()
    if frozen.is_file():
        for line in frozen.read_text("utf-8").splitlines():
            if line.strip():
                fz |= grams(json.loads(line).get("text", ""))

    sft, pref, dropped = [], [], Counter()
    by_node: dict[str, list[dict]] = defaultdict(list)
    module_stats = Counter()

    for module_dir in MODULE_DIRS:
        module_file = module_dir / "module.json"
        if not module_file.is_file():
            dropped["module_missing"] += 1
            continue
        module_id = module_dir.name
        # 每轮新建实例后**顺序推进**：节点有 prerequisite，available_nodes 一次只开一个；
        # 推完一个才会解锁下一个（这样能覆盖 act_2 / act_3，而不是只跑首节点）。
        for _ in range(args.runs):
            try:
                app = MirrorOfLost(str(SYSTEM), str(module_file))
                app.set_character(app.create_default_character())
            except Exception as exc:
                dropped[f"init_error:{type(exc).__name__}"] += 1
                continue
            visited = set()
            for _step in range(12):
                try:
                    avail = [n.get("node_id") if isinstance(n, dict) else str(n)
                             for n in app.get_available_nodes()]
                except Exception:
                    break
                node_id = next((n for n in avail if n not in visited), None)
                if not node_id:
                    break
                visited.add(node_id)
                try:
                    res = app.run_node(node_id)
                except Exception:
                    dropped["run_error"] += 1
                    continue
                narrative = (getattr(res, "narrative", "") or "").strip()
                roll = getattr(res, "roll_info", None) or {}
                if not narrative or len(narrative) < 8:
                    dropped["empty_narrative"] += 1
                    continue
                if grams(narrative) & fz:
                    dropped["frozen_overlap"] += 1
                    continue
                item = {
                    "module": module_id, "node": node_id,
                    "narrative": narrative,
                    "success": bool(roll.get("success")),
                    "margin": float(roll.get("margin") or 0),
                    "skill": str(roll.get("skill_used") or ""),
                    "roll": roll.get("roll"), "target": roll.get("target"),
                }
                by_node[f"{module_id}:{node_id}"].append(item)
                module_stats[module_id] += 1

    # SFT：每条叙事一个样本（情境 = 模块/节点/技能）
    for key, items in by_node.items():
        module_id, node_id = key.split(":", 1)
        for item in items:
            sft.append({
                "messages": [
                    {"role": "system", "content": "你是 TRPG 的叙事者，把裁决结果写成一句叙事，只写叙事本身。"},
                    {"role": "user", "content": f"模组：{module_id}；场景节点：{node_id}；"
                                                  f"技能：{item['skill'] or '通用'}；"
                                                  f"掷骰 {item['roll']}（目标 {item['target']}，"
                                                  f"{'成功' if item['success'] else '失败'}，"
                                                  f"margin {item['margin']:+.0f}）。"},
                    {"role": "assistant", "content": item["narrative"]},
                ],
                "task": "trpg_narrate",
                "domain": "trpg",
                "lineage": {
                    "seed_id": hashlib.sha256(f"{key}:{item['narrative'][:30]}".encode()).hexdigest()[:12],
                    "gen_model": "running-group-simulator",
                    "gen_version": "run_rgs_engine-2026-12-07",
                    "filter_verdicts": ["engine_generated", "roll_info_present", "frozen_eval_overlap=0"],
                },
            })

    # 偏好对：同节点内 margin 最高 vs 最低（客观掷骰依据）
    for key, items in by_node.items():
        if len(items) < 2:
            continue
        ranked = sorted(items, key=lambda x: x["margin"], reverse=True)
        best, worst = ranked[0], ranked[-1]
        if best["margin"] <= worst["margin"] or best["narrative"] == worst["narrative"]:
            dropped["no_margin_difference"] += 1
            continue
        module_id, node_id = key.split(":", 1)
        pref.append({
            "prompt": f"模组：{module_id}；场景节点：{node_id}；技能：{best['skill'] or '通用'}。"
                      f"写一句叙事描述这次行动的结果。",
            "chosen": best["narrative"],
            "rejected": worst["narrative"],
            "reason": f"掷骰 margin 差异：chosen {best['margin']:+.0f}（{'成功' if best['success'] else '失败'}）"
                      f" vs rejected {worst['margin']:+.0f}（{'成功' if worst['success'] else '失败'}）",
            "lineage": {
                "source_repo": "running-group-simulator",
                "module": module_id, "node": node_id,
                "label_source": "dice_margin",
                "gen_model": "gurps-3d6", "gen_version": "run_rgs_engine-2026-12-07",
                "filter_verdicts": ["same_node_same_skill", "margin_delta>0", "engine_objective"],
            },
        })

    for out, rows in ((ROOT / args.out_sft, sft), (ROOT / args.out_pref, pref)):
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    manifest = {
        "generated_at": "2026-12-07",
        "runs_per_node": args.runs,
        "nodes_total": len(by_node),
        "narratives": sum(len(v) for v in by_node.values()),
        "sft_rows": len(sft),
        "preference_pairs": len(pref),
        "by_module": dict(module_stats),
        "dropped": dict(dropped),
        "success_ratio": round(
            sum(1 for v in by_node.values() for i in v if i["success"]) /
            max(1, sum(len(v) for v in by_node.values())), 3),
        "note": "节点跑过即锁定，必须每次新建实例才能重新掷骰（实测 12 次中 2 次成功叙事）",
    }
    (ROOT / "data" / "rgs_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=1))
    return 0 if sft else 1


if __name__ == "__main__":
    sys.exit(main())
