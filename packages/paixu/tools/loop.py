#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""大循环前半段：write 索引 → 资产 → 生成 → 文风自检 → 评审队列。

不重扫 Markdown：直接吃 write 的标签索引（115 条，约 40 ms）。
跑到「等人审」就停，后面的 --apply / --export / --train / --select 由人接。

    python tools/loop.py --write ../methods --out output/loop
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from paixu.textgen.style import compare as compare_style, summarize as summarize_style  # noqa: E402
from paixu.textgen.write_assets import scan_write, summarize, write_assets  # noqa: E402

PY = sys.executable


def run(*args: str) -> str:
    result = subprocess.run(
        [PY, "-m", "paixu.textgen", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise SystemExit(f"失败: {' '.join(args)}\n{result.stderr[-600:]}")
    return result.stdout


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", required=True)
    parser.add_argument("--out", default="output/loop")
    parser.add_argument("-n", type=int, default=40)
    args = parser.parse_args()

    root = Path(args.write).expanduser()
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)

    print("== 1. write 资产 ==")
    report = scan_write(root)
    for line in summarize(report):
        print(line)
    assets = out / "assets"
    write_assets(root, assets)

    print("\n== 2. 生成 ==")
    sample = out / "gen.txt"
    text = run("-n", str(args.n), "--seed", "1", "--unique")
    sample.write_text(text, encoding="utf-8")
    gen_dir = out / "gen"
    gen_dir.mkdir(exist_ok=True)
    with (gen_dir / "dataset.jsonl").open("w", encoding="utf-8") as handle:
        for index, line in enumerate(text.splitlines()):
            if line.strip():
                handle.write(json.dumps({"text": line, "label": "machine", "group": index}, ensure_ascii=False) + "\n")
    human_files = sorted(root.glob("*/正文/*.md")) or sorted(root.glob("*/第*卷/*.md"))
    human_lines = []
    if human_files:
        raw = human_files[0].read_text("utf-8-sig", errors="ignore")
        human_lines = [part.strip() for part in raw.replace("！", "。").replace("？", "。").split("。") if 12 <= len(part.strip()) <= 80][:30]
    with (gen_dir / "dataset.jsonl").open("a", encoding="utf-8") as handle:
        for index, line in enumerate(human_lines):
            handle.write(json.dumps({"text": line, "label": "human", "group": f"h{index}"}, ensure_ascii=False) + "\n")
    print(f"  {len(text.splitlines())} 条机器 + {len(human_lines)} 条人写 → {sample}")

    print("\n== 3. 文风自检 ==")
    profile = assets / "style-profile.yaml"
    if profile.is_file():
        result = compare_style(gen_dir, profile_path=profile)
        for line in summarize_style(result):
            print(f"  {line}")
    else:
        print("  无 style-profile，跳过")

    print("\n== 4. 评审队列 ==")
    review = out / "review.md"
    run("-n", str(args.n), "--seed", "2", "--review", str(review))
    print(f"  {review}（把 [ ] 改成 [+] / [-]）")

    print("\n循环停在这里：人审 →")
    print(f"  --apply {review} --ledger {out}/ledger.jsonl")
    print(f"  --export-dataset {out}/ds --human-from ...（可选）")
    print(f"  --train {out}/ds --model-out {out}/model.json --promote")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
