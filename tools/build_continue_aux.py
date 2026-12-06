#!/usr/bin/env python3
"""从 guji_puller 语料造辅助域 continue 样本（2026-12-06）。

背景：本仓 `packages/write/正文`（submodule）未检出，现有语料全是 28 字单句，
`continue` 任务 0 条。`guji_puller` 有段落级中文（1008 篇，中位 205 字）。

**纪律（P1-5 生成域定位）**：
- 这是**文史域**语料，与小说目标域不同 → 单独文件 `data/sft_continue_aux.jsonl`，
  每条标 `domain=culture/history`，**不混入主训练集 sft_v1.jsonl**；
- 只用于验证「段落级 continue 管道通」，是否入库由人决定；
- 与 eval_frozen_v1 8-gram 门禁；剔除含图片链接/HTML 残留的篇目。

    python tools/build_continue_aux.py
"""
from __future__ import annotations

import argparse, glob, hashlib, json, re, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUJI = Path(r"G:\repos\guji_puller")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

INSTRUCTION = "续写下面这段文字的下一句，保持文言语感与叙述节奏，只输出续写的句子。"


def grams(text: str, n: int = 8) -> set[str]:
    s = "".join(str(text).split()).lower()
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def clean_md(text: str) -> str:
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)      # 图片
    text = re.sub(r"^>.*$", "", text, flags=re.M)          # 引用块（来源/序号）
    text = re.sub(r"^#+.*$", "", text, flags=re.M)         # 标题
    text = re.sub(r"^\s*---+\s*$", "", text, flags=re.M)   # 分隔线
    return re.sub(r"\n{2,}", "\n", text).strip()


def split_sent(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"(?<=[。！？；])", text) if p.strip()]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=200)
    ap.add_argument("--out", default="data/sft_continue_aux.jsonl")
    args = ap.parse_args()

    if not GUJI.is_dir():
        print(f"缺 guji_puller：{GUJI}", file=sys.stderr)
        return 2
    frozen = ROOT / "eval" / "eval_frozen_v1.jsonl"
    fz: set[str] = set()
    if frozen.is_file():
        for line in frozen.read_text("utf-8").splitlines():
            if line.strip():
                fz |= grams(json.loads(line).get("text", ""))

    files = sorted(glob.glob(str(GUJI / "1910-1917" / "markdown" / "*.md")))
    out, dropped, domains = [], Counter(), Counter()
    for path in files:
        if len(out) >= args.max:
            break
        raw = Path(path).read_text(encoding="utf-8", errors="replace")
        text = clean_md(raw)
        if len(text) < 120:
            dropped["too_short"] += 1
            continue
        sents = [s for s in split_sent(text) if not re.search(r"^[\[\(（]|^\d{4}|^民国|^一九|^注[释释]|^胡适\s*记", s)]
        if len(sents) < 3:
            dropped["too_few_sentences"] += 1
            continue
        # 取倒数第 2 节作答案（末节多为日期/落款/注释），前文作上下文
        cut = max(1, len(sents) - 2)
        head, tail = "".join(sents[:cut]), sents[cut]
        if len(head) < 60 or not (15 <= len(tail) <= 120):
            dropped["bad_split"] += 1
            continue
        if re.search(r"\d{4}|民国|星期|页|卷[一二三四五六七八九十]", tail):
            dropped["tail_not_prose"] += 1
            continue
        if grams(head) & fz:
            dropped["frozen_overlap"] += 1
            continue
        out.append({
            "messages": [
                {"role": "system", "content": "你是中文写作助手，回答简洁、只给要求的内容。"},
                {"role": "user", "content": f"{INSTRUCTION}\n\n{head}"},
                {"role": "assistant", "content": tail},
            ],
            "task": "continue",
            "domain": "culture/history",
            "lineage": {
                "seed_id": hashlib.sha256(head.encode()).hexdigest()[:12],
                "gen_model": "human",
                "gen_version": "build_continue_aux-2026-12-06",
                "source_repo": "guji_puller",
                "source_file": Path(path).name,
                "filter_verdicts": ["domain=culture/history", "frozen_eval_overlap=0", "md_cleaned"],
            },
        })
        domains["culture/history"] += 1

    target = ROOT / args.out
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for item in out:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    manifest = {
        "generated_at": "2026-12-06",
        "rows": len(out),
        "domain": dict(domains),
        "dropped": dict(dropped),
        "source": "guji_puller 1910-1917（胡适《藏晖室札记》）",
        "discipline": "文史域，独立文件，不混入主训练集 sft_v1.jsonl；入库由人决定",
        "purpose": "验证段落级 continue 管道（主集 continue=0 的替代证明）",
    }
    (ROOT / "data" / "sft_continue_aux.manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
