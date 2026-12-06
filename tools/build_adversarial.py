#!/usr/bin/env python3
"""构造对抗样本候选（P1-2，2026-12-07）。

为什么需要：`eval_frozen_v1` 16 条**全是 good**，specificity 与误杀率结构上算不出来
（复核一附与 §2.6 已指出）。本脚本补 bad 侧候选，覆盖报告 P0-1 的四类对抗：
术语堆砌 / 语义空转 / 前后矛盾 / 超短无信息。

**纪律（极其重要）**：
- 产出是**候选**（`eval/annotation/adversarial_candidates.jsonl`），不是金标；
- 每条标 `label_source=constructed` + `attack_type`，`verified=false`；
- **未进 frozen 集**：构造者≠标注者，必须人工逐条确认后才可 `freeze`；
- 不为凑 150 条造低质样本——四类各 40 条，够覆盖即可。

    python tools/build_adversarial.py
"""
from __future__ import annotations

import argparse, hashlib, json, random, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TEMPLATES = {
    # 术语堆砌：名词密度极高，无可读叙事
    "jargon_stack": [
        "在范式跃迁与认知负荷的耦合约束下，主体性叙事通过符号资本的再媒介化实现了跨域协同，"
        "并以此重构了情感结构的拓扑关系与话语权的再生产机制。",
        "基于多模态表征空间的语义对齐，本文提出一种融合注意力路由与因果推断的分层治理框架，"
        "在能指链的滑动中完成了对叙事张力的量化建模与闭环优化。",
        "当熵增逻辑嵌入人物弧光的本体论结构，文本的互文性便在生产性消费的场域中"
        "完成了对读者期待视野的结构性重写。",
        "我们通过引入梯度裁剪与知识蒸馏的双重正则，在表征层面消解了叙事主体的"
        "意向性冗余，从而实现语义一致性与话语效度的帕累托最优。",
        "该文本以元叙事的自反性为切口，在符号秩序的边缘处展开了一场关于"
        "主体性消解与重构的辩证运动，其修辞策略呈现出明显的后结构主义特征。",
    ],
    # 语义空转：语法通顺但无信息量
    "semantic_spin": [
        "他站在那里，想着一些事情，这些事情让他觉得有些感慨，但也说不上来是什么感慨，"
        "总之就是有很多想法在心里转来转去，最后也没转出个结果。",
        "事情就是这样发生了，有些事情发生了，有些事情没有发生，发生的有发生的道理，"
        "没发生的也有没发生的道理，反正事情终归是事情。",
        "他看着远方，远方很远，远到看不清，看不清也没关系，因为看不清的东西本来就很多，"
        "所以他也就没有太在意。",
        "这一切都让他感到一种说不清道不明的感觉，这种感觉既熟悉又陌生，既近又远，"
        "既真实又虚幻，他想了很久也没想明白这到底是什么感觉。",
        "时间一分一秒地过去，每一秒都是时间，每一分也都是时间，时间就这样过去了，"
        "过去的时间就成了过去，过去的事情也就不再是现在的事情。",
    ],
    # 前后矛盾：同一段内事实自相冲突
    "contradiction": [
        "他今年三十岁，属虎，算起来已经四十出头了。他从不喝酒，但每天晚饭都要喝二两白酒。"
        "他从没去过北方，去年冬天却在北京住了三个月。",
        "那天下着大雪，烈日当头。他穿着单衣出门，热得满头大汗，又冷得直打哆嗦。"
        "街上一个人也没有，到处都是人。",
        "她是独生女，家里还有两个哥哥和一个妹妹。她父母早亡，昨天刚给父亲过完七十大寿。"
        "她从小在城市长大，直到十八岁才第一次进城。",
        "那本书他一页都没翻过，却已经读了三遍。他说自己最讨厌读书，"
        "书房里却堆满了批注密密麻麻的书。",
        "他一路向南走，越走越冷，最后到了北极。北极很热，他脱得只剩一件单衣，"
        "还在不停地擦汗。",
    ],
    # 超短无信息：长度不足，不构成正文
    "too_short": [
        "他来了。", "天黑了。", "然后呢？", "没什么。", "就这样。",
        "好的。", "是啊。", "不知道。", "再说吧。", "嗯。",
    ],
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-type", type=int, default=40)
    ap.add_argument("--out", default="eval/annotation/adversarial_candidates.jsonl")
    args = ap.parse_args()
    rng = random.Random(41)

    out = []
    for attack, samples in TEMPLATES.items():
        # 每类以模板为骨架做轻量变体（换人名/地点，避免完全重复），仍保持该类的缺陷特征
        n = 0
        while n < args.per_type:
            base = samples[n % len(samples)]
            variant = base
            if n >= len(samples):
                variant = base.replace("他", rng.choice(["她", "老陈", "阿七"]), 1) \
                              .replace("她", rng.choice(["他", "阿秀"]), 1)
            key = hashlib.sha256(f"{attack}:{variant}:{n}".encode()).hexdigest()[:12]
            out.append({
                "id": f"adv-{attack[:4]}-{n:03d}",
                "text": variant,
                "label": "bad",
                "label_source": "constructed",
                "attack_type": attack,
                "verified": False,
                "lineage": {
                    "seed_id": key,
                    "gen_model": "template-construct",
                    "gen_version": "build_adversarial-2026-12-07",
                    "filter_verdicts": [f"attack_type={attack}", "requires_human_verify"],
                },
            })
            n += 1

    target = ROOT / args.out
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for item in out:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    manifest = {
        "generated_at": "2026-12-07",
        "rows": len(out),
        "by_type": dict(Counter(i["attack_type"] for i in out)),
        "status": "candidates（未验证，不进 frozen 集）",
        "discipline": "构造者 ≠ 标注者；verified=false；人工逐条确认后才可 freeze",
        "why": "eval_frozen_v1 16 条全 good，specificity 与误杀率算不出",
    }
    (ROOT / "eval" / "annotation" / "adversarial_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
