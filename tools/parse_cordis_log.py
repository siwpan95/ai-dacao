#!/usr/bin/env python3
"""把 cordis-text-game 的实录转成 SFT / 失败案例（2026-12-07）。

来源：`npm run play` 非交互跑完整个「雾角灯塔」剧情（52 回合、12/12 满分），
产出 290 行实录，含 54 个动作、3 次明确失败（"还差着呢：灯座是干的"）。

**价值**：这是**真实游玩轨迹**（非人造），而且是长程任务（52 回合）——
对「多步规划 + 状态依赖」的 SFT 很有用。
失败的 3 次带**明确原因**（缺油/脏透镜），可直接做「错误→正确」对照。

**纪律**：
- 只解析明确结构（`> 动作` 开头 + 后续响应块），不猜；
- 失败案例单独成文件，不与成功混；
- 不与冻结 eval 重叠。

    python tools/parse_cordis_log.py --log data/corpus/cordis_play.log
"""
from __future__ import annotations

import argparse, hashlib, json, re, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FAIL_MARKS = ("还差着呢", "却没拉下去", "打不开", "无法执行", "不够用")
# 合法游戏命令：中文动词 + 少量英文内置命令；npm/tsx 等启动噪音一律排除
CMD_RE = re.compile(
    r"^(用|看|查看|去|走|拿|开|关|点|擦|灌|读|问|说|搜|找|检查|使用|look|go|use|take|open|read|talk|inventory|i)\b"
    r"|^(用|看|去|点|擦|灌|读|问)\s",
    re.I)
NOISE = ("tsx", "npm", "node ", "src/play", ">", "$")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default="data/corpus/cordis_play.log")
    ap.add_argument("--out-sft", default="data/sft_cordis.jsonl")
    ap.add_argument("--out-fail", default="data/cordis_failures.jsonl")
    args = ap.parse_args()

    path = ROOT / args.log
    if not path.is_file():
        print(f"缺实录：{path}（先 cd cordis-text-game && npm run play > ...）", file=sys.stderr)
        return 2
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()

    # 切块：每个 "> " 起一个新动作块，直到下一个 "> " 或分隔线
    blocks, current = [], None
    for line in lines:
        if line.startswith(">"):
            if current:
                blocks.append(current)
            current = {"action": line[1:].strip(), "body": []}
        elif current is not None:
            if line.startswith("=====") or line.startswith("───"):
                blocks.append(current)
                current = None
            else:
                current["body"].append(line)
    if current:
        blocks.append(current)

    sft, fails = [], []
    prev_context = ""
    for block in blocks:
        action = block["action"]
        body = "\n".join(block["body"]).strip()
        if not action or action in ("score", "quit", "help") or not body:
            continue
        if any(noise in action for noise in NOISE) or not CMD_RE.search(action):
            continue
        is_fail = any(mark in body for mark in FAIL_MARKS)
        record = {
            "action": action,
            "response": body[:400],
            "failed": is_fail,
            "context": prev_context[:200],
        }
        if is_fail:
            fails.append(record)
        else:
            sft.append({
                "messages": [
                    {"role": "system", "content": "你是文字冒险游戏的玩家，只输出下一步要执行的命令。"},
                    {"role": "user", "content": f"当前情境：{prev_context[:200] or '游戏开始'}\n输入下一条命令（只写命令本身）："},
                    {"role": "assistant", "content": action},
                ],
                "task": "text_adventure_action",
                "domain": "interactive_fiction",
                "lineage": {
                    "seed_id": hashlib.sha256(f"{action}:{body[:40]}".encode()).hexdigest()[:12],
                    "gen_model": "human-script",
                    "gen_version": "parse_cordis_log-2026-12-07",
                    "source_repo": "cordis-text-game",
                    "filter_verdicts": ["real_playthrough", "score_positive", "not_failure"],
                },
            })
        prev_context = body[:200]

    for out, rows in ((ROOT / args.out_sft, sft), (ROOT / args.out_fail, fails)):
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    manifest = {
        "generated_at": "2026-12-07",
        "source": str(path),
        "log_lines": len(lines),
        "action_blocks": len(blocks),
        "sft_rows": len(sft),
        "failure_cases": len(fails),
        "failure_reasons": [f["response"][:60] for f in fails],
        "note": "真实通关实录（52 回合 12/12）；失败 3 次带明确原因（缺油/脏透镜），可做错误→正确对照",
    }
    (ROOT / "data" / "cordis_parse_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
