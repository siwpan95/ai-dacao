#!/usr/bin/env python3
"""从抓取的小说语料造目标域 continue 样本（2026-12-06，P0-2）。

区别 `build_continue_aux.py`（guji_puller 文史域、独立不混主集）：
本脚本用的 corpus 是**小说/志怪域**（聊斋等），与 ai-dacao 的内容域一致，
因此产出可进主训练集 `sft_v2`。

切法（针对文言/半文言小说）：
- 按 `。！？` 切句；正文段落间以换行分段；
- 上下文取前 k 句（≥80 字），答案取紧随其后的 1 句（12–120 字）；
- 答案过滤：不含日期/卷次/注释标记，不以括注开头（聊斋篇末常有「异史氏曰」，一并剔除）。

    python tools/build_continue_prose.py --book lzzy --max 500
"""
from __future__ import annotations

import argparse, hashlib, json, re, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
INSTRUCTION = "续写下面这段小说的下一句，保持人称、语气与画面感，只输出续写的句子。"

BAD_TAIL = re.compile(r"^\s*[\[\(（]|异史氏曰|^\d|^卷|^注|^\s*$")
# 版本考据/序跋段落（聊斋开篇多为此类）：含刻本、抄本、目录、页码、出版年等术语。
EDITORIAL = re.compile(
    r"刻本|抄本|印本|活字|影印|卷[一二三四五六七八九十]|目录|页|出版|书局|书馆|"
    r"校注|评注|合刻|翻印|通行本|青柯亭|铸雪斋|赵本|何注|吕注|序言|后记|跋\b")
# 叙事特征：人物动作/对话标记，用于确认是正文而非考据
NARRATIVE = re.compile(r"曰|生|女|翁|姬|客|忽|遂|乃|遂|视|闻|见|问|笑|怒|泣")


def is_prose(paragraph: str) -> bool:
    if EDITORIAL.search(paragraph):
        return False
    hits = len(NARRATIVE.findall(paragraph))
    return hits >= 3 and hits / max(1, len(paragraph)) > 0.02


def grams(text: str, n: int = 8) -> set[str]:
    s = "".join(str(text).split()).lower()
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def prose_of(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace")
    # 首行是「篇名_聊斋志异_虚阁网」，去掉
    lines = [l.strip() for l in raw.splitlines() if l.strip()]
    lines = [l for l in lines if not l.endswith("_虚阁网") and "虚阁网" not in l]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--book", default="lzzy")
    ap.add_argument("--max", type=int, default=500)
    ap.add_argument("--out", default="data/sft_continue_prose.jsonl")
    args = ap.parse_args()

    corpus = ROOT / "data" / "corpus" / args.book
    files = sorted(corpus.glob("*.txt")) if corpus.is_dir() else []
    if not files:
        print(f"缺语料：{corpus}（先跑 tools/crawl_corpus.py）", file=sys.stderr)
        return 2

    frozen = ROOT / "eval" / "eval_frozen_v1.jsonl"
    fz: set[str] = set()
    if frozen.is_file():
        for line in frozen.read_text("utf-8").splitlines():
            if line.strip():
                fz |= grams(json.loads(line).get("text", ""))

    out, dropped = [], Counter()
    for path in files:
        if len(out) >= args.max:
            break
        text = prose_of(path)
        for para in [p for p in text.split("\n") if len(p) >= 120]:
            if not is_prose(para):
                dropped["not_prose_editorial"] += 1
                continue
            sents = [s.strip() for s in re.split(r"(?<=[。！？])", para) if s.strip()]
            if len(sents) < 4:
                dropped["too_few_sentences"] += 1
                continue
            # 取中段：答案不取末句（常是「异史氏曰」或收尾议论）
            idx = min(len(sents) - 2, max(2, len(sents) // 2))
            head = "".join(sents[:idx])
            tail = sents[idx]
            if len(head) < 80 or not (12 <= len(tail) <= 120) or BAD_TAIL.search(tail):
                dropped["bad_window"] += 1
                continue
            if grams(head) & fz or grams(tail) & fz:
                dropped["frozen_overlap"] += 1
                continue
            out.append({
                "messages": [
                    {"role": "system", "content": "你是中文小说写作助手，回答简洁、只给要求的内容。"},
                    {"role": "user", "content": f"{INSTRUCTION}\n\n{head}"},
                    {"role": "assistant", "content": tail},
                ],
                "task": "continue",
                "domain": "zhiguai",
                "lineage": {
                    "seed_id": hashlib.sha256(head.encode()).hexdigest()[:12],
                    "gen_model": "human",
                    "gen_version": "build_continue_prose-2026-12-06",
                    "source_repo": "ai-dacao/data/corpus",
                    "source_file": path.name,
                    "filter_verdicts": ["domain=zhiguai", "frozen_eval_overlap=0", "public_domain"],
                },
            })
            if len(out) >= args.max:
                break

    target = ROOT / args.out
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for item in out:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    manifest = {
        "generated_at": "2026-12-06", "rows": len(out), "domain": "zhiguai",
        "source": f"data/corpus/{args.book}（公版小说，{len(files)} 章）",
        "dropped": dict(dropped),
        "note": "目标域（志怪），可进主训练集 sft_v2；与 guji_puller 文史域严格分开",
    }
    (ROOT / "data" / "sft_continue_prose.manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
