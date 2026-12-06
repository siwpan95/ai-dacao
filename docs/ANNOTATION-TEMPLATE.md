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

## 标注格式（双标 + 裁决，2026-12-06 复核修复）

> 复核指出：单人标注**结构上算不出 Cohen's κ**。因此必须双标列 + 裁决列。
> 预标注表由 `python tools/preannotate.py` 生成（`eval/annotation/preannotated_300.csv`，gitignore）。

CSV 列定义：

| 列 | 谁填 | 说明 |
|---|---|---|
| `id` | 脚本 | h001… |
| `source` | 脚本 | human / machine / degraded / feedback（分层抽样） |
| `text` | 脚本 | 待标文本 |
| `prelabel` / `prelabel_reason` | 脚本 | 规则预标，**只作参考，不参与 κ** |
| `labeler_a` | 标注者 A | 独立填 good/bad，不看 B |
| `labeler_b` | 标注者 B | 独立填 good/bad，不看 A |
| `verdict` | 第三人 | 仅当 A≠B 时填最终标签；A=B 时留空 |
| `reason` | 第三人 | 裁决理由（一句话） |

JSONL 成品（冻结集）在标注完成后由 `freeze_eval.py` 生成，字段：

```json
{"id":"h001","text":"……","label":"good","source":"handwritten","domain":"target_novel","reason":"人设一致，无矛盾","grade":"recomputable"}
{"id":"a001","text":"……","label":"bad","source":"adversarial","domain":"spin","reason":"术语堆砌、语义空转","grade":"recomputable"}
```

## 流程与判据

1. `python tools/preannotate.py` 生成 272 条复核表（目标 300，feedback 池不足如实减少）
2. **双人独立标注** `labeler_a` / `labeler_b` → 计算 Cohen's κ ≥ 0.7；分歧由第三人填 `verdict`
3. 判官在金标上 **sensitivity / specificity ≥ 0.85**，Rogan-Gladen 校正后报 95% CI
4. **误杀率**（good 被判 reject）≤ 5%
5. 标注者与判官开发者分离；非同源 = 判官模型与生成模型不同厂商
6. 完成后 `python tools/freeze_eval.py --root <repo>` 重新冻结（自动剔除非 handwritten / 重叠样本）
7. `python tools/eval_gate.py --record` 需**人显式**执行（失败绝不自动更新基线）

**已知数据缺陷（2026-12-06）**：当前 `eval_frozen_v1` 16 条**全是 good**，
n_neg=0 → specificity 结构上算不出。300 条标注必须覆盖 good/bad 两类，
否则 CalibratedJudge 的 `passed` 永远无法为 true。

## 目录

- 标注工作稿：`eval/annotation/`（gitignore，不入库）
- 冻结成品：`eval/eval_frozen_v1.jsonl` + `eval/freeze_report.json`（入库）
- 偏好对成品：`eval/preferences_v1.jsonl`（入库，隐私/版权复核后）

---
*模板：WorkBuddy 会话 2026-12-06-10-17-28；判据来自《AI能力缺口评估与改造路线》P0-1。*
