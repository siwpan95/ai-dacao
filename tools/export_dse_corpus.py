#!/usr/bin/env python3
"""导出 dse-core 内容工程的完整语料（2026-12-07）。

**为什么重做**：此前只从 choices 的 `do` 差异里提了 16 对偏好，等于把
「589 场景 / 11.2 万字的中文互动叙事」当成了废料。用户点破：
这是引擎 + 内容工程，`text` 是叙事正文、`choices[].text` 是玩家台词，
本身就是语料；而且**可以自造剧情包**再跑。

本脚本只做「把已有内容完整导出」，不改内容：
- `dse_scenes.jsonl`：589 条场景全字段（title/text/choices/do/goto/onEnter）
- `sft_dse_narrate.jsonl`：给定场景标题+前情 → 写该场景叙述（叙事能力）
- `sft_dse_choice.jsonl`：给定场景叙述 → 选一个行动（规划能力）
- `dse_dialogue.jsonl`：抽出 choices 里的**引号台词**（对话语料）

    python tools/export_dse_corpus.py --root G:/repos/dict-scene-engine
"""
from __future__ import annotations

import argparse, hashlib, json, re, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

QUOTE_RE = re.compile(r"[「“\"]([^」”\"]{6,120})[」”\"]")


def grams(text: str, n: int = 8) -> set[str]:
    s = "".join(str(text).split()).lower()
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=r"G:\repos\dict-scene-engine")
    args = ap.parse_args()

    try:
        import yaml
    except ImportError:
        print("需要 pyyaml", file=sys.stderr)
        return 2

    content = Path(args.root) / "content"
    if not content.is_dir():
        print(f"缺 content：{content}", file=sys.stderr)
        return 2

    frozen = ROOT / "eval" / "eval_frozen_v1.jsonl"
    fz: set[str] = set()
    if frozen.is_file():
        for line in frozen.read_text("utf-8").splitlines():
            if line.strip():
                fz |= grams(json.loads(line).get("text", ""))

    scenes_rows, narrate, choose, dialogue = [], [], [], []
    dropped = Counter()
    for path in sorted(content.glob("*.yml")):
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception:
            dropped["yaml_error"] += 1
            continue
        pack = (doc.get("pack") or {}).get("id") or path.stem
        for scene_id, scene in (doc.get("scenes") or {}).items():
            if not isinstance(scene, dict):
                continue
            title = str(scene.get("title") or scene_id)
            text = str(scene.get("text") or "").strip()
            extra = str(scene.get("extraText") or "").strip()
            body = (text + ("\n" + extra if extra else "")).strip()
            choices = [c for c in (scene.get("choices") or []) if isinstance(c, dict)
                       and str(c.get("text", "")).strip()]
            mode = str(scene.get("mode") or "normal")

            scenes_rows.append({
                "pack": pack, "scene_id": scene_id, "title": title,
                "text": body, "mode": mode,
                "choices": [{"text": str(c["text"]).strip(),
                             "do": c.get("do") or {}, "goto": c.get("goto", ""),
                             "if": c.get("if", "")} for c in choices],
                "onEnter": scene.get("onEnter") or {},
                "source_file": path.name,
            })

            if not body:
                dropped["empty_text"] += 1
                continue
            if grams(body) & fz:
                dropped["frozen_overlap"] += 1
                continue

            # 1) 叙事：给标题 → 写场景正文
            if len(body) >= 20:
                narrate.append({
                    "messages": [
                        {"role": "system", "content": "你是中文互动小说的叙述者，写场景正文，不加解释。"},
                        {"role": "user", "content": f"内容包：{pack}\n场景标题：{title}\n写这个场景的叙述：\n"},
                        {"role": "assistant", "content": body},
                    ],
                    "task": "scene_narrate", "domain": "interactive_fiction",
                    "lineage": {
                        "seed_id": hashlib.sha256(f"{pack}:{scene_id}".encode()).hexdigest()[:12],
                        "gen_model": "human-author", "gen_version": "export_dse_corpus-2026-12-07",
                        "source_repo": "dict-scene-engine",
                        "filter_verdicts": ["pack_content", "frozen_eval_overlap=0"],
                    },
                })
            # 2) 行动：给叙述 → 选一个选项（只取第一个 = 作者默认路径）
            if choices and len(body) >= 20:
                choose.append({
                    "messages": [
                        {"role": "system", "content": "你是互动小说的玩家，只输出一条行动命令。"},
                        {"role": "user", "content": f"{body[:400]}\n你选择：\n"},
                        {"role": "assistant", "content": str(choices[0]["text"]).strip()},
                    ],
                    "task": "scene_choose", "domain": "interactive_fiction",
                    "lineage": {
                        "seed_id": hashlib.sha256(f"{pack}:{scene_id}:c0".encode()).hexdigest()[:12],
                        "gen_model": "human-author", "gen_version": "export_dse_corpus-2026-12-07",
                        "source_repo": "dict-scene-engine",
                        "filter_verdicts": ["author_default_path", "frozen_eval_overlap=0"],
                    },
                })
            # 3) 对话：抽引号台词
            for quote in QUOTE_RE.findall(body):
                q = quote.strip()
                if len(q) < 6 or grams(q) & fz:
                    continue
                dialogue.append({
                    "scene": f"{pack}:{scene_id}", "speaker_scene": title, "line": q,
                })

    def dump(name: str, rows) -> Path:
        p = ROOT / "data" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", encoding="utf-8") as handle:
            for r in rows:
                handle.write(json.dumps(r, ensure_ascii=False) + "\n")
        return p

    dump("dse_scenes.jsonl", scenes_rows)
    dump("sft_dse_narrate.jsonl", narrate)
    dump("sft_dse_choice.jsonl", choose)
    dump("dse_dialogue.jsonl", dialogue)

    manifest = {
        "generated_at": "2026-12-07",
        "source": str(content),
        "packs": len({r["pack"] for r in scenes_rows}),
        "scenes": len(scenes_rows),
        "total_chars": sum(len(r["text"]) for r in scenes_rows),
        "narrate_rows": len(narrate),
        "choice_rows": len(choose),
        "dialogue_lines": len(dialogue),
        "modes": dict(Counter(r["mode"] for r in scenes_rows)),
        "dropped": dict(dropped),
        "note": "此前只提 16 对偏好就放过整个内容工程，是重大遗漏；这里把 589 场景/11.2 万字全部导出",
    }
    (ROOT / "data" / "dse_export_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
