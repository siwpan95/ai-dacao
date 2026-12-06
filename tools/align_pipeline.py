#!/usr/bin/env python3
"""P1-2：SFT → DPO 对齐管线与门禁（2026-12-06）。

设计依据（联网调研口径）：
- **串行不是并行**：SFT 打基础 → DPO 调偏好；反过来会把格式约束冲掉；
- 参考模型必须是同底座 SFT 权重（LoRA 时=关掉 LoRA 的同一份权重）；
- **三个必须看的评估维度**：偏好胜率（独立强模型 A/B 盲测，≥60% 才算基线成立）、
  能力保持（通用能力掉点 ≤2–3pp）、行为指标（拒答率、平均长度、格式合规）；
- DPO 典型副作用是推理能力下降——偏好数据须混 10–20% 原始 SFT 样本做锚；
- 上游门禁：冻结 eval 通过才允许进入训练（`flywheel_gate.json` 的 stop_training=false）。

本工具**不启动训练**（需 GPU 与 300 条人工金标），只做三件可验证的事：
1. 检查前置条件（冻结 eval / 偏好对 / lineage / 飞轮刹车）→ 输出 go/no-go；
2. 生成可直接执行的 SFT / DPO 命令（ms-swift，QLoRA，参数按调研推荐值）；
3. 生成训练后门禁脚本（胜率 / 能力回退 / 拒答混淆矩阵判据）。

用法：
    python tools/align_pipeline.py --check
    python tools/align_pipeline.py --emit-commands
"""
from __future__ import annotations

import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

MIN_FROZEN = 300          # P0-1 要求的非同源金标条数
MIN_PREFS = 100           # P0-1 要求的偏好对


def check() -> dict:
    frozen = ROOT / "eval" / "eval_frozen_v1.jsonl"
    prefs = ROOT / "output" / "labels" / "preferences.jsonl"
    lineage = ROOT / "data" / "lineage_audit.json"
    gate = ROOT / "output" / "labels" / "flywheel_gate.json"

    frozen_n = sum(1 for l in frozen.read_text("utf-8").splitlines() if l.strip()) if frozen.is_file() else 0
    prefs_n = sum(1 for l in prefs.read_text("utf-8").splitlines() if l.strip()) if prefs.is_file() else 0
    lin = json.loads(lineage.read_text("utf-8")) if lineage.is_file() else {}
    g = json.loads(gate.read_text("utf-8")) if gate.is_file() else {}

    blockers = []
    if frozen_n < MIN_FROZEN:
        blockers.append(f"冻结金标 {frozen_n}/{MIN_FROZEN} 条（人工标注未完成）")
    if prefs_n < MIN_PREFS:
        blockers.append(f"偏好对 {prefs_n}/{MIN_PREFS} 条（DPO 数据不足）")
    if not lin:
        blockers.append("缺 lineage 审计（先跑 tools/add_lineage.py --write）")
    elif lin.get("missing_fields"):
        blockers.append(f"lineage 缺字段：{lin['missing_fields']}")
    if g.get("stop_training"):
        blockers.append(f"飞轮刹车生效：{g.get('reason')}")

    return {
        "go": not blockers,
        "frozen_eval_rows": frozen_n, "preference_pairs": prefs_n,
        "synthetic_ratio": lin.get("synthetic_ratio"),
        "within_cap_50": lin.get("within_cap_50"),
        "blockers": blockers,
        "note": "本检查是训练前置条件；即使 go=true，也须在 GPU 机执行下列命令并过训练后门禁",
    }


SFT_CMD = """# 阶段 1：SFT（SFT 在前，对齐在后；勿反过来）
swift sft \\
  --model Qwen/Qwen3-4B-Instruct-2507 --model_type qwen3 --template qwen3_nothinking \\
  --dataset data/sft_v1.jsonl \\
  --tuner_type lora --quant_method bnb --quant_bits 4 \\
  --lora_rank 16 --lora_alpha 32 --target_modules all-linear --lora_dropout 0.05 \\
  --max_length 4096 --num_train_epochs 1 --per_device_train_batch_size 1 \\
  --gradient_accumulation_steps 16 --learning_rate 1e-4 --warmup_ratio 0.05 \\
  --eval_steps 50 --save_steps 50 --save_total_limit 2 --logging_steps 5 \\
  --output_dir runs/sft_v1
"""

DPO_CMD = """# 阶段 2：DPO（参考模型 = 同一份 SFT 权重关 LoRA；beta 0.1 起步）
# 数据混入 10–20% 原始 SFT 样本做能力锚，防推理回退
swift rlhf \\
  --rlhf_type dpo --model runs/sft_v1/checkpoint-xxx --model_type qwen3 --template qwen3_nothinking \\
  --dataset output/labels/preferences.jsonl \\
  --tuner_type lora --quant_method bnb --quant_bits 4 \\
  --lora_rank 8 --lora_alpha 16 --beta 0.1 \\
  --max_length 2048 --num_train_epochs 1 --per_device_train_batch_size 1 \\
  --gradient_accumulation_steps 16 --learning_rate 5e-7 \\
  --output_dir runs/dpo_v1
"""

GATE_DOC = """
训练后门禁（三条全部通过才允许合并）：
1. 偏好胜率：独立强模型 A/B 盲测 500 条留出 prompt，胜率 ≥ 60%（评判模型不得与训练奖励模型相同）
2. 能力保持：通用能力集（推理/数学/代码/多语言）掉点 ≤ 3pp；掉超 3pp 须在偏好数据补推理样本
3. 行为指标：应拒未拒 = 0；不应拒误拒率上升 ≤ 5pp；平均输出长度涨幅 ≤ 20%；JSON 可解析率不降
另外：与 eval_frozen_v1 做 8-gram 污染检查（训练数据不得含评测文本）
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--emit-commands", action="store_true")
    args = ap.parse_args()
    result = check()
    print(json.dumps(result, ensure_ascii=False, indent=1))
    if args.emit_commands:
        print("\n" + "=" * 60)
        print(SFT_CMD)
        print(DPO_CMD)
        print(GATE_DOC)
        (ROOT / "docs" / "ALIGN-PIPELINE-COMMANDS.md").write_text(
            "# SFT → DPO 对齐命令与门禁（自动生成 2026-12-06）\n\n"
            "> 前置：`python tools/align_pipeline.py --check` 输出 go=true。\n\n"
            f"```bash\n{SFT_CMD}```\n\n```bash\n{DPO_CMD}```\n{GATE_DOC}\n",
            encoding="utf-8")
        print("wrote docs/ALIGN-PIPELINE-COMMANDS.md")
    return 0 if result["go"] else 1


if __name__ == "__main__":
    sys.exit(main())
