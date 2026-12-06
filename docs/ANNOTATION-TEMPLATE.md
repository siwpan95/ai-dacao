# 非同源金标标注模板（P0-1，2026-12-06）

> 承接《AI能力缺口评估与改造路线》P0-1。本文件是**给人工标注者的作业说明**，
> 不是已完成的金标。冻结集 `eval/eval_frozen_v1.jsonl`（16 条手写）只是最小可证伪基线；
> 300 条标注 + 100 条偏好对完成前，任何"AUC ≥ 0.85"结论都不成立。

## 三种目标样本（各 100 条）

| 类别 | 来源 | 标注要求 |
|---|---|---|
| 目标域小说片段 | ai-dacao `packages/write` 正文 / 设定（仙侠、克苏鲁） | 人工判 good/bad，写 1 句理由（人设一致 / 前后矛盾 / 重复 / 空转） |
| 生成产物 | peasy-ai `generate` 与 hf_local 4B 输出（打工人/工位域） | 同上；**不得**拿生成产物当目标域语料回流（P1-5 取 (b)：只在判官/eval 层耦合） |
| 对抗样本 | 人工构造：术语堆砌、语义空转、前后矛盾、超短无信息 | 必须标 bad，附攻击类型标签 |

## 标注格式（每条一行 JSONL）

```json
{"id":"h001","text":"……","label":"good","source":"handwritten","domain":"target_novel","reason":"人设一致，无矛盾","grade":"recomputable"}
{"id":"a001","text":"……","label":"bad","source":"adversarial","domain":"spin","reason":"术语堆砌、语义空转","grade":"recomputable"}
```

## 偏好对（100 条，供 DPO）

```json
{"id":"p001","prompt":"……","chosen":"……","rejected":"……","reason":"chosen 具体有画面，rejected 空转"}
```

## 流程与判据

1. **双人独立标注**同一批 300 条 → 计算 Cohen's κ ≥ 0.7；分歧由第三人裁决
2. 判官在金标上 **sensitivity / specificity ≥ 0.85**，并用 Rogan-Gladen 校正后报告 95% CI
3. **误杀率**（good 被判 reject）≤ 5%
4. 标注者与判官开发者分离；非同源 = 判官模型与生成模型不同厂商
5. 完成后：`python tools/freeze_eval.py --root <repo>` 重新生成冻结集（脚本会剔除非 handwritten / 重叠样本）

## 目录

- 标注工作稿：`eval/annotation/`（gitignore，不入库）
- 冻结成品：`eval/eval_frozen_v1.jsonl` + `eval/freeze_report.json`（入库）
- 偏好对成品：`eval/preferences_v1.jsonl`（入库，隐私/版权复核后）

---
*模板：WorkBuddy 会话 2026-12-06-10-17-28；判据来自《AI能力缺口评估与改造路线》P0-1。*
