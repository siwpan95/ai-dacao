#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""L2 规则版的基线评测：POS 准确率 / chunk 边界 F1 / span 投影断言。

**为什么要有它**：规则版的价值不是精度，是「确定性 + 可回归」。
没有基线数字，F4（外部模型）接进来就无从比较「值不值得引那个依赖」。
这个脚本给出三个数，以后每次改规则都能看到是变好还是变坏。

    python tools/eval_textpipe.py
    python tools/eval_textpipe.py --json
    python tools/eval_textpipe.py --gold eval/textpipe_gold.jsonl --show-errors

三条指标：

| 指标 | 定义 |
|---|---|
| POS 准确率 | 逐 token 比 `text/pos`，与 gold 完全一致才算对 |
| chunk F1 | 按 `(kind, start, end)` 三元组匹配，要求边界与类型都对 |
| span 投影 | `doc.text[start:end] == 单元.text`，任一处不成立即失败 |

退出码：0 全部达标（POS ≥ 0.75 且 F1 ≥ 0.60 且投影 0 问题），1 未达标，2 数据不可用。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

from paixu.textpipe.annotate import annotate  # noqa: E402
from paixu.textpipe.provider import get_provider, run_provider  # noqa: E402
from paixu.textpipe.segment import build_document  # noqa: E402
from paixu.textpipe.labels import normalize_chunk  # noqa: E402
from paixu.textpipe.segment import verify_spans  # noqa: E402

POS_FLOOR = 0.75
CHUNK_FLOOR = 0.60


def load_gold(path: pathlib.Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def score(rows: list[dict], show_errors: bool = False, lexicon=None) -> dict:
    correct = total = unknown = 0
    hit = pred_total = gold_total = 0
    span_problems: list[str] = []
    details: list[dict] = []

    for row in rows:
        text = row["text"]
        if lexicon:
            # 带自动词表时走 provider 路径（annotate() 不支持 lexicon）
            document = build_document(text)
            run_provider(document, get_provider("rule", {"lexicon": lexicon}))
        else:
            document = annotate(text, "rule")
        span_problems.extend(verify_spans(document))

        predicted = [(token.text, token.pos) for sentence in document.sentences()
                     for clause in sentence.clauses for token in clause.tokens]
        expected = [tuple(item.rsplit("/", 1)) for item in row["pos"].split()]

        row_total = min(len(predicted), len(expected))
        row_correct = sum(1 for index in range(row_total)
                          if predicted[index] == expected[index])
        correct += row_correct
        total += len(expected)
        unknown += sum(1 for _, pos in predicted if pos == "UNK")

        # gold 的 chunk 用「文字片段」而不是 offset：L1 会吃掉逗号，
        # 手写 offset 极易错位（实测第一版 16 个 chunk 里错了 6 个），
        # 而片段在原文里查第一个出现位置就够 —— 短句内重复的概率可忽略。
        gold_chunks = set()
        for kind, snippet in row.get("chunks") or []:
            at = text.find(snippet)
            if at < 0:
                continue
            gold_chunks.add((normalize_chunk(kind), at, at + len(snippet)))
        pred_chunks = {(normalize_chunk(chunk.kind), chunk.start, chunk.end)
                       for sentence in document.sentences() for chunk in sentence.chunks}
        hit += len(gold_chunks & pred_chunks)
        pred_total += len(pred_chunks)
        gold_total += len(gold_chunks)

        details.append({
            "text": text,
            "pos_ok": row_correct,
            "pos_total": len(expected),
            "chunk_miss": sorted(gold_chunks - pred_chunks),
            "chunk_extra": sorted(pred_chunks - gold_chunks),
            "predicted": " ".join(f"{text_}/" + (pos or "?") for text_, pos in predicted),
            "expected": row["pos"],
        })

    precision = hit / pred_total if pred_total else 0.0
    recall = hit / gold_total if gold_total else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    report = {
        "rows": len(rows),
        "pos_accuracy": round(correct / total, 4) if total else 0.0,
        "pos_correct": correct,
        "pos_total": total,
        "pos_unk": unknown,
        "pos_unk_rate": round(unknown / total, 4) if total else 0.0,
        "chunk_precision": round(precision, 4),
        "chunk_recall": round(recall, 4),
        "chunk_f1": round(f1, 4),
        "chunk_hit": hit,
        "chunk_pred": pred_total,
        "chunk_gold": gold_total,
        "span_problems": span_problems,
        "details": details,
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gold", default=str(ROOT / "eval" / "textpipe_gold.jsonl"))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--show-errors", action="store_true")
    parser.add_argument("--lexicon", default=None)
    args = parser.parse_args()

    path = pathlib.Path(args.gold)
    if not path.is_file():
        print(f"gold 集不存在：{path}", file=sys.stderr)
        return 2
    rows = load_gold(path)
    if not rows:
        print("gold 集为空", file=sys.stderr)
        return 2

    report = score(rows, args.show_errors, args.lexicon)
    ok = (report["pos_accuracy"] >= POS_FLOOR
          and report["chunk_f1"] >= CHUNK_FLOOR
          and not report["span_problems"])

    if args.json:
        print(json.dumps({k: v for k, v in report.items() if k != "details"},
                         ensure_ascii=False, indent=1))
    else:
        print(f"gold {report['rows']} 句")
        print(f"{'指标':<14}{'实测':>10}{'下限':>10}  结果")
        print(f"{'POS 准确率':<14}{report['pos_accuracy']:>10.3f}{POS_FLOOR:>10.2f}  "
              f"{'通过' if report['pos_accuracy'] >= POS_FLOOR else '不达标'}"
              f"   ({report['pos_correct']}/{report['pos_total']})")
        print(f"{'chunk F1':<14}{report['chunk_f1']:>10.3f}{CHUNK_FLOOR:>10.2f}  "
              f"{'通过' if report['chunk_f1'] >= CHUNK_FLOOR else '不达标'}"
              f"   (P {report['chunk_precision']:.2f} / R {report['chunk_recall']:.2f}"
              f" / {report['chunk_hit']}÷{report['chunk_gold']})")
        print(f"{'UNK 比例':<14}{report['pos_unk_rate']:>10.3f}{'—':>10}  兜底占比"
              f"   ({report['pos_unk']}/{report['pos_total']})")
        print(f"{'span 投影':<14}{len(report['span_problems']):>10}{0:>10}  "
              f"{'通过' if not report['span_problems'] else '不达标'}")

        if args.show_errors:
            print("\n逐句差异：")
            for item in report["details"]:
                if item["pos_ok"] == item["pos_total"] and not item["chunk_miss"] \
                        and not item["chunk_extra"]:
                    continue
                print(f"  {item['text']}")
                print(f"    期望 {item['expected']}")
                print(f"    实际 {item['predicted']}")
                if item["chunk_miss"]:
                    print(f"    漏   {item['chunk_miss']}")
                if item["chunk_extra"]:
                    print(f"    多   {item['chunk_extra']}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
