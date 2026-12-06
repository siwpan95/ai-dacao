"""修复 choose 任务的格式约束并重生成（2026-12-07）。

问题：sft_v3 的 choose 样本只给 choices[0]，prompt 里"你选择："后无约束，
模型学成"续写画面"（实测输出「你盯着铜镜，镜中的脸慢慢歪了，嘴角咧到耳根。」）。

修法：
1. system 明确「只输出一条可直接执行的行动短句，≤20 字，不要标点结尾，不要解释」；
2. assistant 端去掉句末标点、截断到 24 字（与游戏的命令输入形态一致）。

    python tools/fix_choose_format.py
"""
from __future__ import annotations

import glob
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONTENT = Path(r"G:\repos\dict-scene-engine\content")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SYSTEM = "你是互动小说的玩家。只输出一条可直接执行的行动短句，不超过 20 字，不要标点结尾，不要解释。"


def main() -> int:
    rows = []
    SELF_MADE = {"auto-novel.yml", "xianxia-gate.yml"}  # 自造包不进训练（避免模板化抉择污染）
    for path in glob.glob(str(CONTENT / "*.yml")):
        if Path(path).name in SELF_MADE:
            continue
        doc = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        pack = (doc.get("pack") or {}).get("id") or Path(path).stem
        for sid, scene in (doc.get("scenes") or {}).items():
            if not isinstance(scene, dict):
                continue
            text = str(scene.get("text") or "").strip()
            choices = [c for c in (scene.get("choices") or [])
                       if isinstance(c, dict) and str(c.get("text", "")).strip()]
            if not text or len(text) < 20 or not choices:
                continue
            action = str(choices[0]["text"]).strip()
            action = re.sub(r"[。！？…]+$", "", action)
            if len(action) > 24:
                action = action[:24]
            rows.append({
                "messages": [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": f"{text[:360]}\n\n你选择（只输出行动短句）："},
                    {"role": "assistant", "content": action},
                ],
                "task": "scene_choose",
                "domain": "interactive_fiction",
                "lineage": {
                    "gen_model": "human-author",
                    "gen_version": "export_dse_corpus-v2-2026-12-07",
                    "source_repo": "dict-scene-engine",
                    "filter_verdicts": ["author_default_path", "action_only", "len<=24"],
                },
            })
    out = ROOT / "data" / "sft_dse_choice.jsonl"
    with out.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps({"rows": len(rows), "out": str(out),
                      "samples": [r["messages"][2]["content"] for r in rows[:5]]},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
