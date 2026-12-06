# 复核修复记录（2026-12-06 第二轮）

> 响应两份复核备忘录：`阶段0-2改造复核.md`（4 条待确认）与 `四项推进复核-第二轮.md`（8 条）。
> 本文只记**已修**与**仍缺**，逐条对应复核编号。

## 已修（按建议顺序）

### ① feedback 双入口（复核 2.1，最硬）

- 新增 `stack/services/feedback_core.py`：**筛选与 label 同源**的单一事实源。
  - good：`role in (accept, top)` 且 `p_good >= 0.8`
  - bad：`role in (reject, negative)` 或 `role == audit` 且 `p_good <= 0.4`
  - 两个集合**结构互斥**；`role` 非 good/bad 直接 `ValueError`，不悄悄兜底
- `peasy_service.add_feedback`（`main.py feedback` CLI 入口）改用共享筛选器：
  **`--role bad` 现在收真负样本**，不再把 top/audit 好样本标成 bad。
- `pipeline_service._stage_feedback` 同步改用同一筛选器，两条入口不再分叉。
- 验收：`tools/test_feedback_core.py` **6 passed**——含「good∩bad=∅」「只有好样本时 bad 必须为空」断言。

### ② 回流配比口径（复核 2.2，49.58% 余量 5 条）

- 明确口径并写入 `manifest.mix.policy`：
  - **回流（feedback）只计 real 侧**、有独立 **30% 上限**、**不占 synthetic 配额**；
  - `synthetic` 绝对数由 `GENERATED_TARGET/DEGRADED_TARGET` 固定，不随回流扩张；
  - 因此飞轮回流使分母变大 → `synthetic_ratio` 下降，**第一轮不会撞 50% 门**。
- 新增 `feedback_ratio` / `feedback_cap` / `feedback_within_cap` 三项审计字段。

### ③ 绝对数门禁 + 写盘顺序（复核 2.3）

- `build_dataset.py`：**全部门禁前移到写盘前**（此前是写完再校验——就是上次 291 machine 事故的成因）。
- 新增绝对数硬断言：human 池非空、human ≥ 目标半数、synthetic ≥ 目标半数、总行数 ≥ 目标半数；
  失败时**不覆盖既有 train.jsonl**，错误信息直接指向 `git submodule update --init`。
- 实测（本机源缺失态）：门禁拦住、`data/train.jsonl` 未被改动（`git status` 干净）。

### ④ gate 真被消费（复核 2.5）

- `_stage_train` 改为**先读 gate 再决定训练**，两道门不合并：
  - 回滚门：单轮冻结 eval 下降 → 本轮不训练、保留现役权重；
  - 停训门：连续两轮下降 → 跳过并回报原因（等人工改判据/缩数据）。
- 验收：`tools/test_flywheel_gate.py` **5 passed**，含「写入端与消费端引用同一文件」断言。

### ⑤ 上一轮 4 条（复核一 三、复核二 三）

1. **开关名对齐**：`features.llm_primary` 与 `features.llm` 双名并存（`kernel/config.py` DEFAULTS 补 `llm_primary`）；
   `main.py` 入口新增 `--features.<name>=<value>` 解析（此前 argparse 会直接 unrecognized），
   经既有 `PEASY__FEATURES__*` 环境通道下发；`build_responder` 在 AICore 侧（ConfigLoader 不经 kernel.Config）显式查环境变量。
   **实测：`--features.llm_primary=true` 现在真能构造出 `LLMBackedResponder`。**
2. **hf_local tools 冲突**：不改 hf_local 的能力声明（报告口径：它只做 embed/rerank）。
   新增 `tools/serve_hf_openai.py`——把 4B 暴露成 OpenAI 兼容端点（含 Qwen `<tool_call>` 解析），
   走 `openai_compat` 进 ModelPlanner 闭环。
3. **ReflectionStep**：`ModelPlanner` 新增 `_reflection_hint()`——失败 observation 以 system 反思提示回送
   （带错误原文、限 `max_reflections=2`、成功不触发）。验收 **4 passed**。
4. **真实 GPU smoke（不再只说「硬件链路已通」）**：
   | 项 | 结果 |
   |---|---|
   | chat（4B，OpenAI 兼容端点） | **64.6s / 31 tokens**，回复内容正确（数据血缘定义） |
   | embed（0.6B） | **47.6s / 1024 维** |
   | 环境 | RTX 3060 12GB / torch 2.13.0+cu126 / transformers 5.15.1 |

## 仍缺（如实）

| 复核条 | 内容 | 状态 |
|---|---|---|
| 2.4 | `ci.yml` 依赖 submodule，需仓库级前置 `git submodule update --init --recursive` | **未改**（CI 文件未动，风险仍在） |
| 2.6 | `align_pipeline --check` 的 lineage 检查对象含糊（train.jsonl vs sft_v1.jsonl 两套 schema） | **未改** |
| 2.7 | 「ai-dacao 6」≠ 契约 smoke 全绿；需分列 `contract_smoke --transport both` 等 | **未改** |
| 2.8 | 单 commit 混装——本轮已按四项拆分为 4 个独立提交（见下） | 部分修复 |
| 复核一附 | 标注模板缺双标/裁决列，κ 结构上无法计算 | **未改**（模板仍是单标列） |
| — | 50 条未见指令对照 / 20 任务 pass^3 / A3-C3 evalscope | 未跑 |

**纪律重申**：`features.llm` 默认 false；默认路径下记忆与 LLM 主链路均 inert，
P1-3 只能称「具备实现」，不得称「记忆已参与决策」；LongMemEval 100 问消融未跑前不得宣称能力上线。

---
*修复：WorkBuddy 会话 2026-12-06-10-17-28。*
