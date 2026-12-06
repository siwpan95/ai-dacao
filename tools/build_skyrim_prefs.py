#!/usr/bin/env python3
"""从 skyrim-lifeline 剧情包提取真实偏好对（2026-12-07，P1-3）。

为什么这是「真」偏好对：`content/*.yml` 的每个场景有多个 `choices`，
每个选项带 `do: {trust: 2, warmth: 2}` 这类**明确的数值效果**——
那是游戏设计者设定的奖惩，不是我们编出来的偏好。
同一场景（同一 prompt）下，按效果总量排序：高增益 = chosen，低/负增益 = rejected。

**纪律**：
- chosen/rejected 必须来自**同一场景的同一组选项**（同 prompt）；
- 只取效果**有差异**的选项对（无差异 = 无偏好信号，丢弃）；
- 记录 delta 与来源文件名，可回溯；
- 这是「设计者意图」的偏好，不是玩家实测偏好——两者不混算。

    python tools/build_skyrim_prefs.py
"""
from __future__ import annotations

import argparse, json, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = Path(r"G:\repos\skyrim-lifeline\content")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 效果键的权重：生存线（warmth/hp/stamina）与关系线（trust）同等重要，其余中性
POSITIVE_KEYS = ("warmth", "hp", "stamina", "trust", "rations", "soul", "clues")


def score(do: dict) -> float:
    """选项效果总分：正向键求和；负值照扣（设计者用负值表达惩罚）。"""
    total = 0.0
    for key, value in (do or {}).items():
        if not isinstance(value, (int, float)):
            continue
        if key in POSITIVE_KEYS:
            total += float(value)
        elif key in ("clock", "danger"):
            total -= float(value)      # 危险度上升 = 更差
    return total


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(SRC))
    ap.add_argument("--out", default="output/labels/preferences_skyrim.jsonl")
    args = ap.parse_args()

    src = Path(args.src)
    if not src.is_dir():
        print(f"缺剧情包：{src}", file=sys.stderr)
        return 2
    try:
        import yaml
    except ImportError:
        print("需要 pyyaml：pip install pyyaml", file=sys.stderr)
        return 2

    rows, dropped = [], Counter()
    scenes_total = 0
    for path in sorted(src.glob("*.yml")):
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception:
            dropped["yaml_error"] += 1
            continue
        for scene_id, scene in (doc.get("scenes") or {}).items():
            scenes_total += 1
            choices = scene.get("choices") or []
            valid = [c for c in choices
                     if isinstance(c, dict) and str(c.get("text", "")).strip()]
            if len(valid) < 2:
                dropped["fewer_than_2_choices"] += 1
                continue
            scored = sorted(
                ({"text": str(c["text"]).strip(), "score": score(c.get("do") or {}),
                  "do": c.get("do") or {}, "goto": c.get("goto", "")} for c in valid),
                key=lambda x: x["score"], reverse=True)
            best, worst = scored[0], scored[-1]
            delta = round(best["score"] - worst["score"], 3)
            if delta <= 0:
                dropped["no_effect_difference"] += 1
                continue
            if best["text"] == worst["text"]:
                dropped["identical_text"] += 1
                continue
            prompt = str(scene.get("text") or "").strip()
            if not prompt:
                dropped["empty_scene_text"] += 1
                continue
            rows.append({
                "prompt": f"{prompt}\n\n你会怎么回应？",
                "chosen": best["text"],
                "rejected": worst["text"],
                "reason": f"设计者效果差异 Δ{delta}：chosen {best['do']} vs rejected {worst['do']}",
                "lineage": {
                    "source_repo": "skyrim-lifeline",
                    "source_file": path.name,
                    "scene_id": scene_id,
                    "delta": delta,
                    "label_source": "designer_effect",
                    "gen_model": "human-author",
                    "gen_version": "build_skyrim_prefs-2026-12-07",
                    "filter_verdicts": ["same_prompt", "effect_delta>0", "designer_intent"],
                },
            })

    target = ROOT / args.out
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    files = Counter(r["lineage"]["source_file"] for r in rows)
    manifest = {
        "generated_at": "2026-12-07",
        "source": str(src),
        "scenes_total": scenes_total,
        "pairs": len(rows),
        "by_file": dict(files),
        "dropped": dict(dropped),
        "verdict": "达标（≥100）" if len(rows) >= 100 else f"不足（{len(rows)}/100）",
        "label_source": "designer_effect（设计者设定的奖惩，非玩家实测偏好）",
        "note": "同一场景同组选项，按 do{state} 效果总量排序；无差异的丢弃，不硬凑",
    }
    (ROOT / "output" / "labels" / "preferences_skyrim.manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=1))
    return 0 if rows else 1


if __name__ == "__main__":
    sys.exit(main())
