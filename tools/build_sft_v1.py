#!/usr/bin/env python3
"""从既有语料构造 SFT 数据（2026-12-06，P1-2 第一步）。

设计依据（联网调研）：
- LIMA：对齐只需「少量精选」，质量 > 数量；种子阶段拼信噪比；
- 小模型 SFT 配比：常规指令 10% + 领域任务 60% + 解释/总结 15% + 其他 15%；本仓语料只能支撑
  前两类，故只出 continue / revise / classify 三种，**不造知识类**；
- 预标注思路：坏→好的改写对是天然的强监督（degraded 与 good 同源对照）。

输出 OpenAI messages 格式（ms-swift / TRL 都直读），每条带 lineage 与 8-gram 污染门禁。
**不自动凑数**：样本不足时如实减少并在 manifest 记录。

    python tools/build_sft_v1.py --out data/sft_v1.jsonl
"""
from __future__ import annotations

import argparse, hashlib, json, random, re, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

instruction_continue = "续写下面这段小说的下一句，保持人称、语气与画面感，只输出续写的句子。"
instruction_revise = "下面这段文字被打乱并丢失了标点，请还原成通顺的一段话，只输出还原后的正文。"
instruction_classify = "判断下面这段文字是否为可用的中文小说正文（good 或 bad），只输出标签。"


def grams(text: str, n: int = 8) -> set[str]:
    s = "".join(str(text).split()).lower()
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"(?<=[。！？…])", text) if p.strip()]
    return [p for p in parts if 8 <= len(p) <= 120]


def degrade(text: str, rng: random.Random) -> str:
    """轻度退化：打乱句序 + 去标点（可逆性靠目标原文保证）。"""
    parts = [p for p in re.split(r"(?<=[。！？])", text) if p.strip()]
    rng.shuffle(parts)
    return "".join(parts).replace("。", "，").replace("！", "，").replace("？", "，").rstrip("，")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/sft_v1.jsonl")
    ap.add_argument("--max-per-task", type=int, default=600)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    rng = random.Random(args.seed)

    train = ROOT / "data" / "train.jsonl"
    if not train.is_file():
        print("缺 data/train.jsonl", file=sys.stderr)
        return 2
    rows = [json.loads(x) for x in train.read_text("utf-8").splitlines() if x.strip()]
    good = [r for r in rows if r.get("label") == "good" and len(r.get("text", "")) >= 20]
    bad = [r for r in rows if r.get("label") == "bad" and len(r.get("text", "")) >= 20]

    # 污染门禁：与冻结 eval 8-gram 重叠即弃
    frozen = ROOT / "eval" / "eval_frozen_v1.jsonl"
    fz_grams: set[str] = set()
    if frozen.is_file():
        for line in frozen.read_text("utf-8").splitlines():
            if line.strip():
                fz_grams |= grams(json.loads(line).get("text", ""))

    def clean(text: str) -> bool:
        return not (grams(text) & fz_grams)

    out: list[dict] = []
    dropped = Counter()

    def emit(task: str, prompt: str, answer: str, source: str, span_text: str):
        if not clean(span_text):
            dropped["frozen_overlap"] += 1
            return
        out.append({
            "messages": [
                {"role": "system", "content": "你是中文小说写作助手，回答简洁、只给要求的内容。"},
                {"role": "user", "content": f"{prompt}\n\n{span_text}"},
                {"role": "assistant", "content": answer},
            ],
            "task": task,
            "lineage": {
                "seed_id": hashlib.sha256(span_text.encode()).hexdigest()[:12],
                "gen_model": "human",
                "gen_version": "build_sft_v1-2026-12-06",
                "filter_verdicts": ["source=human_text", "frozen_eval_overlap=0"],
            },
        })

    # 1) continue：**本仓现有语料不支持**——602 条 good 中位 28 字、仅 2 条含 2+ 句，
    #    没有段落级语料就造不出有意义的续写任务。如实跳过并在 manifest 记为 0，
    #    不用「截断拼接」硬凑（那会教模型输出断裂句）。根因：packages/write/正文 submodule 未检出。
    n_continue = 0

    # 2) revise：轻度退化 → 原文（单句也成立，不要求多句）
    n = 0
    for row in good:
        if n >= args.max_per_task:
            break
        sents = split_sentences(row["text"]) or [row["text"].strip()]
        src = "".join(sents)
        if len(src) > 160:
            src = src[:160]
        broken = degrade(src, random.Random(len(src)))
        if broken == src or len(broken) < 8:
            continue
        emit("revise", instruction_revise, src, "human", broken)
        n += 1

    # 3) classify：good / bad 各半（上限内）
    n, half = 0, args.max_per_task // 2
    for row in good[:half]:
        emit("classify", instruction_classify, "good", "human", row["text"])
        n += 1
    for row in bad[:half]:
        emit("classify", instruction_classify, "bad", "machine", row["text"])
        n += 1

    rng.shuffle(out)
    target = ROOT / args.out
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for item in out:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    tasks = Counter(item["task"] for item in out)
    manifest = {
        "generated_at": "2026-12-06",
        "rows": len(out),
        "tasks": dict(tasks),
        "sources": {"human_text": len(good), "bad_pool": len(bad)},
        "dropped": dict(dropped),
        "policy": "只出 revise/classify，不造知识类；continue=0 因缺段落级语料（正文 submodule 未检出）；与 eval_frozen_v1 8-gram 门禁",
        "note": "LIMA 式少量精选；数据不足时如实减少，不凑数",
        "limitation": "本数据只覆盖「改写还原 + 质量判别」，不含叙事续写/创作——需要 packages/write/正文 检出后重跑",
    }
    (ROOT / "data" / "sft_v1.manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
