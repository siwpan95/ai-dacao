"""构造质量判定训练负样本（通用模板，不碰金标）。

为什么需要：eval/gold.jsonl 的 bad 全是人工构造退化（术语堆砌 / 重复 / 平句 /
无标点…），而 data/train.jsonl 的 bad 全来自 degraded / machine 两种来源，
模型只学到「来源指纹」，金标上 jargon_slop 曾 0/3。

做法：按 GOLD-REVIEW.md 归纳的类别生成**新句子**（不是金标原文），只写 train 分集，
硬断言与金标零文本重叠。生成器确定性（seed 固定），可复现。

用法：
    python tools/build_quality_aug.py --out data/quality/train_aug.jsonl
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

JARGON = ["赋能", "闭环", "抓手", "颗粒度", "拉齐", "底层逻辑", "沉淀",
          "方法论", "打通", "对齐", "生态", "战略", "协同", "复盘"]
GENERIC = ["业务", "系统", "流程", "团队", "项目", "资源", "目标", "路径", "结构", "模型"]
LAYERS = ["认知层面", "组织层面", "执行层面", "战略层面"]
CATEGORIES = ["jargon_slop", "repetition", "flat_sentences", "enumeration_slop",
              "connector_slop", "filler_slop", "template_slop", "no_punctuation"]


def make(category: str, rnd: random.Random, good_pool: list[str]) -> str:
    if category == "jargon_slop":
        picks = rnd.sample(JARGON, rnd.randint(3, 5))
        nouns = rnd.sample(GENERIC, rnd.randint(2, 3))
        return f"我们要在{rnd.choice(LAYERS)}{picks[0]}{nouns[0]}，{picks[1]}{nouns[1]}，形成{picks[2]}，持续{picks[-1]}。"
    if category == "repetition":
        clause = rnd.choice(["他在门口等。", "风把门吹开。", "杯子放在桌上。", "孩子数到十。"])
        return clause * rnd.randint(4, 6)
    if category == "flat_sentences":
        parts = rnd.sample(["灯亮了", "风停了", "人散了", "茶凉了", "门开了", "雪落了"], 5)
        return "。".join(parts) + "。"
    if category == "enumeration_slop":
        verbs = rnd.sample(["调研", "分析", "设计", "开发", "测试", "上线"], rnd.randint(4, 6))
        return "".join(f"阶段{i + 1}{v}，" for i, v in enumerate(verbs)).rstrip("，") + "。"
    if category == "connector_slop":
        pool = ["坐下", "起身", "喝水", "翻书", "关窗", "出门"]
        verbs = rnd.sample(pool, rnd.randint(4, len(pool)))
        return "他" + "接着".join(verbs) + "。"
    if category == "filler_slop":
        return rnd.choice([
            "这个嘛，怎么说呢，就是，那个，说白了，反正你明白我的意思吧。",
            "我跟你说啊，就是那么回事，那个，怎么说，反正大家都这么干。",
        ])
    if category == "template_slop":
        return rnd.choice([
            "同事又在群里发了一份周报，领导回了一个收到，会议改到下午三点，需求又加了一条。",
            "群里又有人问进度，负责人说等通知，文档改到第七版，最后还是原来的方案。",
        ])
    if category == "no_punctuation":
        return re.sub(r"[，。！？；：、]", "", rnd.choice(good_pool))
    raise ValueError(f"未知类别：{category}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "data" / "quality" / "train_aug.jsonl"))
    ap.add_argument("--per-category", type=int, default=20)
    ap.add_argument("--seed", type=int, default=17)
    ap.add_argument("--base", default=str(ROOT / "data" / "train.jsonl"))
    ap.add_argument("--gold", default=str(ROOT / "eval" / "gold.jsonl"))
    args = ap.parse_args()

    base_rows = [json.loads(l) for l in Path(args.base).read_text(encoding="utf-8").splitlines() if l.strip()]
    gold_texts = {json.loads(l)["text"] for l in Path(args.gold).read_text(encoding="utf-8").splitlines() if l.strip()}
    good_pool = [r["text"] for r in base_rows if r["label"] == "good" and r["split"] == "train"]

    rnd = random.Random(args.seed)
    augmented = []
    for cat in CATEGORIES:
        for index in range(args.per_category):
            text = make(cat, rnd, good_pool)
            if text in gold_texts:
                raise SystemExit(f"拒绝：合成文本与金标重叠（{cat}）")
            augmented.append({
                "text": text,
                "label": "bad",
                "source": f"constructed.{cat}",
                "split": "train",
                "sha256": f"aug-{cat}-{index:03d}",
            })

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as handle:
        for row in base_rows + augmented:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(json.dumps({
        "path": str(out),
        "base_rows": len(base_rows),
        "augmented": len(augmented),
        "per_category": args.per_category,
        "seed": args.seed,
        "gold_overlap": 0,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
