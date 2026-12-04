"""契约 4 的落地检查：边界回归集 + 三条断言。

跟 `eval_textpipe.py` 的分工：
- 那个测**精度**（POS 准确率、chunk F1），用 gold 集；
- 这个测**健壮性**（不崩、span 可投影、层产物自洽），用边界集。

边界集**不要求标签正确** —— 规则版对 emoji 标 `UNK` 就是正确行为。
硬要求只有三条，任一条不过就算失败。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

from paixu.textpipe.annotate import annotate  # noqa: E402
from paixu.textpipe.labels import POS_TAGS, normalize_chunk  # noqa: E402
from paixu.textpipe.segment import verify_spans  # noqa: E402


def check_one(row: dict) -> dict:
    """跑一条边界用例，返回三条断言的结果。"""
    text = row.get("text", "")
    problems: list[str] = []
    try:
        document = annotate(text, "rule")
    except Exception as exc:  # noqa: BLE001 - 边界用例就是要抓异常
        return {"id": row.get("id"), "ok": False, "crashed": f"{type(exc).__name__}: {exc}",
                "problems": [], "spans": 0}

    # 断言 1：span 可投影
    problems.extend(verify_spans(document))

    # 断言 2：layer 产物的 span 也能投影，且标签在契约集内
    for key, artifact in document.layers.items():
        for span in artifact.spans:
            snippet = document.text[span.start:span.end]
            if not snippet:
                problems.append(f"{key}: 空 span [{span.start}:{span.end}]")
            if artifact.layer == "L2.pos" and span.label not in POS_TAGS:
                problems.append(f"{key}: 非法 POS 标签 {span.label!r}")
            if artifact.layer == "L2.chunk" and normalize_chunk(span.label) != span.label:
                problems.append(f"{key}: 非法 chunk 标签 {span.label!r}")

    # 断言 3：token.pos 必须是契约集内的值（不能是空串）
    for sentence in document.sentences():
        for clause in sentence.clauses:
            for token in clause.tokens:
                if token.pos not in POS_TAGS:
                    problems.append(f"token {token.text!r} 的 pos={token.pos!r} 不在契约集内")

    spans = sum(len(a.spans) for a in document.layers.values())
    return {"id": row.get("id"), "ok": not problems, "problems": problems[:5],
            "spans": spans, "sentences": document.stats()["sentences"]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--edge", default=str(ROOT / "eval" / "textpipe_edge.jsonl"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    path = pathlib.Path(args.edge)
    if not path.is_file():
        print(f"边界集不存在：{path}", file=sys.stderr)
        return 2
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    results = [check_one(row) for row in rows]
    failed = [item for item in results if not item["ok"]]

    if args.json:
        print(json.dumps({"rows": len(results), "failed": len(failed), "results": results},
                         ensure_ascii=False, indent=1))
    else:
        print(f"边界用例 {len(results)} 条")
        for item in results:
            mark = "OK  " if item["ok"] else "FAIL"
            note = "" if item["ok"] else f"  {item.get('crashed') or item['problems'][:2]}"
            print(f"  {mark} {item['id']:<16} 句 {item.get('sentences', 0):>2}  "
                  f"span {item.get('spans', 0):>3}{note}")
        print(f"\n{len(results) - len(failed)} 通过 / {len(failed)} 失败")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
