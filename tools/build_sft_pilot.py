#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从自有语料生成 SFT pilot 数据（路线 A 的零模型子集）。

### 只做两类任务，为什么

元宝的路线 A 说「306M 档只出格式类/抽取类/续写类草稿，知识类一律不生成」。
本脚本更保守：**只用规则，不用模型**，先造两类：

| 任务 | 怎么来 | 依赖 |
|---|---|---|
| `continue` | 相邻两句：给上句（input），要下句（output） | 零依赖，直接切 |
| `extract` | 用 L2 词性标注抽动词 | 零依赖（规则版 L2） |

`rewrite` / `format` 需要模型改写或模板转换，留给后续 —— 先把契约和 span 可回溯跑通。

### span 必须可回溯

每条记录的 `source.span` 是 `[start, end]` 字符偏移，取自 L1 的 `Sentence.start/end`。
校验器会断言 `owned` 来源必须带 span；`tools/check_span_roundtrip.py` 再验它真能切回原文。

    python tools/build_sft_pilot.py --chapters 3 --limit 200
    python tools/build_sft_pilot.py --out output/sft/pilot.jsonl
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))
sys.path.insert(0, str(ROOT / "tools"))

from paixu.textgen.tokenizer import get_tokenizer  # noqa: E402
from paixu.textpipe.provider import get_provider, run_provider  # noqa: E402
from paixu.textpipe.segment import build_document  # noqa: E402
from paixu.textpipe.sft import SCHEMA_VERSION, make_id  # noqa: E402
from build_lm_corpus import strip_wrapping_brackets  # noqa: E402
from textfilters import is_narrative_line, is_narrative_name  # noqa: E402

BOOK = "蜀山之撼天凡蚁登天路漫漫"
TOKENIZER_HASH = "f7c9b2dba4a296b1"      # output/tokenizer 的 sha256 前 16 位
PIPELINE_COMMIT = "ef6f7d8"


def chapter_files(limit: int, prefer_old_style: bool = True) -> list[pathlib.Path]:
    """取章节文件。

    蜀山正文里有两批格式：
    - `蜀山 卷X-第001-005章` 74 文件 / **465 章** / 括号体占 90.9%（旧版，110 万字）
    - `第726章_...` 16 文件 / 16 章 / 无括号（新版，2.7 万字）

    默认取旧版：它是全书主体，且括号体正好能当「格式类」任务的输入（见 format 任务）。
    """
    root = ROOT / "packages" / "write" / BOOK
    files = [p for p in sorted(root.rglob("*.md"))
             if any("正文" in part for part in p.parts) and is_narrative_name(p)]
    old_style = [p for p in files if p.stem.startswith("蜀山 卷")]
    new_style = [p for p in files if p.stem.startswith("第") and "章" in p.stem[:6]]
    if prefer_old_style and old_style:
        return old_style[:limit]
    return (new_style + old_style)[:limit]


# 元宝第 7 条：单 doc 样本上限，防模板换皮过拟合。
# 旧版一个文件含 5 章（不是 1 章），所以按**文件**计时上限要相应放大；
# 按章算仍是每章约 8 条。
MAX_PER_DOC = 24
SPAN_OVERLAP = 0.8       # 同 doc 下 span 重叠超过这个比例只留一条


def span_overlaps(a: list[int], b: list[int], threshold: float = SPAN_OVERLAP) -> bool:
    """两个区间是否重叠超过阈值（按较短区间的占比算）。"""
    lo = max(a[0], b[0])
    hi = min(a[1], b[1])
    if hi <= lo:
        return False
    shorter = min(a[1] - a[0], b[1] - b[0])
    if shorter <= 0:
        return False
    return (hi - lo) / shorter >= threshold


