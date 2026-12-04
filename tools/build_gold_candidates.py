#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成金标候选集，供人工复核（T17）。

    python tools/build_gold_candidates.py            # 生成 eval/gold-candidates.jsonl
    python tools/build_gold_candidates.py --finalize # 复核后合并成 eval/gold.v2.jsonl

为什么需要重建：现役 `eval/gold.jsonl` 32 条里，16 条 bad **全部是人工构造的退化**
（去标点、重复、堆术语）。模型学会的是「认这些指纹」，而真实要判的是「这段文字好不好」。
实测 `precision_good = 0.696`、`recall_good = 1.0` —— 人写的一个没漏，但 30% 被判成坏。

候选集构成（各 80 条，人工删到 60 左右）：

| 类别 | 来源 | 为什么 |
|---|---|---|
| good | `packages/write` 正文，按作品目录分层抽样 | 真实人写，跨作品/体裁 |
| bad-generated | `paixu` 生成器真实输出 | 这才是生产里会遇到的东西，不是手工造的 |
| bad-constructed | 现有 gold 的 16 条 | 保留作对照组，用于看模型是否只在认指纹 |

复核方式：直接在 jsonl 里删掉不合格的行（保留的即入选），然后 `--finalize`。
判据写在 `docs/GOLD-REVIEW.md`。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import random
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "eval" / "gold-candidates.jsonl"
GOLD_V1 = ROOT / "eval" / "gold.jsonl"
GOLD_V2 = ROOT / "eval" / "gold.v2.jsonl"

# 与训练集口径一致（peasy_service._dataset 用 20–120）：中文正文单句中位数只有 10 字，
# 卡 40 字会把 90% 的好样本筛掉，金标粒度也会与模型实际输入的粒度不符。
MIN_LEN, MAX_LEN = 20, 120


PAIRS = [("（", "）"), ("「", "」"), ("“", "”"), ("《", "》"), ("(", ")"), ('"', '"')]
BAD_TAIL = ("，", "、", "：", "；", "…", "—", "（", "「", "“")
SKIP_HEAD = ("第", "序", "楔子", "尾声", "作者", "——", "*")


def acceptable(text: str) -> bool:
    """候选的机械筛：括号/引号必须配对，不能以连接符结尾，不能是章节标题。"""
    if any(text.count(left) != text.count(right) for left, right in PAIRS):
        return False
    if text.endswith(BAD_TAIL) or text.startswith(SKIP_HEAD):
        return False
    if text.count("。") + text.count("！") + text.count("？") == 0:
        return False
    return True


def sentences(path: pathlib.Path) -> list[str]:
    """按段落取，长度不够就拼接相邻句。

    为什么不是「取单句」：中文正文单句普遍 15–35 字，卡 40 字下限会把绝大多数
    好样本筛掉（实测只留 8 条）。拼接相邻句能保住语义完整，又不引入无关内容。
    """
    text = path.read_text("utf-8-sig", errors="ignore")
    out: list[str] = []
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw or raw.startswith(("#", "|", ">", "**", "-", "```")):
            continue
        pieces = [p.strip() for p in re.split(r"(?<=[。！？])", raw) if p.strip()]
        buffer = ""
        for piece in pieces:
            buffer += piece
            if len(buffer) >= MIN_LEN:
                if len(buffer) <= MAX_LEN and acceptable(buffer):
                    out.append(buffer)
                buffer = ""
        # 剩余不足一段就丢弃：宁可少，不拼半句
    return out


def good_candidates(limit: int = 80) -> list[dict]:
    """按作品目录分层抽样：每个目录最多取 4 条，避免某本书独占。"""
    pools: dict[str, list[str]] = {}
    for path in (ROOT / "packages" / "write").rglob("*.md"):
        if "正文" not in path.parts:
            continue
        # 正文目录的上一级才是书名：path.parent.name 会全是「正文」，
        # 结果是所有书被归成一池、每本上限变成全局上限（实测只出 6 条）。
        book = path.parent.parent.name or path.parent.name or path.stem
        found = sentences(path)
        if found:
            pools.setdefault(book, []).extend(found)

    rng = random.Random(0)
    rows: list[dict] = []
    books = sorted(pools)
    for book in books:
        items = pools[book]
        rng.shuffle(items)
        for text in items[:6]:
            rows.append({"text": text, "label": "good", "source": "handwritten", "book": book})
    rng.shuffle(rows)
    return rows[:limit]


