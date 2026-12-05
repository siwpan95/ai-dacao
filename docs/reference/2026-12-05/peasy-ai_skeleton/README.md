# peasy-ai 最小训练脚本骨架（A/B 两版 × 四档硬件）

配套报告：`peasy-ai训练路线深度研究.md`。目标只有一个：**让一个 batch 的 loss 能下降、能存盘、能生成**，先把 token → 训练 → 推理的链路打通，不追求效果。

## 文件清单

| 文件 | 作用 |
|---|---|
| `minigpt.py` | A 版共用：纯 PyTorch 手写 MiniGPT（RMSNorm + SDPA + tied lm_head） |
| `a1_train.py` | A① 单卡 16–24G，bf16，12L/768d |
| `a2_train.py` | A② 单卡 8–16G，fp16 + GradScaler，6L/384d |
| `a3_train.py` | A③ CPU / Colab 免费 T4，字符级 2L/128d |
| `a4_train.py` | A④ 多卡 DDP（含 FSDP2 切换注释），24L/1024d |
| `b_common.py` | B 版共用训练器：Transformers + Trainer + PEFT/LoRA |
| `b1_train.py` ~ `b4_train.py` | B①–B④ 四档入口，各自写死档位配置 |

## 依赖

```bash
# A 版（主路线，只需 torch）
pip install torch

# B 版（对照/过渡）
pip install torch "transformers>=4.40" peft accelerate datasets bitsandbytes
```

## 运行命令

```bash
python a3_train.py                                   # A③ 先验链路，CPU 也能跑
python a1_train.py                                   # A① 16–24G 主力档
USE_CKPT=1 python a2_train.py                        # A② 12G 卡放不下时开 checkpointing
torchrun --standalone --nproc_per_node=4 a4_train.py  # A④ 多卡

python b1_train.py                                   # B① 7B bf16 LoRA（16–24G）
python b2_train.py                                   # B② 1.5B bf16 LoRA（8–16G）
QLORA=1 BS=1 ACC=16 python b2_train.py              # B② 8G 卡跑 7B 的 QLoRA 4bit 变体
python b3_train.py                                   # B③ 0.5B；无 GPU 自动只跑 2 步 smoke
accelerate launch --multi_gpu --num_processes 4 --mixed_precision bf16 b4_train.py
RESUME=out_b1/checkpoint-100 python b1_train.py     # 断点续训
```

## 四档 × 两版对比（经验估算，务必实测）

| 档位 | A 版（自研，主） | B 版（对照） |
|---|---|---|
| 16–24G | 12L/768d ≈85M，bf16，8×4，seq512 | 7B bf16 LoRA，4×4，seq1024 |
| 8–16G | 6L/384d ≈30M，fp16，4×8，seq256 | 1.5B LoRA 或 7B QLoRA 4bit |
| CPU/T4 | 2L/128d ≈0.5M，fp32，16×2，seq128 | 0.5B，CPU 只跑 2 步 smoke |
| 多卡 | 24L/1024d ≈300M+，DDP/FSDP2 | 7–14B LoRA，accelerate 多进程 |

跨档唯一变量是"每卡能放多少激活"；两版唯一差异是"模型主体在不在你手里"。A 版所有组件可逐层替换成自研实现；B 版只做 loss 曲线对照与教师信号来源。

## 接入 peasy-ai 的三步

1. 把 `minigpt.py` 放到 `src/easy_ai/nn/`，训练入口做成 `python -m easy_ai.train`，AICore 用 `ModelAdapter.encode()/logits()/generate()` 调用；torch 缺席时回落现有 matchers / TextCNN，保持"核心零依赖"。
2. 把各档的 `ToyTok` / `CharTok` 换成 peasy-ai tokenizer，并硬断言 `tok.vocab_size == CFG["vocab"]`；checkpoint 里存 `vocab` 字段，加载时不相等直接拒绝（v1.14.1 的 added_tokens 已纳入 HF 词表，词表一改旧权重必须作废）。
3. 把 `synth()` 换成 `load_jsonl("data.jsonl")`：逐条 encode → 用 eos 分隔 → pack 成定长 `seq` 块；指令数据给 prompt 段打 `labels=-100`，padding 绝不参与 loss。

## 验收标准

- P0：`a3_train.py` 的 loss 从约 `ln(V)` 降到其一半以下；存盘后重载、生成不报错。
- P1：换成 peasy-ai tokenizer 后 encode→decode 往返一致，special token 不出现在生成文本。
- P3：A1/A2 续训第 1 步 loss 与中断前相差 <5%（必须存 optimizer 的 m/v 与 rng）。

## 已知限制

- `ToyTok` / `CharTok` 是占位 tokenizer，生成文本不可读属正常；合成数据只用于验链路。
- A 版各档参数量、显存、单步耗时均为手算与经验估算，脚本已打印参数量与 `max_memory_allocated`，请实测 100 步再定配置。
- B 版 `target_modules` 按 Qwen2.5 / LLaMA 系写死，换底座需核对模块名；`gradient_checkpointing + LoRA` 需 `enable_input_require_grads()`（已写入 `b_common.py`）。
- 全参 7B 混合精度仅模型状态就约 112GB 以上，个人多卡不建议；B4 一律走 LoRA。
