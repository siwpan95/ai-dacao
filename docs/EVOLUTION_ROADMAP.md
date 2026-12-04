# AI进化路线与自研 AI 升级清单

## 一、一条完整路线（调研归纳）

### 五步闭环

```
观察 Observe → 诊断 Diagnose → 变异 Mutate → 验证 Verify → 保留 Retain
      ↑                                                │
      └──────────────── 反馈闭环 ─────────────────────┘
```

没有验证与保留，只是自嗨；没有独立 evaluator，会 reward hacking。

### 七个进化对象（由便宜到贵）

| 层 | 对象 | 代表 | 我们的状态 |
|---|---|---|---|
| L1 | Prompt | Self-Refine / OPRO | 未做 |
| L2 | 记忆 | Reflexion / Mem0 | `state.json` / `evolution.json` 有雏形 |
| L3 | 工具 | Voyager / ToolMaker | Cordis 服务化，未自造工具 |
| L4 | 工作流 | AFlow / ADAS | pipeline 固定，未搜索 |
| L5 | 训练数据 | Absolute Zero | 只有 provenance 标签，缺质量标签 |
| L6 | 奖励/评审 | SPIN / judge | world-bible 硬门 + peasy review |
| L7 | 权重/代码 | DGM / Gödel Machine | 未做；当前只到特征层 |

### 三条技术路线

1. **推理期**（不改权重）：prompt/记忆/工具，成本低、上限受基础能力限制；
2. **训练期**（改权重）：SFT/RL/自博弈，成本高、需强验证；
3. **系统期**（改架构/代码）：DGM 类，风险最高，必须有沙箱与回滚。

### 三条安全法则

- 生存：自我修改不能破坏稳定性；
- 卓越：不得回归既有性能；
- 进化：在前两条下才允许改动。

## 二、自研 AI 升级清单

### P0（已落地）

- [x] 特征层：char / token / AST / hybrid 四种模式；
- [x] 候选搜索：每轮训练评估四模式，选验证分最高；
- [x] 模型注册：`output/models/peasy/{current.pkl, meta.json, versions/}`；
- [x] 基线比较：候选低于当前 baseline 不晋升，回载旧模型；
- [x] 回滚：`model_store.rollback()` 可切回上一版本；
- [x] 审计：`meta.json` 记录 mode/accuracy/candidates/parent/sha256。

### P1（下一步，最优先）

1. **质量标签**：用卡片硬门 pass/reject、编辑采纳记录替代 provenance；
2. **数据扩容**：人写 ≥1000 条、分组 CV，解决 test 15 条的抖动；
3. **校准**：temperature/isotonic，再定 accept 阈值；
4. **后端契约**：`ModelBackend.generate/classify`，peasy 与 native 多模态双 provider。

### P2

5. 上下文进化：阈值/提示词候选网格，gate 分数做适应度；
6. 工作流进化：pipeline 阶段顺序/开关的候选搜索；
7. 记忆进化：失败案例写入 `evolution.json` 并在下轮召回。

### P3

8. 权重更新（SFT/LoRA）——本机算力不足，先不碰；
9. 代码自修改（DGM 类）——必须有沙箱、独立 evaluator、人工放行。

## 三、P0 验收

`meta.json` 示例：

```json
{"mode":"token","accuracy":0.933,"candidates":{"char":0.733,"token":0.933,
 "ast":0.467,"hybrid":0.933},"parent":null,"version":"20261204-165827",
 "sha256":"43605bc05e5c28a2"}
```

第二轮 char 1.0 > baseline 0.933，晋升并记录 parent。低于 baseline 时回载旧模型。

## 四、红线

- 小样本点估计不直接 promotion；需重复 run / 置信区间；
- evaluator 不可被优化器修改；
- 任何权重/配置更新必须过 gate，保留可回滚版本；
- 没有质量标签前，不把 review 的 accept 当“质量提升”。

## 五、P1 第一轮进展（2026-12-04 17:0x）

- **数据扩容**：人写语料从 74 → 600 条（全 write `正文` 按句切分，300 good + 300 退化 bad）；
- **质量标签**：不再用 provenance，改为「人写原句 = good / 人写退化句 = bad」，
  只学质量退化，不学来源；
- **四模式重比**：char 0.742 / token 0.875 / AST 0.842 / **hybrid 0.892（best）**；
- **模型注册**：hybrid 版本 `20261204-170144`，accuracy 0.925，已晋升；
- **选样**：生成稿仍 0 accept，但新增 `top` 分位（P(good) 前 10%），
  本轮 3 条中 1 条进 `top`；evolve 动作 `review_top`。

仍未解决：

- 没有「人写采纳的生成稿」正样本，accept 仍为 0；
- quality 标签是合成的，只能证明「能识别退化」，不能证明「能识别好文」；
- 校准未做，0.6 阈值是拍的。

## 六、P1 第二轮：人工反馈回路

新增 `python main.py feedback --role good --limit N`：

- 从 `selected.jsonl` 取 `top/audit` 行；
- 写入 `output/labels/quality.jsonl`；
- 下一轮 `train` 把它们并入 good/bad 样本。