def generated_candidates(count: int = 40) -> list[dict]:
    """用 paixu 生成器产出真实机器文本（不是人工构造的退化）。"""
    rows: list[dict] = []
    for seed in range(1, count + 1):
        result = subprocess.run(
            [sys.executable, "-m", "paixu.textgen", "-n", "1", "--seed", str(seed), "--unique"],
            cwd=ROOT / "packages" / "paixu", capture_output=True, text=True,
            encoding="utf-8", errors="replace",
        )
        text = (result.stdout or "").strip().splitlines()[-1] if result.stdout.strip() else ""
        if MIN_LEN <= len(text) <= MAX_LEN and acceptable(text):
            rows.append({"text": text, "label": "bad", "source": "generated", "seed": seed})
    return rows


def constructed_candidates() -> list[dict]:
    if not GOLD_V1.is_file():
        return []
    rows = []
    for line in GOLD_V1.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if item.get("label") == "bad":
            rows.append({"text": item["text"], "label": "bad",
                         "source": "constructed", "origin": item.get("source", "")})
    return rows


def build() -> int:
    rows = good_candidates() + generated_candidates() + constructed_candidates()
    # 去重：同一条文本只留第一次出现（good 优先，因为先入）
    seen: set[str] = set()
    unique = []
    for row in rows:
        key = hashlib.sha256(row["text"].encode()).hexdigest()[:16]
        if key in seen:
            continue
        seen.add(key)
        row["id"] = f"c{len(unique) + 1:03d}"
        unique.append(row)

    CANDIDATES.parent.mkdir(parents=True, exist_ok=True)
    CANDIDATES.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in unique) + "\n", encoding="utf-8")
    counts: dict[str, int] = {}
    for row in unique:
        key = f"{row['label']}/{row['source']}"
        counts[key] = counts.get(key, 0) + 1
    print(json.dumps({"total": len(unique), "counts": counts, "path": str(CANDIDATES)},
                     ensure_ascii=False, indent=1))
    print("\n下一步：删掉不合格的行，然后 python tools/build_gold_candidates.py --finalize")
    return 0


def finalize() -> int:
    if not CANDIDATES.is_file():
        print("候选集不存在，先跑不带参数的命令", file=sys.stderr)
        return 2
    rows = [json.loads(line) for line in CANDIDATES.read_text(encoding="utf-8").splitlines() if line.strip()]
    good = [r for r in rows if r["label"] == "good"]
    bad = [r for r in rows if r["label"] == "bad"]
    generated = [r for r in bad if r["source"] == "generated"]

    problems = []
    if len(good) < 40:
        problems.append(f"good 只有 {len(good)} 条（建议 ≥ 40）")
    if len(bad) < 40:
        problems.append(f"bad 只有 {len(bad)} 条（建议 ≥ 40）")
    if bad and len(generated) / len(bad) < 0.4:
        problems.append(f"bad 里生成器输出只占 {len(generated) / len(bad):.0%}（要求 ≥ 40%）")
    if problems:
        for item in problems:
            print(f"  FAIL {item}")
        print("\n未生成 gold.v2 —— 比例不达标时先补齐，否则基线锁的是错目标")
        return 1

    out = []
    for index, row in enumerate(rows, 1):
        out.append({"id": f"g{index:03d}", "text": row["text"], "label": row["label"],
                    "source": row["source"], "split": "gold"})
    GOLD_V2.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in out) + "\n",
                       encoding="utf-8")
    print(json.dumps({"gold_v2": len(out), "good": len(good), "bad": len(bad),
                      "generated_in_bad": len(generated), "path": str(GOLD_V2)},
                     ensure_ascii=False))
    print("旧金标保留为 eval/gold.jsonl（v1，32 条）")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--finalize", action="store_true")
    args = parser.parse_args()
    return finalize() if args.finalize else build()


if __name__ == "__main__":
    raise SystemExit(main())
