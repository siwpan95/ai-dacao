#!/usr/bin/env python3
"""把小说文本转成 dse 剧情包（2026-12-07）。

范式来源：`dict-scene-engine/content/hushi.yml` —— 胡适日记被改写成互动剧情：
原文第一人称「Pocono 山顶…」，改成第二人称叙事，并抽出两条对立的**状态轴**
（`toleration` 容忍 / `independence` 独立），每个抉择给一条轴 +1。
那句"你要借的是宗教，要杀的是悲。这两件事，本不相干"是**对文本的解读**，
不是日记原文——这正是"文本 → 机制"的关键动作。

本脚本只用**规则**（不调模型）做三件事：
1. 把 good 小说片段改成第二人称（"他/她"→"你"，保留原句）；
2. 每段切出一个场景，末尾给 2 个抉择（沿/避），各自给一条状态轴 +1；
3. 输出合法 yml，可直接 `dse check` / `dse play --entry`。

**不假装理解语义**：抉择文案是模板化的（"迎上去"/"退一步"），状态轴固定两条
（`approach` / `withdraw`）。它生成的是**可跑的轨迹**，不是文学再创作——
后者需要模型，留给后续。

    python tools/text2dse_pack.py --limit 20
"""
from __future__ import annotations

import argparse, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(r"G:\repos\dict-scene-engine\content\auto-novel.yml")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SECOND_PERSON = [
    # 只把叙述者"我"改成"你"；"他/她"是故事里的第三方，必须保留
    (re.compile(r"我(?=[问说想看做走站坐听讲读写]|们?)"), "你"),
]


def to_second_person(text: str) -> str:
    text = SECOND_PERSON[0][0].sub("你", text)
    return text.replace("你们", "你").replace("你我", "你")


def yaml_str(text: str, indent: int = 6) -> str:
    """块标量输出：避免引号转义问题。"""
    pad = " " * indent
    lines = [f"{pad}{line}" if line else pad for line in text.splitlines()]
    return "|\n" + "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="data/train.jsonl")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()

    src = ROOT / args.source
    if not src.is_file():
        print(f"缺语料：{src}", file=sys.stderr)
        return 2
    rows = [json.loads(l) for l in src.read_text("utf-8").splitlines() if l.strip()]
    good = [r for r in rows if r.get("label") == "good" and len(r.get("text", "")) >= 24]
    if not good:
        print("没有可用 good 文本", file=sys.stderr)
        return 2

    picked = good[: args.limit]
    scenes = []
    for idx, row in enumerate(picked, 1):
        raw = str(row["text"]).strip()
        text = to_second_person(raw)
        nxt = f"n{idx + 1:03d}" if idx < len(picked) else "n-end"
        scenes.append(f"""  n{idx:03d}:
    title: 第 {idx} 幕
    text: {yaml_str(text)}
    choices:
      - text: 迎上去。
        do: {{ 'approach': 1 }}
        goto: {nxt}
      - text: 退一步。
        do: {{ 'withdraw': 1 }}
        goto: {nxt}""")

    scenes.append("""  n-end:
    title: 尾声
    text: |
      你停在最后一幕的边上。走近 {approach} 次，退开 {withdraw} 次。
      故事没有给答案，只留下你站过的位置。
    choices:
      - text: 合上书。
        goto: n-end""")

    doc = f"""# 自动生成：tools/text2dse_pack.py（{len(picked)} 幕）
# 来源：ai-dacao data/train.jsonl 的 good 小说片段
# 范式：hushi.yml —— 第二人称 + 两条状态轴（approach/withdraw）+ 每幕二选一
pack:
  id: auto-novel
  name: 自动剧情包
  entry: n001
  description: 由小说片段自动转换的互动剧情（规则生成，非模型再创作）
  author: ai-dacao
  version: 0.1.0
  modes: []

scenes:
{chr(10).join(scenes)}
"""
    out = Path(args.out)
    out.write_text(doc, encoding="utf-8")
    manifest = {
        "generated_at": "2026-12-07",
        "source": str(src),
        "scenes": len(picked) + 1,
        "out": str(out),
        "note": "第二人称改写 + 两轴状态（approach/withdraw），抉择文案模板化；语义再创作需模型",
    }
    (ROOT / "data" / "text2dse_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
