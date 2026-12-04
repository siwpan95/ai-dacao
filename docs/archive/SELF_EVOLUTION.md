# AI自研AI：当前进化环（v0）

## 理论映射

参考 `docs/references/自主进化.txt` 的 What-When-How：

| 维度 | 我们的对应 | 当前状态 |
|---|---|---|
| What：模型 | peasy-ai（`easy_ai`） | 已接；特征层已修 |
| What：上下文 | `stack/cordis.yml`、prompt/阈值 | 手工，未自动搜索 |
| What：工具 | write / paixu / span / pipeline | 已服务化 |
| What：架构 | Cordis 配置树 + pipeline | 已成型 |
| When：任务中 | review / select / evolve | 每轮执行 |
| When：任务间 | train | 每轮重训 peasy |
| How：信号 | world-bible 硬门 + review 三档 | 已接 |
| How：记忆 | `state.json` / `selected.jsonl` / `evolution.json` | 已落盘 |

## v0 链路

```
scan → generate → train → review → select → evolve → check → span
```

`evolve` 把 select 的 `accept/audit/negative` 变成下一步动作：

| 条件 | 动作 |
|---|---|
| accept > 0 | `promote_accept` |
| audit > 0 | `expand_audit` |
| 否则 | `collect_quality_labels` |

实测（19 条生成）：`accept 0 / audit 1 / negative 18` → **`expand_audit`**。

## 两种「模型」的边界

- **自研模型**：`peasy`，小、可解释、可离线；当前做来源判别，不能当质量裁判。
- **原生多模态**：本地 GGUF/多模态大模型（DeepSeek-OCR 等）；受本机推理限制，
  只作为**第二后端**，默认不加载。

统一契约应是：

```python
class ModelBackend:
    def generate(prompt, **kw): ...
    def classify(text) -> (label, confidence): ...
```

`peasy` 与 `native` 都实现它；pipeline 只认 backend 名，不认具体实现。

## 已暴露的缺陷

1. 人写语料仅 74 条、test 15 条，accuracy 0.833–1.0 抖动；
2. provenance 分类器 review 生成稿，accept 必为 0；
3. 进化只记录动作，不改权重/配置；
4. 原生多模态后端尚未接入。

## 下一步（按便宜到贵）

1. **上下文进化**：候选阈值/提示词网格，用 gate+review 打分，选最优写回配置；
2. **质量标签**：用卡片硬门 pass/reject、编辑采纳记录替代 provenance；
3. **模型进化**：在质量标签上重训 peasy，保留旧模型做回滚；
4. **后端抽象**：`ModelBackend` + `peasy/native` 两个 provider；
5. **安全闸**：权重/配置更新前必须过 gate，保留 `evolution.json` 审计。

## v1：特征层自迭代（已实现）

`train` 阶段不再只训一个 char 模型，而是搜索四个候选：

| 模式 | 含义 | 实测（74 样本 / test 15） |
|---|---|---|
| char | 字符 uni/bi/trigram 哈希 | **1.000（best）** |
| token | GGUF BPE token + token bigram | 0.933 |
| ast | 结构特征（对话/标点/标题/卡片） | 0.467 |
| hybrid | char + token + AST | 0.800 |

结果写入 `evolution.json` 的 `best_mode` 与 `candidates`；`review` 使用 best 模型。

结论：

- token 特征可用，但在这个「来源判别」任务上没赢 char；
- AST 单独用很弱，结构特征要和内容特征组合；
- 1.0 仍受 test 15 条限制，不可当泛化能力。

## 这是「自迭代」的哪一层

- 已做：**候选搜索 + 验证择优 + 审计留痕**（What=上下文/特征，When=任务间）；
- 未做：权重更新、质量标签、跨轮保留最优模型文件；
- 下一步候选：把 best 模型序列化到 `output/models/`，下一轮以旧模型为 baseline，
  只有验证分超过才晋升，否则回滚。