def build_record(instruction: str, input_text: str, output: str, task_type: str,
                 doc_id: str, span: list[int], provider: str, tokenizer) -> dict:
    """长度必须按 151,643 词表现算 —— 校验器只认这个口径。

    第一版这里写的是 0，被校验器当场抓住（200 条全报「非正数」）。
    这正是「检查器会失败才算检查」的例子。
    """
    prompt_tokens = len(tokenizer.encode(instruction + "\n" + input_text))
    output_tokens = len(tokenizer.encode(output))
    source = {"kind": "owned", "doc_id": doc_id, "span": span,
              "revision": "r1", "license": "MIT"}
    return {
        "schema_version": SCHEMA_VERSION,
        "id": make_id(instruction, input_text, output, source),
        "instruction": instruction,
        "input": input_text,
        "output": output,
        "task_type": task_type,
        "source": source,
        "quality": {"score": 0.0, "gate": "review", "judge_ver": "none",
                    "human_calib_id": ""},
        "provenance": {"pipeline_commit": PIPELINE_COMMIT,
                       "tokenizer_hash": TOKENIZER_HASH,
                       "l0_parity_hash": "unset", "draft_model": "none",
                       "provider": provider},
        "length": {"prompt_tokens": prompt_tokens,
                   "output_tokens": output_tokens,
                   "total_tokens": prompt_tokens + output_tokens},
        "split": "train",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--chapters", type=int, default=3)
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--out", default=str(ROOT / "output" / "sft" / "pilot.jsonl"))
    args = parser.parse_args()

    files = chapter_files(args.chapters)
    if not files:
        print("没有章节文件", file=sys.stderr)
        return 2

    vocab_path = ROOT / "output" / "tokenizer" / "qwen2-1.5b-tokenizer.json"
    if not vocab_path.is_file():
        print(f"词表不存在：{vocab_path}", file=sys.stderr)
        return 2
    tokenizer = get_tokenizer(str(vocab_path))
    provider = get_provider("rule")
    records: list[dict] = []

    for path in files:
        raw = path.read_text("utf-8-sig", errors="ignore")
        # 保留原始偏移：清洗只在拼接语料时做，这里必须用原文才算得出可回溯 span
        document = build_document(raw, line_filter=is_narrative_line)
        run_provider(document, provider, with_chunks=False)
        sentences = list(document.sentences())
        doc_id = path.stem

        # 单 doc 计数与已用 span，用来挡「同一章贡献几十条同句式样本」
        per_doc: dict[str, int] = {}
        used_spans: dict[str, list[list[int]]] = {}

        def can_add(doc: str, span: list[int]) -> bool:
            if per_doc.get(doc, 0) >= MAX_PER_DOC:
                return False
            return not any(span_overlaps(span, other)
                           for other in used_spans.get(doc, []))

        def note_add(doc: str, span: list[int]) -> None:
            per_doc[doc] = per_doc.get(doc, 0) + 1
            used_spans.setdefault(doc, []).append(span)

        for index, sentence in enumerate(sentences):
            if len(records) >= args.limit:
                break

            # continue：给上句要下句。两句都必须够长，否则学的是残句
            if index + 1 < len(sentences):
                nxt = sentences[index + 1]
                span = [sentence.start, nxt.end]
                if (len(sentence.text) >= 8 and len(nxt.text) >= 8
                        and can_add(doc_id, span)):
                    records.append(build_record(
                        "接着上文写下一句，保持同样的语气。",
                        sentence.text, nxt.text, "continue", doc_id,
                        span, "rule", tokenizer))
                    note_add(doc_id, span)

            # format：去掉整句的括号包裹。这是「格式类」任务，正是元宝允许的三类之一。
            # 好处是 input 是**原文切片**（span 可验），output 是确定性规则结果，
            # 不需要模型草稿 —— 相当于把语料的排版问题转成训练信号，而不是当污染洗掉。
            if len(records) >= args.limit:
                break
            body = sentence.text.strip()
            if (body.startswith("（") and body.endswith("）")
                    and len(body) >= 8):
                cleaned = strip_wrapping_brackets(body)
                span = [sentence.start, sentence.end]
                if cleaned != body and can_add(doc_id, span):
                    records.append(build_record(
                        "去掉这句外面的括号，保持内容不变。",
                        body, cleaned, "format", doc_id,
                        span, "rule", tokenizer))
                    note_add(doc_id, span)

            # extract：抽动词。少于两个动词的句子没有抽取价值
            if len(records) >= args.limit:
                break
            verbs = [token.text for clause in sentence.clauses
                     for token in clause.tokens
                     if token.pos == "v" and len(token.text) == 1]
            span = [sentence.start, sentence.end]
            if (len(verbs) >= 2 and len(sentence.text) >= 12
                    and can_add(doc_id, span)):
                records.append(build_record(
                    "抽出这句话里的单字动词，按出现顺序用顿号隔开。",
                    sentence.text, "、".join(verbs), "extract", doc_id,
                    span, "rule", tokenizer))
                note_add(doc_id, span)

        if len(records) >= args.limit:
            break

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    counter: dict[str, int] = {}
    for record in records:
        counter[record["task_type"]] = counter.get(record["task_type"], 0) + 1
    print(f"生成 {len(records)} 条 → {out}")
    print(f"任务分布 {counter}")
    per_doc_final: dict[str, int] = {}
    for record in records:
        key = record["source"]["doc_id"]
        per_doc_final[key] = per_doc_final.get(key, 0) + 1
    print(f"单 doc 条数（上限 {MAX_PER_DOC}）：{per_doc_final}")
    print(f"章节 {len(files)} 个：{[p.stem[:20] for p in files]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
