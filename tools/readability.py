#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可读性指标：判断「这段文本像不像人写的」。

### 为什么需要它

`val loss` 是「预测下一个字的准确率」，不是「写得好不好」。
10 epoch 时 val 从 2.934 微升到 2.941，肉眼看不出差别 ——
说明这个数已经不能指导「该怎么调」了。

这里用五个可量化的指标，直接对着「读起来怎么样」：

| 指标 | 衡量什么 | 好的方向 |
|---|---|---|
| 括号密度 | 排版噪音占比 | 越低越好 |
| 3-gram 重复率 | 车轱辘话 | 越低越好 |
| 平均句长 | 句子是否成型 | 8–25 字 |
| 实词比例 | 有没有实际内容 | 越高越好 |
| 标点完整率 | 句子有没有收尾 | 越高越好 |

    python tools/readability.py --text "（他说。）（他写。）"
    python tools/readability.py --file output/lm/sample.txt
    python tools/readability.py --sample output/lm/a2clean/gpt-6L384D.pt
"""
from __future__ import annotations

import argparse
import collections
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

SENT_END = "。！？…"
PUNCT = set("，。！？；：、…—「」『』“”‘’（）《》〈〉·,.!?;:\"'()")


def ngram_repeat_rate(text: str, n: int = 3) -> float:
    """3-gram 重复率 = 1 - 唯一 3-gram 数 / 总 3-gram 数。"""
    grams = [text[i:i + n] for i in range(max(0, len(text) - n + 1))]
    if not grams:
        return 0.0
    return 1 - len(set(grams)) / len(grams)


def sentences(text: str) -> list[str]:
    parts = re.split(f"[{SENT_END}]", text)
    return [p.strip() for p in parts if p.strip()]


def score(text: str) -> dict:
    cleaned = text.replace("\n", "")
    length = len(cleaned)
    if not length:
        return {"chars": 0, "bracket_density": 0.0, "repeat_3gram": 0.0,
                "avg_sentence": 0.0, "content_ratio": 0.0, "punct_complete": 0.0,
                "dialogue_rate": 0.0}

    brackets = cleaned.count("（") + cleaned.count("）")
    sents = sentences(cleaned)
    avg_len = sum(len(s) for s in sents) / len(sents) if sents else 0.0

    # 实词比例：非标点、非纯虚词的字符占比。用 L1 的规则词性做粗判。
    try:
        from paixu.textpipe.annotate import LEXICON, RuleAnnotator
        from paixu.textpipe.segment import tokenize

        annotator = RuleAnnotator()
        tokens = tokenize(cleaned, "char")
        annotator.pos(tokens)
        content = sum(1 for t in tokens if t.pos in ("n", "v", "a", "m", "q"))
        content_ratio = content / max(len(tokens), 1)
    except Exception:  # noqa: BLE001 - 指标工具不该因为标注模块出问题就崩
        content_ratio = 0.0

    # 标点完整率：句末标点数量 / 句数。
    # 不能用 `s[-1] in SENT_END` —— 上面 re.split 已经把标点吃掉了，
    # 那样算永远是 0（第一版就错在这里，报了个恒零的指标）。
    terminated = len(re.findall(f"[{SENT_END}]", cleaned))
    complete = min(terminated / len(sents), 1.0) if sents else 0.0

    # 对话密度：引号成对出现的次数 / 句数。
    # 加这一项是因为 ctx 从 256 扩到 512 后，模型第一次学会了「对话轮次」——
    # 前五个指标全都看不出来（重复率反而变差），但这是质的提升。
    # 三种引号都要算：模型在中文里会混用直角引号、弯引号和 ASCII 双引号。
    # 第一版只算前两种，结果一条满是 `"你怎么写？"` 的采样被报成「对话 0.000」。
    quotes = (min(cleaned.count("「"), cleaned.count("」"))
              + min(cleaned.count("“"), cleaned.count("”"))
              + cleaned.count('"') // 2)
    dialogue = quotes / len(sents) if sents else 0.0

    return {
        "chars": length,
        "bracket_density": round(brackets / length, 4),
        "repeat_3gram": round(ngram_repeat_rate(cleaned), 4),
        "avg_sentence": round(avg_len, 1),
        "content_ratio": round(content_ratio, 4),
        "punct_complete": round(complete, 4),
        "dialogue_rate": round(dialogue, 4),
    }


def from_checkpoint(path: pathlib.Path, tokens: int = 300, count: int = 5) -> str:
    """从 checkpoint 采样若干段用于评分。

    **必须多采几条合并**：单条采样的起点是随机的，实测同一模型两次采样
    括号密度能差 0.066 对 0.000 —— 单条评分得出什么结论全看运气。
    """
    import subprocess

    result = subprocess.run(
        [sys.executable, "tools/sample_lm.py", "--checkpoint", str(path),
         "--tokens", str(tokens), "--count", str(count)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    lines = [l for l in (result.stdout or "").splitlines()
             if l.strip() and not l.startswith("checkpoint")]
    return "".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--text", default=None)
    parser.add_argument("--file", default=None)
    parser.add_argument("--sample", default=None, help="从 checkpoint 采样后评分")
    parser.add_argument("--tokens", type=int, default=300)
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.text is not None:
        text = args.text
    elif args.file:
        text = pathlib.Path(args.file).read_text(encoding="utf-8", errors="ignore")
    elif args.sample:
        text = from_checkpoint(pathlib.Path(args.sample), args.tokens, args.count)
    else:
        parser.print_help()
        return 2

    stats = score(text)
    if args.json:
        import json

        print(json.dumps(stats, ensure_ascii=False, indent=1))
    else:
        print(f"样本 {stats['chars']} 字")
        print(f"{'括号密度':<12}{stats['bracket_density']:>8.3f}   越低越好")
        print(f"{'3-gram 重复':<12}{stats['repeat_3gram']:>8.3f}   越低越好")
        print(f"{'平均句长':<12}{stats['avg_sentence']:>8.1f}   8–25 字为宜")
        print(f"{'实词比例':<12}{stats['content_ratio']:>8.3f}   越高越好")
        print(f"{'标点完整率':<12}{stats['punct_complete']:>8.3f}   越高越好")
        print(f"{'对话密度':<12}{stats['dialogue_rate']:>8.3f}   越高越好（有对话能力）")
        if args.sample:
            print(f"\n采样文本：\n{text[:300]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
