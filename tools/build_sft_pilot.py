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
import re
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))
sys.path.insert(0, str(ROOT / "tools"))

from paixu.textgen.tokenizer import get_tokenizer  # noqa: E402
from paixu.textpipe.provider import get_provider, run_provider  # noqa: E402
from paixu.textpipe.segment import build_document  # noqa: E402
from paixu.textpipe.sft import SCHEMA_VERSION, make_id  # noqa: E402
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


# 任务配比（元宝：pilot 里 80% 格式/抽取 + 20% 续写）
# 之前 continue 占 96%，因为它是零条件生成，把其它类挤掉了。改成按配额分桶。
TASK_QUOTA = {
    "extract_verbs": 0.25,     # 抽动词
    "extract_numbers": 0.20,   # 抽数字（"三个字""十三笔"这类，规则命中率高）
    "split_sentence": 0.35,    # 长句按逗号拆短句（格式类，确定性）
    "continue": 0.20,          # 续写
}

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
    # 12 个章节文件 ≈ 200 条（每文件上限 24）；默认 3 只能到 72 条，
    # 会让格式/抽取占比看起来偏低（分母被 continue 撑大）。
    parser.add_argument("--chapters", type=int, default=12)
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

    # 配额状态：每类的上限 = 总数 × 占比
    limits = {name: max(1, int(args.limit * ratio)) for name, ratio in TASK_QUOTA.items()}
    task_counts: dict[str, int] = {}

    def bucket_has_room(name: str) -> bool:
        return task_counts.get(name, 0) < limits.get(name, 0)

    def note_task(name: str) -> None:
        task_counts[name] = task_counts.get(name, 0) + 1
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

            text = sentence.text.strip()
            span = [sentence.start, sentence.end]
            if len(text) < 8 or not can_add(doc_id, span):
                continue

            # 抽动词
            verbs = [token.text for clause in sentence.clauses
                     for token in clause.tokens
                     if token.pos == "v" and len(token.text) == 1]
            if len(verbs) >= 2 and bucket_has_room("extract_verbs"):
                records.append(build_record(
                    "抽出这句话里的单字动词，按出现顺序用顿号隔开。",
                    text, "、".join(verbs), "extract", doc_id,
                    span, "rule", tokenizer))
                note_add(doc_id, span)
                note_task("extract_verbs")
                continue

            # 抽数字：中文数量表达在正文里很密（"三个字""十三笔""一百遍"）
            numbers = re.findall(r"[零一二三四五六七八九十百千万亿两\d]+(?=[个字笔遍步层天年月日声"
                                 r"人只件样片页行格条次回分秒寸尺丈里])", text)
            numbers = [n for n in numbers if len(n) >= 1]
            if len(numbers) >= 1 and len(text) >= 14 and bucket_has_room("extract_numbers"):
                records.append(build_record(
                    "抽出这句话里带量词的数量词，按出现顺序用顿号隔开。",
                    text, "、".join(numbers), "extract", doc_id,
                    span, "rule", tokenizer))
                note_add(doc_id, span)
                note_task("extract_numbers")
                continue

            # 长句拆短句：按逗号切，保留句末标点。确定性、可验、格式类
            parts = [p for p in re.split(r"[，；]", text) if p.strip()]
            if len(parts) >= 2 and bucket_has_room("split_sentence"):
                cleaned = [p.strip() + ("。" if not p.strip().endswith(("。", "！", "？")) else "")
                           for p in parts]
                records.append(build_record(
                    "把这句话按逗号拆成几个短句，每句独立成行。",
                    text, "\n".join(cleaned), "format", doc_id,
                    span, "rule", tokenizer))
                note_add(doc_id, span)
                note_task("split_sentence")
                continue

            # 续写：给上句要下句
            if index + 1 < len(sentences):
                nxt = sentences[index + 1]
                next_span = [sentence.start, nxt.end]
                if (len(nxt.text) >= 8 and bucket_has_room("continue")
                        and can_add(doc_id, next_span)):
                    records.append(build_record(
                        "接着上文写下一句，保持同样的语气。",
                        text, nxt.text, "continue", doc_id,
                        next_span, "rule", tokenizer))
                    note_add(doc_id, next_span)
                    note_task("continue")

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
    print(f"配额完成度：{dict(sorted(task_counts.items()))} / 上限 {limits}")
    print(f"章节 {len(files)} 个：{[p.stem[:20] for p in files]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
