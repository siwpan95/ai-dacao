# 训练就绪度复核（2026-12-08）

> 用途：回答「能不能拿两个 AI 项目自己训一个」。结论先行：**当前不能，卡在数据与硬件两道硬门，不是工具缺失。**
> 本文是只读探测记录，未改任何训练脚本/数据/权重。

## 一、两套体系（别混）

| 体系 | 训练对象 | 入口 | 本机可行性 |
|---|---|---|---|
| 自研小模型 | nanoGPT/TextCNN/MiniMLP（0.5M 级） | `tools/train_lm.py` / `tools/train_quality_local.py` | ✅ CPU 可跑，但 `TRAINING-CAPACITY.md` 明说「只适合验证流程，产出不了可用模型」 |
| Qwen 微调（SFT/DPO） | Qwen3-4B-Instruct + QLoRA | `tools/align_pipeline.py --emit-commands`（ms-swift） | ❌ 需 GPU；本机 `torch 2.14.0+cpu`、`cuda.is_available()=False`、`device_count=0` |

`docs/TRAINING-GUIDE.md` §1 已明确：Qwen 在本链路里是**资源**（tokenizer/语料源），不是被训练对象。
`SFT-V3-2026-12-07.md` 记录的 `sft-v3` 权重在 `G:\repos\_models\runs\...`——**G 盘已物理移除，路径作废**（见用户级记忆 §0）。

## 二、微调线的三道 blocker（实测，非推断）

`python tools/align_pipeline.py --check` 输出 `go=false`：

| blocker | 实测值 | 门槛 | 缺口 |
|---|---|---|---|
| 冻结金标 | `eval/eval_frozen_v1.jsonl` = **16 条** | ≥300 | 284 条人工标注 |
| 偏好对 | `output/labels/` **目录不存在** | ≥100 | 100 对 DPO 偏好数据 |
| lineage 审计 | `data/lineage_audit.json` **不存在** | 必填 | 跑 `tools/add_lineage.py --write` |

即使 `go=true`，仍需：GPU + `ms-swift` + `peft` + `trl` + `bitsandbytes`——
本机 `E:/Python314` 与 `ai-dacao/.venv` 四个包**全部未安装**（`find_spec` 实测）。

## 三、数据资产其实齐全（不是数据荒）

| 资产 | 状态 |
|---|---|
| `data/sft_v1.jsonl` / `sft_v2.jsonl` / `sft_v3.jsonl`（2074 条） | ✅ 在仓 |
| `data/sft_system_v1.jsonl` / `sft_system_v2.jsonl` | ✅ 在仓（评测报告里的 0.84→0.9133 来源） |
| `data/eval_chat_v1.jsonl`（50）/ `v2.jsonl`（150） | ✅ 在仓 |
| `reports/chat-eval-*.json`（8 份） | ✅ 已入库（2026-12-08 拉取） |
| SFT 数据契约（8+8 条断言）、`tools/check_sft_contract.py` | ✅ 已实现 |

结论与 `SFT-README.md` 一致：**缺的不是语料，是可回溯的 (instruction, output) 对与人工金标**。

## 四、判据（沿用 `TRAINING-CAPACITY.md` §四）

| 单次实验 | 本机允许 |
|---|---|
| ≤15 min | 随便跑，验证流程 |
| 15–60 min | 只跑一次，先写清要回答的问题 |
| >1 h | 不在本机做 |

微调 Qwen3-4B 即便量化也远超 1h，**本机不做**。

## 五、所以现在该做什么

1. **接口先行**（agent 仓 P2）：model adapter 契约 + OpenAI 兼容通道已打通；`tools/model_serve.py` 可用 HF safetensors 起 `/v1/chat/completions`。
2. **用 0.5B 基模型做通路实测，不做决策体**：2026-10-25 Agentic Weekly 实测——0.5B 工具调用 5/5、JSON 提取 0/3；本机基模型实测输出 `查一下五仓接线-gay -gayassistant` 重复垃圾（非 Instruct，不遵循指令）。结构化判定必须留确定性内核。
3. **真正要训时的前置动作**（按 ROI 排序）：补 lineage 审计（分钟级）→ 补 300 条人工金标（人力瓶颈）→ 补 100 对偏好 → 找 GPU 机 → 才轮到 ms-swift。
4. **本机高 ROI 动作**：数据质量整改（`TRAINING-CAPACITY.md`：清理脏样本一次 +9.6pp，比跑 10 个 epoch 有效）。

## 六、来源

- `docs/TRAINING-GUIDE.md` / `docs/TRAINING-CAPACITY.md` / `docs/SFT-README.md` / `docs/SFT-V3-2026-12-07.md`（本仓）
- `tools/align_pipeline.py --check` / `--emit-commands` 实测输出（2026-12-08）
- `torch.cuda.is_available()` / `find_spec('swift'/'peft'/'trl'/'bitsandbytes')` 实测（2026-12-08）
- Agentic Weekly《Qwen2.5 0.5B/1.5B/3B on a CPU-only box》2026-10-25
