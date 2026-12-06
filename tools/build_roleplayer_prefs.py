#!/usr/bin/env python3
"""从 roleplayer 存档提取真实偏好对（P1-3，2026-12-07）。

为什么用真实游玩记录而不是继续人造：调研明确「真实偏好 > 构造偏好」，
roleplayer 的 `actions[]` 自带 `rationale` 与 `_outcome{applied, skipped}`，
天然是「同一局势下，执行成功 vs 被跳过」的偏好对。

**样本量如实**：当前 `sim_save.json` 只有 1 个战役，能配出的对子很少。
脚本不复制/伪造数据；不足 100 对时在 manifest 里写明实际值。

    python tools/build_roleplayer_prefs.py --save G:/repos/roleplayer/sim_save.json
"""
from __future__ import annotations

import argparse, hashlib, json, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--save", default=r"G:\repos\roleplayer\sim_save.json")
    ap.add_argument("--out", default="output/labels/preferences_roleplayer.jsonl")
    args = ap.parse_args()

    path = Path(args.save)
    if not path.is_file():
        print(f"缺存档：{path}", file=sys.stderr)
        return 2
    data = json.loads(path.read_text(encoding="utf-8"))
    actions = data.get("actions") or []

    ok_actions, skipped_actions = [], []
    for act in actions:
        outcome = act.get("_outcome") or {}
        if outcome.get("applied"):
            ok_actions.append(act)
        elif outcome.get("skipped"):
            skipped_actions.append(act)

    rows = []
    # 同一 verb/kind 下，成功执行 vs 被跳过，构成最小差异偏好对
    for good in ok_actions:
        for bad in skipped_actions:
            if good.get("verb") != bad.get("verb"):
                continue
            prompt = f"当前局势下，{good.get('actor')} 应选择哪种行动？（行动类型：{good.get('kind')}）"
            chosen = good.get("payload", {}).get("narrative") or f"{good.get('verb')}（{good.get('kind')}）"
            rejected = bad.get("payload", {}).get("narrative") or f"{bad.get('verb')}（{bad.get('kind')}）"
            if chosen == rejected:
                continue
            rows.append({
                "prompt": prompt,
                "chosen": chosen,
                "rejected": rejected,
                "reason": "roleplayer 真实执行结果：applied vs skipped",
                "lineage": {
                    "sha256": hashlib.sha256(chosen.encode()).hexdigest()[:12],
                    "gen_model": "human-play", "gen_version": "roleplayer-sim-2026-12-07",
                    "filter_verdicts": ["source=roleplayer", "outcome_applied_vs_skipped"],
                },
            })

    target = ROOT / args.out
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for item in rows:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    manifest = {
        "generated_at": "2026-12-07",
        "source": str(path),
        "actions_total": len(actions),
        "applied": len(ok_actions),
        "skipped": len(skipped_actions),
        "pairs": len(rows),
        "verdict": "可用" if len(rows) >= 100 else f"样本不足（{len(rows)}/100）：单机存档只 1 个战役",
        "note": "真实偏好对优于构造；但当前量不足以替代 100 对门槛，需继续游玩积累或另选来源",
    }
    (ROOT / "output" / "labels" / "preferences_roleplayer.manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
