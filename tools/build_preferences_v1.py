#!/usr/bin/env python3
"""构造 DPO 偏好对（2026-12-06，P1-2 第二步）。

设计依据（联网调研，三条硬纪律）：
1. **同 prompt**：chosen/rejected 必须是同一输入的两个回答，否则对比无意义；
2. **长度均衡**：chosen/rejected 字符长度比落在 **0.85–1.15**，否则 DPO 会学成「越长越好」
   （开源通用偏好集的 chosen 平均比 rejected 长 20%，是典型病）；
3. **差异适度且真实**：rejected 不是乱码，而是「看起来像样但有具体缺陷」——这里用三类
   真实缺陷：句序打乱（逻辑断裂）、标点丢失（可读性差）、截断（信息不全）。

chosen 用 human 原文（quality ground truth），rejected 用同一条文本的真实退化版本，
因此天然同 prompt、长度接近。**不依赖 4B 生成**（本机生成慢且未验证质量）。

    python tools/build_preferences_v1.py --out output/labels/preferences.jsonl
"""
from __future__ import annotations

import argparse, hashlib, json, random, re, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROMPT = "请把下面被打乱的句子还原成通顺的一段话："
LEN_LOW, LEN_HIGH = 0.85, 1.15


def grams(text: str, n: int = 8) -> set[str]:
    s = "".join(str(text).split()).lower()
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def scramble(text: str, rng: random.Random) -> str:
    parts = [p for p in re.split(r"(?<=[。！？，])", text) if p.strip()]
    if len(parts) >= 2:
        rng.shuffle(parts)
        return "".join(parts)
    # 单句：按分号/顿号切，切不动就前后半互换（保持字符集合不变，长度天然一致）
    mid = max(1, len(text) // 2)
    return text[mid:] + text[:mid]


def strip_punct(text: str) -> str:
    return re.sub(r"[，。！？；：]", "", text)


def truncate(text: str, keep: float = 0.9) -> str:
    cut = max(4, int(len(text) * keep))
    return text[:cut]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="output/labels/preferences.jsonl")
    ap.add_argument("--max", type=int, default=300)
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()
    rng = random.Random(args.seed)

    rows = [json.loads(x) for x in (ROOT / "data" / "train.jsonl").read_text("utf-8").splitlines() if x.strip()]
    good = [r for r in rows if r.get("label") == "good" and 20 <= len(r.get("text", "")) <= 200]

    frozen = ROOT / "eval" / "eval_frozen_v1.jsonl"
    fz: set[str] = set()
    if frozen.is_file():
        for line in frozen.read_text("utf-8").splitlines():
            if line.strip():
                fz |= grams(json.loads(line).get("text", ""))

    out, dropped, kinds = [], Counter(), Counter()
    for row in good:
        if len(out) >= args.max:
            break
        chosen = row["text"].strip()
        if grams(chosen) & fz:
            dropped["frozen_overlap"] += 1
            continue
        best = None
        for kind, fn in (("scramble", lambda t: scramble(t, random.Random(len(t)))),
                         ("strip_punct", strip_punct),
                         ("truncate", truncate)):
            rejected = fn(chosen).strip()
            if not rejected or rejected == chosen:
                continue
            ratio = len(rejected) / max(1, len(chosen))
            if LEN_LOW <= ratio <= LEN_HIGH:
                best, best_kind = rejected, kind
                break
        if best is None:
            dropped["no_length_balanced_variant"] += 1
            continue
        out.append({
            "prompt": PROMPT,
            "chosen": chosen,
            "rejected": best,
            "reason": f"{best_kind}（长度比 {len(best)/len(chosen):.2f}，真实缺陷非乱码）",
            "lineage": {
                "sha256": hashlib.sha256(chosen.encode()).hexdigest()[:12],
                "gen_model": "human",
                "gen_version": "build_preferences_v1-2026-12-06",
                "filter_verdicts": ["len_ratio=0.85-1.15", "frozen_eval_overlap=0"],
            },
        })
        kinds[best_kind] += 1

    target = ROOT / args.out
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for item in out:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    manifest = {
        "generated_at": "2026-12-06",
        "pairs": len(out),
        "kinds": dict(kinds),
        "dropped": dict(dropped),
        "len_ratio_policy": f"{LEN_LOW}-{LEN_HIGH}",
        "note": "同 prompt + 长度均衡 + 真实缺陷；未用模型自采样（4B 生成质量未验证），"
                "故不是严格 on-policy 负例，训练后需按报告判据复验胜率",
    }
    (ROOT / "output" / "labels" / "preferences_v1.manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