实测：标 1 条 top 为 good 后，samples 600→601，review 出现 **accept=1**。
但仍暴露一致性问题：同一轮 `select` 记 accept=0、只把该条记 `top`，
说明 review 与 select 的阈值/角色判定未共用同一函数——下一轮应先抽公共判定，
再谈 accept 阈值。

## 七、P1 第三轮：统一判定 + 置信度校准

- 新增 `easy_ai/ai/decision.py`：review 与 select 共用 `decide(label, confidence)`，修掉角色分叉；
- 新增 `easy_ai/ai/calibration.py`：temperature scaling + ECE，分类器带 `temperature`；
- 本轮 `temperature=1.1`，记录进 `meta.json`；
- 结果：601 样本 / 121 test，token 0.884；review 仍 0 accept（5/5 bad），
  select 1/5 进 `top`。

说明：校准只让置信度更诚实，不能凭空造出正样本；accept 仍受「反馈样本太少」限制。

## 八、peasy 现有算法盘点

不是「没引入算法」：`easy_ai/ai/` 已有

- `textcnn.py` + `NeuralMatcher`（TextCNN 生成/重排）；
- `neural.py` 的 `MiniMLP` / `NeuralIntentClassifier`；
- `matchers/` 的 Markov、Fuzzy、Regex、Retrieval；
- 新增 `features.py`、`calibration.py`、`decision.py`、`model_store.py`。

下一候选：把 `TextCNN` 接进候选搜索，与 MLP/特征哈希同台比，而不是再造一个 CNN。

## 九、P1 第四轮：引入线性 softmax，优化现有 MLP

新增 `easy_ai/ai/linear.py`：L2 多项逻辑回归 + 类权重，适合小样本。

同数据（601 条 / test 121）对比：

| 算法:特征 | accuracy |
|---|---|
| mlp:char | 0.711 |
| mlp:token | 0.843 |
| mlp:ast | 0.835 |
| mlp:hybrid | 0.868 |
| linear:token | 0.835 |
| **linear:hybrid** | **0.876（best）** |

pipeline 已把 linear 纳入候选，`best_mode=linear:hybrid`，模型注册版本
`20261204-171434`。评审结果从「全 bad」变为 **accept 4 / audit 1 / negative 0**，
evolve 动作 **`promote_accept`**。

风险：

- test 121 条仍是单次切分，0.876 与 0.868 的差距不显著；
- temperature 落在网格下界 0.5，说明校准在锐化置信度，可能过度 accept；
- 需要重复 run / 置信区间后再决定是否固定用 linear。

## 十、TextCNN 的定位

`easy_ai/ai/textcnn.py` 是**字符级下一 token 语言模型**，不是分类器；
`NeuralMatcher` 用它做生成/重排。不能直接与 MLP/linear 的分类 accuracy 对比。
若要用，应作为「生成质量」特征或重排器，而不是分类候选。

## 十一、P1 第五轮：5 折 CV + 级联路由

5 折 CV（600 条质量标签）：

| 模型 | 均值 ± 标准差 | folds |
|---|---|---|
| mlp:hybrid | 0.883 ± 0.034 | .867/.875/.917/.925/.833 |
| **linear:hybrid** | **0.883 ± 0.015** | .892/.875/.892/.900/.858 |

均值相同，**线性方差约为 MLP 的一半**，更适合做稳定基线。

新增 `easy_ai/ai/backend.py`：

- `PeasyBackend`：小模型快筛；
- `NativeBackend`：原生多模态占位，未配置时明确不可用；
- `route(text)`：`fast_accept` / `review` / `escalate` 三档。

实测 `python main.py route --text ...` → `fast_accept / good / 0.924`。

调研依据：级联用小模型先跑，置信度不足再升级；阈值应按成本-质量在验证集上标定，
且高风险请求应默认升级，不能只看省钱。

## 十二、P1 第六轮：阈值按验证集标定

不再手拍 0.6：

- `operating_threshold()` 在验证集上搜「precision ≥ 0.9 时覆盖率最大」的阈值；
- 本轮：accept=0.74，coverage=0.372，precision=0.911；escalate=0.518；
- 写入 `meta.json`，`route` 默认使用标定值；
- review 5 条：accept 2 / negative 3，select 与 review 一致。

仍然存在：

- test 121 条单次切分，阈值本身也有方差；
- 质量正样本仍少，coverage 只有 37%；
- native 多模态后端仍是占位。


## 十三、P1 第七轮：数据 artifact + 独立 holdout（对标 llamafarm-forge）

新增 `tools/build_dataset.py`：

- 产出 `data/train.jsonl` 与 `data/manifest.json`；
- 按文本 hash 固定切分 **train 506 / val 103 / test 89**；
- 金标文本从训练集剔除，避免泄漏；
- 来源分 human / degraded / machine / feedback。

训练改为只消费 artifact：

- 候选模型在 **val** 上选型；
- 最终分数在 **test** 上报（当前 test_accuracy **0.876**，val 0.864）；
- 晋级比较 baseline 的 `test_accuracy`，不同口径不比较；
- meta 记录 dataset_sha256。

与 llamafarm-forge 的差距：

- 已有「评估驱动晋级 + 回滚」；
- 仍缺自动数据生成/增强与训练任务编排；
- 与 emotion-llm-lab 的双仓隔离只做到「数据 artifact 隔离」，未拆物理仓。
