# 归档文档

这里的文件**不再维护**，保留是为了追溯决策依据。要按文档做事，请回到 `docs/` 顶层的七份。

| 文件 | 是什么 | 为什么归档 | 还有参考价值的部分 |
|---|---|---|---|
| `REFACTOR-PLAN.md` | 改造计划书 v1（P0–P6 分阶段） | 已被 `CONSTRUCTION-PLAN.md` 取代；差异见该文 §11 | 「何时才真需要大改」的三条判据 |
| `RESEARCH-2026-12-04.md` | 协议 / 编排 / 契约 / 迁移 / 数据质量的调研 | 结论已并入 `ABILITY-TRACK.md` 与 `CONSTRUCTION-PLAN.md` | MCP / Pact / LangGraph 的字段级对照 |
| `STATUS_REPORT.md` | 与 DeepSeek / GLM / 混元的分项对标 | 快照，参数与评分已过期 | 「工程系统」与「基础模型」分开打分的方法 |
| `RETROSPECTIVE.md` | 三仓合一后的复盘 | 历史事件记录 | 合并过程中的坑（bundle、远端删除不可恢复） |
| `SELF_EVOLUTION.md` | 自研 AI 进化环 v0 | 被 `ABILITY-TRACK.md` 的 E1–E3 取代 | 主动学习选样的思路 |
| `EVOLUTION_ROADMAP.md` | 进化路线与升级清单 | 同上 | P0/P1 优先级表的原始依据 |
| `REPO_SPLIT.md` | 三仓物理拆分方案 | 本轮只做逻辑边界，未执行物理拆分 | 若将来真要拆仓，接缝定义在这里 |
| `PEASY_RELEASE.md` | peasy 1.1.0 时期的发布记录 | 已过期（peasy 现为独立仓，1.13.0） | 无 |
| `PEASY_REVIEW.md` | 早期对 peasy 的评审记录 | 问题已修完 | 缺陷清单可作为回归参照 |
| `GOVRULE_ADAPTER.md` | govrule 适配器说明 | 该服务未在 `stack/cordis.yml` 里启用 | 四值 verdict 的映射规则 |

## 不归档的目录

- `docs/split/`：被 `tools/repo_split_check.py` 引用，属活文件；
- `docs/references/`：外部资料收集（大模型 / 尽调报告），是素材不是结论。

## 归档纪律

- **移动，不删除**：这些文件是决策历史，删掉就无法解释「当时为什么那么定」；
- 归档文件顶部若已有「已被取代」提示，保留原文，不改写历史；
- 需要引用归档内容时，在活文档里写清「见 `docs/archive/xxx.md`」并附一句结论，
  不要让读者自己去翻。
