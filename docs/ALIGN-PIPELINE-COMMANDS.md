# SFT → DPO 对齐命令与门禁（自动生成 2026-12-06）

> 前置：`python tools/align_pipeline.py --check` 输出 go=true。

```bash
# 阶段 1：SFT（SFT 在前，对齐在后；勿反过来）
swift sft \
  --model Qwen/Qwen3-4B-Instruct-2507 --model_type qwen3 --template qwen3_nothinking \
  --dataset data/sft_v1.jsonl \
  --tuner_type lora --quant_method bnb --quant_bits 4 \
  --lora_rank 16 --lora_alpha 32 --target_modules all-linear --lora_dropout 0.05 \
  --max_length 4096 --num_train_epochs 1 --per_device_train_batch_size 1 \
  --gradient_accumulation_steps 16 --learning_rate 1e-4 --warmup_ratio 0.05 \
  --eval_steps 50 --save_steps 50 --save_total_limit 2 --logging_steps 5 \
  --output_dir runs/sft_v1
```

```bash
# 阶段 2：DPO（参考模型 = 同一份 SFT 权重关 LoRA；beta 0.1 起步）
# 数据混入 10–20% 原始 SFT 样本做能力锚，防推理回退
swift rlhf \
  --rlhf_type dpo --model runs/sft_v1/checkpoint-xxx --model_type qwen3 --template qwen3_nothinking \
  --dataset output/labels/preferences.jsonl \
  --tuner_type lora --quant_method bnb --quant_bits 4 \
  --lora_rank 8 --lora_alpha 16 --beta 0.1 \
  --max_length 2048 --num_train_epochs 1 --per_device_train_batch_size 1 \
  --gradient_accumulation_steps 16 --learning_rate 5e-7 \
  --output_dir runs/dpo_v1
```

训练后门禁（三条全部通过才允许合并）：
1. 偏好胜率：独立强模型 A/B 盲测 500 条留出 prompt，胜率 ≥ 60%（评判模型不得与训练奖励模型相同）
2. 能力保持：通用能力集（推理/数学/代码/多语言）掉点 ≤ 3pp；掉超 3pp 须在偏好数据补推理样本
3. 行为指标：应拒未拒 = 0；不应拒误拒率上升 ≤ 5pp；平均输出长度涨幅 ≤ 20%；JSON 可解析率不降
另外：与 eval_frozen_v1 做 8-gram 污染检查（训练数据不得含评测文本）

