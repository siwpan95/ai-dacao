# P0-2 / P1-2 / P1-3 / 阶段 3 落地记录（2026-12-06）

> 承接本仓 `docs/AI能力缺口评估与改造路线.md`（阶段 0–2 见 peasy-ai `CAPABILITY-GAP-REMEDIATION-2026-12-06.md`）。
> 本轮落地四项：**P0-2 lineage、P1-2 对齐管线、P1-3 记忆进上下文、阶段 3 数据飞轮**。
> 联网调研口径已并入各节（去重分层、SFT→DPO 串行、能力回退判据、LongMemEval 三因子召回）。

## P0-2 lineage 与数据配比

- **`tools/add_lineage.py`（新）**：给既有 `data/train.jsonl` 增量补完整 lineage
  `{sha256, seed_id, gen_model, gen_version, filter_verdicts[], split}`；
  不改原文件，输出 `data/train.lineage.jsonl` + `data/lineage_audit.json`（均 gitignore）。
- **实测（2026-12-06）**：**1194 行 / 0 剔除**；来源 human 600 / degraded 299 / machine 293 / feedback 2；
  **合成占比 49.58%，在 50% 上限内**（`within_cap_50=true`）。
- **`tools/build_dataset.py`（改）**：写入侧强制 lineage；新增与 `eval_frozen_v1` 的
  精确 + 8-gram 污染门禁（阈值 0，命中即剔并记账）；manifest 增 `lineage.complete` 与
  `mix.{real,synthetic,synthetic_ratio,cap,within_cap}`，违规直接 `SystemExit`。
- 调研依据：生产去重四层（精确→子串/8-gram→MinHash-LSH→语义）+ **基准污染必须是独立门禁**；
  13/8-gram 是评测污染标准线。
- **环境限制（如实）**：`packages/write/正文` 未检出（submodule 未初始化），
  `build_dataset.py` 无法在本地重建 human 源；因此本轮用增量补 lineage 而非重建。
  曾误跑一次导致 train.jsonl 被改写为 291 machine / 0 human，**已 `git checkout` 还原**并复核 1194 条。

## P1-3 记忆参与决策

- **`src/easy_ai/memory/recall.py`（新）**：三因子召回——
  相关性（中英混排 token 覆盖）+ 时近性（指数衰减，半衰期默认 7 天）+ 重要性（confidence + pin）；
  `build_context_block()` 注入 **1–2 条原始片段 + 1 条摘要**（依 LongMemEval 结论）；
  空召回返回 `""`，不伪造。
- **`ai/core.py`**：`_recall_block()` 从 legacy 问答记忆 + 会话历史双源召回，
  `last_memory_hits` 留存供消融；`ai/llm_responder.py` 支持 `memory_block` 注入（system 之后、历史之前）。
- 测试 `tests/test_memory_recall.py`（5 passed）：相关性主导 / 时近衰减 / pin 加权 / 空集 / 片段+摘要结构。
- **未完成**：LongMemEval 风格 100 问消融（开/关记忆准确率差 ≥10pp）需构造问答集与人工标注。

## 阶段 3：数据飞轮闭环

- **`pipeline_service._stage_feedback`（改）**：
  1. 正负都收——accept/top（p_good≥0.8）为 chosen，reject/audit（p_good≤0.4）为 rejected，
     配对写 `output/labels/preferences.jsonl`（供 DPO）；不再限 5 条；
  2. 冻结 eval 8-gram 门禁过滤候选；
  3. 飞轮刹车：`flywheel_gate.json` 的 `stop_training=true` 时直接跳过。
- **`pipeline_service._eval`（改）**：新增 `_record_eval_history()`——每次评测追加
  `output/labels/eval_history.jsonl`；**连续两轮准确率下降 → 写 stop_training=true**
  （报告「飞轮反转」风险条的自动化落地，不靠人记得）。
- 生成物全部 gitignore（可重建）。

## P1-2 指令对齐与门禁

- **`tools/align_pipeline.py`（新）**：三件事——
  1. `--check` 前置门禁：冻结金标 ≥300、偏好对 ≥100、lineage 完整、飞轮未刹车 → go/no-go；
  2. `--emit-commands` 生成 ms-swift SFT / DPO 命令（QLoRA、SFT 在前 DPO 在后、beta 0.1、
     lr 5e-7、grad_accum 16、混 10–20% 原始 SFT 锚）；
  3. 训练后门禁文档：偏好胜率 ≥60%（独立评判模型）/ 能力回退 ≤3pp / 拒答混淆矩阵 / 长度与格式。
- **实测**：`go=false`，三条阻断如实报告——冻结金标 **16/300**、偏好对 **0/100**、
  lineage 审计缺失（已由 `add_lineage.py` 补齐字段，但本轮 train.jsonl 为还原版未带 lineage，
  需在带 lineage 的副本上重跑审计）。**不伪造 go=true**。

## 未完成清单（如实）

| 项 | 阻塞原因 | 下一步 |
|---|---|---|
| 300 条非同源金标 + 100 偏好对 | 需人工标注（模板 `ANNOTATION-TEMPLATE.md` 已备） | 标注者双人独立标 + κ 计算 |
| `data/sft_v1.jsonl` | 需从人工标注 + 目标域语料构造 | 标注完成后生成 |
| 实测 DPO/SFT 训练 | 需 GPU 空档 + 上述数据 | 命令已生成，`go=true` 后执行 |
| LongMemEval 100 问消融 | 需构造问答集 | 可基于 `eval_frozen_v1` 扩写 |
| preferences.jsonl 实产 | 依赖 pipeline 真跑出 accept/reject | 跑 `python main.py pipeline -n 20` |

---
*落地：WorkBuddy 会话 2026-12-06-10-17-28；调研口径见各节引用。*
