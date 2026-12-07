#!/usr/bin/env python3
"""复核 eval/gold-candidates.jsonl（工作稿，不入库）。

复核项：
1. schema：id 唯一 / label 合法 / text 非空 / source 合法
2. 重复：精确 + 8-gram 重叠
3. 标签一致性：source 与 label 的组合是否可疑（generated→good、constructed→good 需重点看）
4. 内容抽检：good 是否像可用正文、bad 是否有明确缺陷

只出报告，不改原文件。报告落 eval/annotation/candidates_review.json + .md（gitignore）。

    python tools/review_gold_candidates.py
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

VALID_LABELS = {"good", "bad"}
VALID_SOURCES = {"handwritten", "generated", "constructed", "template_slop", "repetition", "degraded"}


def norm(text: str) -> str:
    return "".join(str(text).split()).lower()


def grams(text: str, n: int = 8) -> set[str]:
    s = norm(text)
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def main() -> int:
    src = ROOT / "eval" / "gold-candidates.jsonl"
    rows = [json.loads(l) for l in src.read_text(encoding="utf-8").splitlines() if l.strip()]

    issues: list[dict] = []
    seen: dict[str, int] = {}
    gram_owner: dict[str, int] = {}
    source_label = Counter()

    for idx, row in enumerate(rows, 1):
        rid = row.get("id")
        label = row.get("label")
        source = row.get("source")
        text = str(row.get("text") or "")
        source_label[(source, label)] += 1

        if not rid:
            issues.append({"line": idx, "issue": "missing_id", "text": text[:50]})
        elif rid in seen:
            issues.append({"line": idx, "issue": f"duplicate_id_with_line_{seen[rid]}", "id": rid})
        else:
            seen[rid] = idx
        if label not in VALID_LABELS:
            issues.append({"line": idx, "id": rid, "issue": f"bad_label:{label}"})
        if source not in VALID_SOURCES:
            issues.append({"line": idx, "id": rid, "issue": f"bad_source:{source}"})
        if len(text) < 8:
            issues.append({"line": idx, "id": rid, "issue": "text_too_short", "len": len(text)})

        nt = norm(text)
        for g in grams(text):
            if g in gram_owner and gram_owner[g] != idx:
                issues.append({"line": idx, "id": rid, "issue": f"8gram_overlap_with_line_{gram_owner[g]}"})
                break
            gram_owner[g] = idx

    # 可疑标签组合（需人工确认，不自动改）
    suspicious = [(s, l, n) for (s, l), n in source_label.items() if s == "generated" and l == "good"]
    # 内容抽检：每类前 3 条
    samples = defaultdict(list)
    for idx, row in enumerate(rows, 1):
        key = (row.get("source"), row.get("label"))
        if len(samples[key]) < 3:
            samples[key].append({"line": idx, "id": row.get("id"), "text": str(row.get("text"))[:100]})

    report = {
        "source": str(src),
        "rows": len(rows),
        "schema_issues": len(issues),
        "issues_by_type": dict(Counter(i["issue"].split("_with_")[0] for i in issues)),
        "source_label_matrix": {f"{s}/{l}": n for (s, l), n in sorted(source_label.items(), key=str)},
        "suspicious_generated_good": suspicious,
        "issue_details": issues[:40],
        "samples": {f"{s}/{l}": v for (s, l), v in samples.items()},
        "verdict": "需人工复核" if issues or suspicious else "结构通过",
    }
    out_dir = ROOT / "eval" / "annotation"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "candidates_review.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = [
        "# gold-candidates 复核报告（工作稿，未改原文件）",
        "",
        f"- 总数：**{len(rows)}**",
        f"- 结构问题：**{len(issues)}**（{dict(Counter(i['issue'].split('_with_')[0] for i in issues))}）",
        f"- 判定：**{report['verdict']}**",
        "",
        "## source × label 矩阵",
        "",
    ]
    for (s, l), n in sorted(source_label.items(), key=str):
        lines.append(f"- `{s}` / `{l}`：{n}")
    if suspicious:
        lines += ["", "## 需重点确认", "", f"- generated/good 共 {sum(n for _,_,n in suspicious)} 条：机器生成却标 good，需人工确认质量"]
    lines += ["", "## 问题明细（前 20）", ""]
    for i in issues[:20]:
        lines.append(f"- L{i['line']} {i.get('id','(无id)')}：{i['issue']} {i.get('text','')[:60]}")
    (out_dir / "candidates_review.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("rows", "schema_issues", "issues_by_type",
                                             "source_label_matrix", "verdict")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
