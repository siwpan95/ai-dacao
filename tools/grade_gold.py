"""gold 判据分级（P1-4 延伸）：把 32 条金标按「硬判据能否复算」分级。

分级口径（2026-12-06）：
  recomputable     T1-T8 硬判据可判（bad 判红 / good 判绿）
  not_recomputable 硬判据判不出——需 LLM 主观判定（如 g010「50 字 3 句读」的拖沓）

**原始 gold.jsonl 只读不改**，派生到 eval/gold-graded.jsonl（原始数据不覆盖铁律）。

用法（仓根）：
    python tools/grade_gold.py --govrule ../govrule
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "eval" / "gold.jsonl"
OUT = ROOT / "eval" / "gold-graded.jsonl"


def _grade_with_prose(text: str, govrule: Path, py: str) -> tuple[str, list[str]]:
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "sample.txt"
        f.write_text(text, encoding="utf-8")
        p = subprocess.run(
            [py, "-m", "govrule", "prose", "--file", str(f), "--json"],
            cwd=str(govrule), capture_output=True, text=True, encoding="utf-8", timeout=60)
    try:
        data = json.loads(p.stdout)
    except json.JSONDecodeError:
        return "error", [f"prose 输出异常：{p.stderr[:120]}"]
    codes = [x["code"] for x in data.get("findings", [])]
    return ("fail" if codes else "pass"), codes


def main() -> int:
    ap = argparse.ArgumentParser(description="gold 判据分级")
    ap.add_argument("--govrule", type=Path, default=ROOT.parent / "govrule")
    ap.add_argument("--python", default="")
    args = ap.parse_args()

    py = args.python or sys.executable
    rows = [json.loads(l) for l in GOLD.read_text(encoding="utf-8").splitlines() if l.strip()]
    graded = []
    counter = Counter()

    for r in rows:
        verdict, codes = _grade_with_prose(r["text"], args.govrule, py)
        expected_fail = (r["label"] == "bad")
        # 硬判据与人工金标一致 = 可复算；不一致（漏判/误判）= 需 LLM 主观判定
        if verdict == "error" or verdict == ("fail" if expected_fail else "pass"):
            grade = "recomputable"
        else:
            grade = "not_recomputable"
        new = dict(r)
        new["grade"] = grade
        new["prose_verdict"] = verdict
        new["prose_codes"] = codes
        graded.append(new)
        counter[(r["label"], grade)] += 1

    OUT.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in graded) + "\n",
                   encoding="utf-8", newline="")
    print(f"graded {len(graded)} -> {OUT.relative_to(ROOT)}")
    for (label, grade), n in sorted(counter.items()):
        print(f"  {label:<5} {grade:<18} {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
