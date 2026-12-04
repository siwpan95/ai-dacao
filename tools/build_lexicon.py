#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从语料自动生成高频词表，给规则版补覆盖。

### 为什么不是「用 BPE 做报警器」

上一轮我写过「用 BPE 词表替规则词表做覆盖率统计」。这句是错的：
BPE 是字节级，**几乎不会 OOV** —— 用它做报警器，报警器永远不响。

正确的用法是反过来：**用 BPE 从语料里切出高频词，补进规则版的词典**。
规则版现在只认 ~300 个单字，而语料里有大量高频多字词（`机器` / `茶水` / `对齐`），
这些词认不出，才会让 40% 的字落 UNK。

### 词性怎么定（不猜）

按「词的末字词性」推断，并**记录推断依据**：

| 末字 | 词性 | 例 |
|---|---|---|
| 名词字（子/儿/头/人/门…） | `n` | 机器、册子 |
| 动词字（走/说/看/放…） | `v` | 对齐、打开 |
| 其他 | `n`（默认） | — |

这不是「准确标注」，是「让这个词不再落 UNK」。词表里记 `source=auto`，
方便以后区分「手工确认」与「自动推断」。

    python tools/build_lexicon.py
    python tools/build_lexicon.py --top 3000 --min-freq 3
    python tools/build_lexicon.py --json

产出 `output/lexicon/auto_lexicon.json`（不入库）。
"""
from __future__ import annotations

import argparse
import collections
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))
sys.path.insert(0, str(ROOT / "tools"))

from paixu.textpipe.annotate import LEXICON as RULE_LEXICON  # noqa: E402
from paixu.textpipe.annotate import NUMERAL, PUNCT  # noqa: E402
from paixu.textgen.tokenizer import get_tokenizer  # noqa: E402
from textfilters import is_narrative_line, is_narrative_name  # noqa: E402

DEFAULT_VOCAB = ROOT / "output" / "tokenizer" / "qwen2-1.5b-tokenizer.json"

# 末字 → 词性。只收「明确倾向」的字，其余走默认 n
NOUN_TAIL = set("子儿头人手门屋案窗灯院墙口墨纸字话纹玉兰书册页笔桌地面山河水火风天云")
VERB_TAIL = set("走说看写放拿翻抄问答坐站蹲推开关起落升降拿放压按递接扔捡踢踩跑跳")


def corpus_texts(limit: int = 60) -> list[str]:
    texts = []
    for path in sorted((ROOT / "packages" / "write").rglob("*.md")):
        if "正文" not in path.parts or not is_narrative_name(path):
            continue
        raw = path.read_text("utf-8-sig", errors="ignore")
        kept = [line for line in raw.splitlines() if is_narrative_line(line)]
        if kept:
            texts.append("\n".join(kept))
        if len(texts) >= limit:
            break
    return texts


def guess_pos(word: str) -> tuple[str, str]:
    """返回 (词性, 依据)。依据写清楚，方便以后审计自动推断的可靠性。"""
    if not word:
        return "n", "empty"
    tail = word[-1]
    if tail in VERB_TAIL:
        return "v", f"末字「{tail}」是动词字"
    if tail in NOUN_TAIL:
        return "n", f"末字「{tail}」是名词字"
    return "n", "默认（无明确依据）"


def build(texts: list[str], top: int, min_freq: int) -> dict:
    tokenizer = get_tokenizer(str(DEFAULT_VOCAB))
    counter: collections.Counter = collections.Counter()
    single = collections.Counter()

    # 先统计 token id 的频率，再只对需要的 id 做 decode ——
    # `tokenizer.tokens[id]` 存的是**字节映射字符**（`ĺ¤©` 之类），
    # 不是真中文，直接按汉字的 Unicode 区间筛会一个都筛不出来（实测唯一词数 0）。
    id_freq: collections.Counter = collections.Counter()
    for text in texts:
        for token_id in tokenizer.encode(text):
            id_freq[token_id] += 1

    for token_id, freq in id_freq.most_common(top * 4):
        piece = tokenizer.decode([token_id]).replace("\u0120", " ").strip()
        if not piece:
            continue
        # 只收 1–4 字的中文：单字补进规则词典，2–4 字是候选词
        if not (1 <= len(piece) <= 4) or not all("\u4e00" <= char <= "\u9fff" for char in piece):
            continue
        if len(piece) == 1:
            single[piece] += freq
        else:
            counter[piece] += freq

    # 单字也要收：Qwen2 对中文基本「一字一 token」，多字 token 极少
    # （实测 60 篇语料里唯一多字词 0 条、唯一单字 1,910 条）。
    # 规则版手写词典只有 ~300 字，缺口就在这里。
    merged = counter + single
    entries = []
    skipped_known = 0
    for word, freq in merged.most_common(top * 2):
        if len(entries) >= top or freq < min_freq:
            break
        # **只补规则词典没有的字**。实测不排会出事：`的`/`一`/`我`/`是`/`不`/`了`
        # 这些规则版本来就有正确标签（助词/数词/代词），自动词表会把它们覆盖成 `n`。
        # 自动推断不如手写的 300 字可靠，已有的必须以规则版为准。
        # 数词与标点也必须排除：`两`/`十` 不在 LEXICON 里但在 NUMERAL 里，
        # 自动词表若不排除会把它们标成名词，直接破坏「数量短语」的识别。
        if word in RULE_LEXICON or word in NUMERAL or word in PUNCT:
            skipped_known += 1
            continue
        pos, reason = guess_pos(word)
        entries.append({"word": word, "pos": pos, "freq": freq,
                        "source": "auto", "reason": reason})

    return {
        "vocab": str(DEFAULT_VOCAB),
        "corpus_docs": len(texts),
        "unique_words": len(counter),
        "unique_chars": len(single),
        "skipped_known": skipped_known,
        "entries": entries,
        "top_chars": single.most_common(20),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--top", type=int, default=3000)
    parser.add_argument("--min-freq", type=int, default=3)
    parser.add_argument("--out", default=str(ROOT / "output" / "lexicon"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if not DEFAULT_VOCAB.is_file():
        print(f"词表不存在：{DEFAULT_VOCAB}\n先跑 python tools/fetch_tokenizer.py", file=sys.stderr)
        return 2

    texts = corpus_texts()
    if not texts:
        print("没有正文语料", file=sys.stderr)
        return 2

    data = build(texts, args.top, args.min_freq)
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    target = out / "auto_lexicon.json"
    target.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    if args.json:
        print(json.dumps({k: v for k, v in data.items() if k != "entries"},
                         ensure_ascii=False, indent=1))
    else:
        print(f"语料 {data['corpus_docs']} 篇   唯一多字词 {data['unique_words']:,}   "
              f"唯一单字 {data['unique_chars']:,}")
        print(f"取 top {args.top}（频率 ≥ {args.min_freq}）→ 实际入库 {len(data['entries']):,} 条")
        print(f"写到 {target}")
        print("\n前 12 条：")
        for item in data["entries"][:12]:
            print(f"  {item['word']:<6} {item['pos']}  频 {item['freq']:>4}  {item['reason']}")
        pos_count = collections.Counter(item["pos"] for item in data["entries"])
        print(f"\n词性分布：{dict(pos_count)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
