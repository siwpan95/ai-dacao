# 施工日志

格式：`T编号 | 日期 | 改前 → 改后 | commit | 备注`
没有日志的项不算完成。

| 编号 | 日期 | 改前 → 改后 | commit | 备注 |
|---|---|---|---|---|
| T01 | 2026-12-04 | CI 锁 `peasy-ai==1.1.0`（无 quality 模块）→ `>=1.8,<2` | `6723106` | 干净 venv（1.12.0）实测 `status` rc=0 |
| T02 | 2026-12-05 | gate 21.8 s → **2.8 s**；pipeline 25.4 s → **6.2 s** | 本轮 | 三档（fast/deep/hygiene）+ fast 档检查器并发（4 路）；结果一致：错误 0 / 警告 2 / 提示 271 |
| T03 | 2026-12-05 | 残留 3.0 MB（`packages/peasy-ai` 1.4 + `output/peasy-test` 1.6）→ 0 | 本轮 | 冗余三查：代码零引用、`bundles/peasy-ai.bundle` verify 通过；`PEASY_RELEASE.md` 标注过期 |
| T04 | 2026-12-05 | `F:/models` 7 处 → **0** | 本轮 | 6 处代码/配置 + README 一行；`span --tokens` 默认改 None |

## T04 的一个副作用（必须记账）

去掉硬编码后，评测不再自动挂载 `F:/models/.../tokenizer.json`。实测两种口径：

| 口径 | accuracy | precision_good | recall_good | ECE | 报告字段 |
|---|---|---|---|---|---|
| 无 tokenizer（char 退回） | 0.781 | 0.696 | 1.000 | **0.224** | `tokenizer: "none"` |
| 有 tokenizer（sha256:dc637cbf6a67） | 0.781 | 0.696 | 1.000 | **0.192** | `tokenizer: "sha256:dc637cbf6a67"` |

判定结果完全相同，**只有 ECE 变了 0.032**。

这说明两件事：

1. 历史报告里的 ECE 0.192 是**依赖仓外文件**得出的；换机（无该文件）会静默得到 0.224。
   这正是 R5「对象注入绕过 tokenizer spec」的真实代价，此前只被记成「可能导致抖动」。
2. 基线对比（T18）必须把 `tokenizer` 口径写进报告并参与比较：
   口径不同时拒绝比较（退出码 2），而不是给出一个「看起来正常」的差值。

已在 `tools/eval_gold.py` 的输出里增加 `tokenizer` 字段（`none` 或 `sha256:<12位>`）。

| T05 | 2026-12-05 | 0 个 schema → 7 个（`contracts/schemas/`） | 本轮 | 见下方「按实测校正」 |
| T06 | 2026-12-05 | 无校验器 → `contracts/validate.py`（子集实现，无三方依赖） | 本轮 | 未实现的关键字**报错**而非跳过 |
| T07 | 2026-12-05 | 无迁移工具 → `tools/migrate_data.py --check/--apply` | 本轮 | 实测 0 问题；`--apply` 只做无损推导（manifest 的 sha256/counts） |
| T08 | 2026-12-05 | 4 个写入点接入 `guard()` | 本轮 | pipeline-state / label / dataset+manifest / ledger；`PEASY_STRICT=1` 实测全链绿 |

## T05 按实测校正了清单里的字段假设

清单 v1.1 的字段表是照改造计划书写的，实测后有三处不符，已按真实数据定 schema：

| 契约 | 清单原假设 | 实测 | 处理 |
|---|---|---|---|
| `dataset.v1` | `split` 可选、数据里没有 | **有**：`build_dataset.py` 按 sha256 分桶写入 `split` 与 `sha256` | 两者都设为可选但实际存在；`split` 不是随机划分，schema 描述里写明 |
| `ledger.v1` | 必填 `id` / `license` | 只有 `kind` / `path` / `count` / `sha256` | `id`/`license` 设可选（历史条目无法回溯许可，不伪造）；新写入时建议带 |
| `pipeline-state.v1` | 每 stage 有 `status/started/ended` | 只有 `ok` / `result` / `ms` | `status/started/ended` 设可选，待 T14 改写入格式 |
| `selected.v1` | 5 个字段 | 12 个（多 `id/ts/seed/fingerprint/template/skeleton/slots`） | 全部保留，生成器元数据是复现生成的必要信息 |

另新增第 7 个契约 `dataset-manifest.v1`（`data/manifest.json` 本就存在，一直没被 schema 管）。

## 校验器的可信度用负向用例证明

`tools/contract_selftest.py`：15 条坏数据必须报错且带字段路径、3 条合法数据必须通过、7 个 schema 的关键字必须都被实现。
实测全过。没有这层，「0 问题」可能只是校验器不工作。

- **T20（提前）** 2026-12-05：训练后无条件改现役 → **金标门否决**（本轮，P0 级污染源）

## T20 为什么必须提前（施工中发现的第三个真缺陷）

跑 strict 全链时，一次训练把现役模型从 `20261204-192436` 换成了 `20261205-005838`。
两个模型在金标上的表现：

| 模型 | 训练 val | 训练 test | 金标 accuracy | precision_good | ECE |
|---|---|---|---|---|---|
| 20261204-192436（旧，已回滚恢复） | 0.854 | 0.843 | **0.781** | 0.696 | 0.224 |
| 20261205-005838（新，被晋升） | 0.874 | 0.888 | **0.750** | 0.667 | 0.253 |

训练指标更好、金标更差。原因是晋升用 `val_accuracy` 择优，而 val 来自同一份构造数据集
（人写 + 退化 + 机器），与金标的分布不同源。

后果不是「模型差一点」，而是：**每跑一次 pipeline 都可能悄悄换掉现役模型，且没有任何提示**。
这条不修，后面所有基线对比（T18）都建立在流沙上。

修法（在 `peasy_service.train_reviewer`）：

1. 训练前先量一次金标（事后无法再测「旧模型」）；
2. 训练后若 `promoted`，再量一次新模型的金标；
3. 新金标低于旧金标（容差 0.005）→ 调 `model_store.rollback()`，`promoted` 改 False，
   返回 `rejected_by_gold` 记录前后数字与版本。

实测证据（连跑三次 pipeline）：

```
run 1  promoted False  rejected False  val 0.874
run 2  promoted False  rejected True   val 0.864   ← 晋级后被金标门回滚
run 3  promoted False  rejected True   val 0.864   ← 同上
eval   0.781 / 0.696 / 0.224  version 20261204-192436   ← 基线未被污染
```

遗留：`train` 返回的 `version` 仍是「训练产物版本」，回滚后与现役版本不同。
T14 改 state 结构时把两者分开（`trained_version` / `active_version`）。

| T09 | 2026-12-05 | 服务直接互调 → `ports/` 五个 Protocol | 本轮 | quality 完整；其余四个只声明接口，不强行改写 |
| T10 | 2026-12-05 | 无 → `adapters/{quality_inproc,quality_stdio}.py` | 本轮 | stdio 用环境变量把 model_dir 传给子进程（实测生效） |
| T11 | 2026-12-05 | `peasy_service` 直接 `QualityService(...)` → 只持端口 | 本轮 | 优先级：env > cordis config > peasy config > 默认 |
| T12 | 2026-12-05 | 无 → `tools/contract_smoke.py` | 本轮 | 两 transport 六方法字段完全一致 |

## W2 的实测结论

| 检查 | in_process | stdio |
|---|---|---|
| `status` 的 peasy 行 | contract v1 / 20261204-192436 / char | **完全相同** |
| `route` 长句 | `fast_accept / good / 1.0` | **完全相同** |
| `contract_smoke` 六方法 | 通过 | 通过 |

`train` 在冒烟里用不存在的数据集调用，**期望报错**并确实报错——能报错说明端口签名对、
异常能从子进程还原回调用方。

`peasy_service` 不再 import `easy_ai.quality`：它只 import `app.wiring.build_quality`。
这条是「契约优先」真正落地的地方——之前虽然走的是 QualityService，但实现细节仍直接
写在服务里，换 transport 要改服务；现在只改装配函数。

遗留：`ports/others.py` 的四个端口目前只有声明，`pipeline` 仍直接调 `ctx.write` / `ctx.paixu`。
按清单「先做五个，够用就停」，端口化在 W3 拆 stage 时一并接（stage 函数收端口，而不是收 ctx）。

| T14 | 2026-12-05 | stage 项只有 `ok/result/ms` → 加 `status/started/ended/input_hash` | 本轮 | `pipeline-state.v1` 契约 0 问题 |
| T15 | 2026-12-05 | 全局 fingerprint（**不含训练集**）→ 逐 stage `input_hash` | 本轮 | 见下方实测 |

## T15 修的是「改了数据也不重训」

旧 `_fingerprint()` 只含 `n` / `seed` / `gold.jsonl` / `git HEAD`，**不含 `data/train.jsonl`**。
`--resume` 时指纹不变 → 跳过 train → 继续用旧模型，且没有任何提示。

改成逐 stage 的 `input_hash` 后（`train` 看数据集 sha，`eval` 看金标 sha + 现役模型版本，
`generate` 看 n/seed，`review`/`select` 看 archive，`evolve` 看 selected）：

```
改一行 data/train.jsonl 后 --resume：
scan skipped · generate skipped · check skipped · gate skipped
train OK   ← 只重跑依赖数据的这一项
eval skipped · review skipped · select skipped · evolve skipped · span skipped
```

恢复数据后再 resume，train 又跑一次（hash 回到旧值，与上次记录的不同），其余仍跳过。

`eval` 在 train 之后 skip 是**正确的**：train 被金标门拦下、模型版本未变，
所以 eval 的输入（金标 + 模型版本）没变。若 train 真的晋级，`eval` 的 hash 会变并重跑。

| tokenizer 收回 | 2026-12-05 | 依赖 `F:/models/...` → 仓内 `vendor/tokenizer/`（2.0 MB） | 本轮 | 见下方 |
| T16 | 2026-12-05 | 只能全链 → `pipeline --stage eval` / `--list-stages` | 本轮 | 单跑 1.0 s，保留其他 9 个 stage 记录 |
| T17（候选） | 2026-12-05 | 无候选 → `eval/gold-candidates.jsonl`（125 条）+ `docs/GOLD-REVIEW.md` | 本轮 | **等人工复核**，`--finalize` 已可用 |
| T19 | 2026-12-05 | 阈值拍脑袋（0.75/0.55）→ `--sweep-thresholds` 曲线 | 本轮 | 见下方「曲线揭示的问题」 |

## tokenizer 收回

| 项 | 值 |
|---|---|
| 文件 | `vendor/tokenizer/deepseek-r1-1.5b.json`（2,015,040 B） |
| sha256 | `dc637cbf6a673f4135fd541e4f0a69305872401e07d0d59ffca9fec87a98ab44` |
| 上游 | DeepSeek-R1-Distill-Qwen-1.5B（GGUF v3，qwen2 架构）；仅词表与合并规则，不含权重 |
| 记账 | `vendor/tokenizer/README.md` 记录来源、许可、借用范围、重新导出方法 |

收回后默认口径回到 **ECE 0.192**（之前去盘符后是 0.224）。三项复现验证：

```
PYTHONHASHSEED=0/1/4  → 0.781 / 0.192 / sha256:dc637cbf6a67  三组完全一致
cwd=/tmp 跑绝对路径     → 0.781 / 0.192                       不依赖工作目录
```

## 阈值曲线揭示的问题

`python main.py eval --sweep-thresholds`：

| 阈值 | 自动判定 | 覆盖 | 精度 | 错判 | 升级人工 |
|---|---|---|---|---|---|
| 0.50 | 32 | 100% | 78% | 7 | 0 |
| 0.70 | 30 | 94% | 80% | 6 | 2 |
| 0.80 | 29 | 91% | 83% | 5 | 3 |
| 0.95 | 24 | 75% | 83% | 4 | 8 |

**精度基本不随阈值上升**（78% → 83%），只有覆盖率在掉。正常校准良好的分类器应该是
「阈值高 → 精度明显高、覆盖明显低」的陡峭权衡。

这说明模型的置信度与正确性相关性弱（与 ECE 0.192 同源）：
**提高阈值几乎换不来精度，只会把更多样本推给人**。所以现阶段调 accept/escalate
阈值收益有限，瓶颈在模型校准，不在阈值选型。

## T17 候选集与 v1/v2 对比（关键）

候选 125 条：good 72（按书名分层，每本 ≤6）、bad 37（生成器真实输出）+ 16（构造退化）。

用**未复核**的 v2 跑现役模型：

| 指标 | v1（32 条，构造 bad） | v2（125 条，含真实生成） |
|---|---|---|
| accuracy | 0.781 | **0.608** |
| precision_good | 0.696 | 0.619 |
| recall_good | 1.000 | 0.833 |
| system_accuracy | 0.906 | **0.640** |

结论：**0.781 是「认退化指纹」的成绩，0.608 才是「判质量」的水平**。
`system_accuracy` 从 0.906 掉到 0.640 说明规则门在真实生成文本上几乎不触发——
它只对「去标点 / 重复」这类构造退化有效。

v2 未经人工复核，绝对值可能有波动，但趋势明确：**T18 的基线必须建在 v2 上**。
建在 v1 上等于继续自欺。

| T18 | 2026-12-05 | 只有绝对值门 → 基线对比 + 报告落盘 + 三条退出码 | 本轮 | 见下方 |
| T20（补） | 2026-12-05 | 只拦「变差」→ 分三档决策（明确提升 / 连续三次 / 回滚） | 本轮 | 判据已落地，但触发不到，原因见下 |

## T18 的三条退出码（都实测过）

| 场景 | 退出码 | 实测 |
|---|---|---|
| 同金标、同口径、无劣化 | 0 | v2 比 v2 基线 → 0 |
| 准确率跌 > 0.02 或 ECE 涨 > 0.05 | 1 | 伪造 accuracy 0.95 的基线 → 1 |
| 口径不同（tokenizer 或金标不同） | 2 | v1 比 v2 基线 → 2 |

第三条是刻意的：**拿 char 口径的结果去比 hybrid 口径的基线，差值没有意义**。
32 条和 125 条上的 0.78 也不是同一件事，所以 `dataset_sha256` 不同同样拒绝比较。

报告落盘 `output/eval/<日期>-<模型版本>.json`，符合 `report.v1`（含 `tokenizer`、
`dataset_sha256`、`created_at`）。基线 `output/eval/baseline.json` 带 `provisional: true`
——**它是 v2 上建的，而 v2 还没人工复核**，字段写明，不冒充正式基线。

pipeline 的 eval stage 只做**回归门**（`--min-accuracy 0` + `--baseline`），不做绝对门：
绝对门（0.75）是发布门，属于人的决定；每次跑 pipeline 都卡它，会让「模型还没达标」
变成「流水线不能用」。

## T20 触发不到的原因（重要）

给 train 加了分三档的晋级决策（提升 ≥0.02 直接保留；否则看最近三次；都不满足则回滚），
但实测两次 `--stage train` 都是 `promoted: False` 且 `rejected` 为空 —— 说明
**peasy 在晋级前就把候选模型丢了**：

```python
# peasy facade.train()
baseline_test = load_meta(model_dir).get("test_accuracy")
if test_accuracy < baseline_test:
    promoted = False
if promoted:
    save(best[2], ...)      # ← 不晋级就不 save，候选模型根本没落盘
```

两个后果：

1. 判据是「不低于历史最优 test_accuracy」，而 test 来自同一份数据，**棘轮效应**：
   历史最优越来越难被超过，训练会永久冻结在现役模型上。这就是摸底时看到的
   「train 空转」的真正机制。
2. 不晋级的模型不落盘，本仓拿不到候选，无法「主动晋升」。

当前状态：**防污染目标已达成**（peasy 不晋升更差的，本仓金标门再兜一层），
但「连续三次优于现役」这条判据触发不到。

解法需要改 peasy：`train(..., promote="auto"|"never"|"force")`，
`never` 时也落盘候选，由调用方决定晋级。属于 peasy 1.13.0，不在本轮。

## 顺带修掉的参数透传 bug

`main.py eval --gold x` 报 `expected one argument`：`nargs=REMAINDER` 与
`parse_known_args` 组合会把 `--gold x` 拆成 `extra=["--gold"]` 与 `rest=["x"]`，
值丢失。改成直接透传 `sys.argv[2:]`，不再维护两份参数表。

- **T13** 2026-12-05：stage 是 10 个 lambda → 命名方法 + `stages_map()`（行为不变，全链 10 个 ok，单 stage 保留 10 条记录）

## T13 与清单形式的偏离

清单写的是 `app/stages/{scan,generate,...}.py`（每个 stage 一个文件）。实际做成
`PipelineService` 里的命名方法 + `stages_map()`，理由：

- 每个 stage 只有 5–10 行，拆成 9 个文件会让导入链变长，收益只是形式上的；
- `--stage`、`--list-stages`、逐 stage `input_hash` 这些**行为目标**都已达成，
  它们不依赖 stage 是否分文件；
- 本轮已三次修改 pipeline 调度（T14 状态结构、T15 输入哈希、T16 单 stage），
  继续叠加文件级重构会提高回滚难度。

真正需要拆的信号是：某个 stage 长出自己的依赖、或需要独立单测。届时按依赖边界拆，
而不是按名字拆。

| E1 | 2026-12-05 | 训练集 698 → 1,194（人写 600 / 退化 299 / 生成 293） | 本轮 | **负结果**：金标 0.672 → 0.632，数据越多越差 |
| 口径修正 | 2026-12-05 | 评测按「模型是 hybrid 就注入 GGUF」→ 按 `manifest.tokenizer` 的 spec | 本轮 | 训练用 char、评测用 GGUF，口径不一致；修正后现役 0.608 → **0.672** |
| peasy 1.13 | 2026-12-05 | `save(promote=)` / `load_version` / `promote(version)` / `train(promote=never)` | 本轮 | 让「候选先评估、后上线」成为可能，解开棘轮 |

## 能力轨第一次实验（E1）：扩标注无效

四组对照，同一套参数、同一份金标：

| 数据集 | 条数 | 训练 test | v2 金标 acc |
|---|---|---|---|
| 原始 | 698 | 0.888 | **0.672** |
| 扩量 | 1,149 | 0.883 | 0.656 |
| 不重叠 | 1,194 | 0.949 | 0.632 |
| 纯真实（无退化） | 598 | **0.984** | **0.584** |

数据越多金标越差、训练指标越高金标越差。原因：训练集 bad 大量是「去标点 + 重复」的
构造退化，金标 bad 是真实生成；样本越多，模型越确信「没标点就是坏」。

结论：**加数据不是解法**，训练集内的 val/test 不能作为决策依据。
下一步是 E2（让训练 bad 与金标同源）与 E3（检查表分解）。详见 `docs/ABILITY-TRACK.md`。

## peasy 1.13.0 落地（2026-12-05）

| 项 | 内容 |
|---|---|
| PyPI | `1.13.0`（wheel + sdist，twine check 双 PASSED） |
| Gitee | Release `v1.13.0`（id 1408810） |
| Git | peasy `cbf55e9` + tag `v1.13.0`；双远端一致 |
| ai-dacao | 依赖改为 `peasy-ai>=1.13,<2`；venv 装 PyPI 版（非 editable）验证通过 |

实测（PyPI 1.13.0，非本地路径）：

```
pipeline --stage train → 候选 20261205-020745
金标 0.624 < 现役 0.672 → held
rejected: {"kept": "candidate in versions/, current unchanged"}
现役仍是 20261204-192436
```

这条链路走通了：**训练产出候选 → 本仓用金标评估 → 不达标就只留 versions/，不动现役**。
之前 peasy 的棘轮让「改进无法落地」，现在反过来——「改进可以评估，噪声进不来」。

顺带修掉：同一秒内连续训练会撞版本号并覆盖前一个 pkl；三处测试硬编码 `1.12.0` 改为读 `_version.VERSION`。

- **T21** 2026-12-05：pipeline 无观测 → 每 stage 一个 span + `main.py trace`（一次运行一条 trace，10 个 span）

## T21 的一个命名澄清

清单写的是「`span` 服务改为 `easy_ai.telemetry` 薄适配」。实际读了代码才确认：
`stack/services/span_service.py` 做的是**内容坐标校验**（AST / 卡片 / token 数），
与观测无关，只是名字撞了「span」。

所以 T21 落在两处，而不是改 `span_service`：

1. `PipelineService` 持有 `easy_ai.telemetry.Tracer`，每个 stage 一个 span
   （`pipeline.<name>`，`kind=step`，带 `stage` / `run_id` / `stage.ms`）；
2. `main.py trace [--limit N] [--detail]` 读同一份 jsonl（`output/traces.jsonl`），
   格式与 `peasy-ai trace doctor` 通用。

实测一次全链：

```
46dcb3e8162e  spans=10  total=6558ms  2026-12-05 02:08:57
  pipeline.scan 39.9ms / generate 428.3 / check 68.8 / gate 2726.3 / train 2616.8
  eval 214.8 / review 4.2 / select 5.2 / evolve 1.9 / span 451.7
```

`span_service` 保持原样——它校验的是内容，不是运行轨迹。

| T22 | 2026-12-05 | docs 顶层 17 个 md -> **7 个**；10 个历史文档移入 `docs/archive/` | 本轮 | 归档不删除，索引见 `docs/archive/README.md` |
| T23 | 2026-12-05 | `0.1.0` -> **`1.0.0`**；新增 `CHANGELOG.md` | 本轮 | 五项回归全过 |

## T22 归档了什么

| 保留（活文档） | 归档（`docs/archive/`） |
|---|---|
| `CONSTRUCTION-PLAN` 施工清单 | `REFACTOR-PLAN`（已被取代） |
| `CONSTRUCTION-LOG` 施工流水 | `RESEARCH-2026-12-04`（结论已并入） |
| `BASELINE-2026-12-04` 摸底 | `STATUS_REPORT`（快照过期） |
| `ABILITY-TRACK` 能力轨 | `RETROSPECTIVE` / `SELF_EVOLUTION` / `EVOLUTION_ROADMAP` |
| `PEASY_CONTRACT` 跨仓契约 | `REPO_SPLIT`（未执行） |
| `GOLD-REVIEW` 金标复核 | `PEASY_RELEASE` / `PEASY_REVIEW` / `GOVRULE_ADAPTER` |
| `DATA_LEDGER` 台账说明 | |

判断标准只有一条：**现在要按它做事吗？** 是则留，否则归档。
`docs/split/` 不归档 —— `tools/repo_split_check.py` 还在引用；`docs/references/` 是素材不是结论。

## T23 的验收（全部实测）

| 检查 | 结果 |
|---|---|
| `main.py status` | rc=0，六服务挂载，peasy 契约 v1 |
| `tools/contract_selftest.py` | 15 负向 / 3 正向 / 7 schema 全过 |
| `tools/migrate_data.py --check` | 0 问题 |
| `tools/contract_smoke.py --transport both` | 六方法字段一致 |
| `pipeline -n 1` | ok=True，10 stage，train held，eval 0.672 |
| `docs` 顶层 md | 7 个（目标 <=8） |

- **拆仓决策** 2026-12-05：无明文档 -> `docs/REPO-SPLIT-DECISION.md`（含四条实测）（本轮；结论：暂不物理拆仓，用 partial clone；拆法与触发条件写全）

## 拆仓决策的四条实测

| 方式 | 体积 | 能做什么 |
|---|---|---|
| 完整 clone | 238 MB（含 .git 89 MB） | 全部 |
| `--depth=1` | 149 MB | **不减体积**，只减历史（常见误解） |
| `--filter=blob:none --no-checkout` | 222 KB | 只取元数据；Gitee 支持 filter，实测通过 |
| `--filter=blob:none --sparse` + 代码目录 | **8.0 MB** | 改代码、契约自检、冒烟；status/pipeline 与内容 gate 跑不了 |

结论依据：1 人团队 + 无部署节奏 → monorepo 判据占优；拆仓的收益方是「未来的协作者与 CI」，
而这批人现在不存在；且拆完省的是「很少 clone 的代码侧」，天天写的内容仓仍是 170 MB。

触发条件写死四条（第二个只改内容的协作者 / CI 体积超限 / 内容需独立授权 / 总量破 800 MB）。

README 补了「先决定要哪一种检出」与 `PKM/index.json` 的生成步骤——
后者此前只在 CI 里出现，本地第一次 `status` 会直接 `FileNotFoundError`。

- **断点修复** 2026-12-05：select 的 accept 无消费者（链条断在这里） -> 新增 adopt / feedback 两段（本轮；见 `docs/PIPELINE-GAPS.md`）

## 两处判断纠正（记账）

| 我的说法 | 事实 |
|---|---|
| `PKM/` 是派生物、应 gitignore | **错**。`00-原子笔记/` 有 28 条带 frontmatter 的手写笔记，`01-MOC/` 与 `02-索引/` 三张登记表也是手写；只有 `index.json` / `graph.json` / `标签索引.jsonl` 是派生物 |
| 调研方向查 monorepo/LFS | **偏**。工具链问题该查「生成—筛选—采纳—回训」闭环；已补查拒绝采样、CharacterFlywheel、CIL、HITL |

## 已接的两段

- `adopt`：accept/top 落到 `adopt_dir`（默认 `output/pipeline/accepted/`），按 id 幂等；实测 4 条入库，复跑 added=0
- `feedback`：`p_good >= 0.8` 的 accept 进 `output/labels/quality.jsonl`，最多 5 条、按 sha 去重；实测 candidates=2 / added=1，复跑 added=0

全链从 10 stage 变 12 stage，`ok=True`。

## 接不上的一段（核心）

生成器词库是「打工人 / 凌晨三点的工位 / 需求变更群」，内容库是《蜀山》《华夏克苏鲁》
《廓者未名夜》《战锤》。**生成域与内容域不连续**：
accept 的段子写不进任何一本书；用《蜀山》正文做 rerank 语料是「拿仙侠口音给段子打分」
（实测 3.2 s，分数无意义）。

三条路都试过，结论一致：这不是接线问题，是目标域问题，需要定「生成器服务段子还是小说」。

- **方案** 2026-12-05：无「接下来做什么」的口径 -> `docs/PLAN-V2.md`（本轮；15 条缺口 / 四个批次 / 四件不做）

## PLAN-V2 的三条自纠（避免带着错误前提做计划）

| 之前的说法 | 核实 |
|---|---|
| `agent.contract.yml` 的 repo 写成 `ai-dacao-peasy` | **已过期**，现文件是 `repo: ai-dacao` |
| README 标题是「easy-ai — 通用 AI 对话框架」 | **误判**，那是 peasy 仓的 README；本仓是「AI大操练（ai-dacao）」 |
| CI「零证明力」 | **部分不成立**，现跑 status / gold schema / paixu tests / PKM build 四步；缺的是契约自检、迁移检查、双 transport 冒烟、eval |

外部报告是快照，四条待办里两条已被后续修改覆盖。归档时标了过期项，但没有逐条复核 —— 这次补上了。

- **W7** 2026-12-05：环未闭（accept 无下游）-> 骨架生成 + audit 入口 + 产出率统计（本轮；见 `docs/PLAN-V2.md` W7）

## W7 的六个交付与实测

| 交付 | 文件 | 实测 |
|---|---|---|
| 行级过滤 | `tools/textfilters.py: is_narrative_line` | 7 用例全过 |
| 骨架生成 | `tools/skeleton_gen.py`（约 200 行） | 蜀山 5/5 通顺；`--list-books` 报 12/32 可用 |
| 同段取样 | `skeleton_gen.compose` | 修掉「分句重复两次」 |
| n-gram 重排 | `skeleton_gen.NgramScorer` | 每条带 score |
| audit 入口 | `main.py audit list/accept/negative` | 改档成功，非法 id `updated: 0` |
| 产出率 | `evolve` 的 `template_stats` | 实录模板级 accept/audit 计数 |

顺带修 `selected.jsonl` 重复：34 行 → 12 行（按 role 优先级去重）。

`skeleton` 模式的产物写 `archive-skeleton/`，与 template 的 `archive/` 分开 ——
混在一起时 review 会把两种分布一起分档（实测 37 条里混进 5 条骨架产物）。

## W8 机制修复（2026-12-05）

用户判断：**写什么不是目的，怎么写才是；写什么是结果。** 本轮只修机制，不碰落点、不产内容。

- **B8 骨架倒排**：`compose` 抽样失败率 30.8% → **0.3%**；失败随分句数单调上升
  （2 分句 16% / 8 分句 71%），等于系统性丢长句骨架
- **B9 形状对齐**：产出与语料的形状总变差距离 0.109 → **0.021**
- **B10 max_clauses**：语料最大「段落」65 分句（每行一句、行间无空行），
  以上不建骨架；骨架 1001 → 610 种，越界产出 0
- **B11 闭环断点**：`review`/`select` 只读 `archive`，skeleton 产物写
  `archive-skeleton` → 骨架产出从未被分档。改 `_archive_dir()` 三处共用；
  实测 `generate 20 → review 28/2 → select 去重 20 → evolve accept 19`
- **B12 产出率回灌**：`shape_weights()` 频次 × exp(gain × (平滑产出率 − 先验))，
  少样本拉回先验；受控实验好骨架 12.5%→17.0%、坏骨架 4.5%→2.0%
- **B13 shape_check**：三条判据（TV ≤ 0.10 / 越界 0 / 失败率 ≤ 2%）+ 反向用例，
  蜀山 0.039、霜语 0.033，已进 CI
- **B7 落点**不再记为缺口：它是配置项，不是机制
- **B14 selected 分文件**：两模式共用一份会被覆盖（实测骨架证据 20 → 0）；
  新增 `stack/selected_io.py`，下游（adopt/feedback/evolve/audit）读并集
- **B15 input_hash 指向不存在的文件**：写的是 `archive/gen.jsonl`，实际是
  `products-<date>.jsonl` → 恒为 `"missing"`，review/select 的 resume 语义从 T15 起是假的；
  改 `_dir_sha()` 目录聚合
- **B16 反馈启动验证**：290 条真实证据、93 种骨架 → `adjusted_shapes` 0 → **14**
  （机制通了）；但 prior 0.928、权重仅 x0.93~x1.08 → 新增 `signal` 三档诊断
  （insufficient / weak / ok），把「机制没通」与「信号弱」分开
- **B17 `load_feedback` 默认指向旧文件名**：改了 5 处读取点漏了第 6 处
  （skeleton_gen 的 `--feedback` 默认还是 `selected.jsonl`），证据攒到 43 条仍 adjusted=0；
  改为接受目录、扫 `selected*.jsonl`
- **W9 文档收尾**：`BASELINE-2026-12-04.md` 归档（快照过期，活数据在 `output/eval/baseline.json`），
  docs 顶层 10 → 9；`PEASY_CONTRACT` 补「`train(promote=)` 必须显式传」，
  默认值保持 `auto` 不动（改默认是破坏性变更，保护应落在有评测集的一方）

## 复盘（2026-12-05，至 `8eea204`）

### 一、做完了什么（按波次）

| 波次 | 内容 | 可验证的结果 |
|---|---|---|
| W0 止血 | gate 拆三档 + 并发、去盘符、残留清理 | pipeline 25.4 s → **5.8 s**，gate 21.8 → 2.8 s，`F:/models` 7 处 → 0 |
| W1 契约 | 7 个 schema + 校验器 + 迁移工具 + 4 个写入点 | 15 负向 + 3 正向自检全过；按真实数据定字段，未按计划书想象 |
| W2 端口 | 5 个 Protocol + quality 双实现 + 配置切换 | 三个入口两种 transport 字段完全一致 |
| W3 拆 stage | 命名方法、逐 stage `input_hash`、单 stage、阈值扫描 | 改一行数据只重跑 train；单跑 eval 1.0 s |
| W4 评测 | 金标门、基线对比三退出码、T19 扫描、T17 候选 125 条 | 金标门拦下 2 次污染；退出码 0/1/2 各实测 |
| W5 收尾 | 文档 17 → 7、1.0.0、Gitee Release | 五项回归全过 |
| W6 可信化 | `require_root`、许可、CI 四步、PKM 派生文件出库 | 干净 venv 装后 rc=2 + 操作指引；PKM 跟踪 82 → 81 |
| W7 闭环 | 骨架生成、行级过滤、同段取样、rerank、audit 入口、产出率统计 | 7 用例过滤全过；12/32 本书可生成 |
| W8 机制 | 骨架倒排、形状对齐、`max_clauses`、三个闭环断点 | 失败率 30.8% → **0.3%**，形状距离 0.109 → **0.021** |
| W9 | 反馈启动验证、`signal` 三档、文档 10 → 9 | `adjusted_shapes` 0 → 14，但 **signal weak** |

### 二、没做完（逐条，含归属）

| # | 缺口 | 现状 | 归属 |
|---|---|---|---|
| 1 | 金标 v2（125 条）未人工复核 | 基线标 `provisional`；125 条里 37 条真实生成、16 条构造退化 | **人**：删行即入选，判据在 `docs/GOLD-REVIEW.md` |
| 2 | 训练 bad 与金标 bad 不同源 | E1 四组证明「数据越多金标越差」（0.672 → 0.584）；根因是训练 bad 为构造退化 | **人**：审校报告 2,558 条发现里 0 条文笔类，本仓拿不到真实坏样本 |
| 3 | v2 上 `0.672 < 0.75` 绝对门 | 未达标，且未降标准 | 能力轨，依赖 #1 #2 |
| 4 | E3 检查表分解（具体性/模板腔/空转） | 未做 | 依赖 #1 的标注 |
| 5 | `adopt_dir` 落点 | 配置就绪，落点未定 | 配置项，非缺口 |
| 6 | 产出率权重实际无效 | `prior 0.928`，权重 x0.93~x1.08，`signal: weak` | 依赖判官区分度，回到 #1 |
| 7 | 物理拆仓 | 决策不做，用 partial clone（8 MB 路径） | 已决，触发条件四条写死在 `REPO-SPLIT-DECISION` |
| 8 | `vendor/tokenizer` 实际不可用 | 见第三节 | **新发现，本轮已如实记账** |

### 三、本轮新发现的记账错误（此前文档写错了）

| 此前的说法 | 实测 |
|---|---|
| 该文件含 `merges`（BPE 合并规则） | **不含**。`tokenizer` 键只有 `model` / `tokens` / `scores` |
| 收回后「ECE 回到 0.192」说明用上了 DeepSeek 词表 | **不是**。`FileTokenizer.encode` 是逐字符查表，按行读 JSON（单行 → 词表 1 个键），编码**全是 0**；0.192 是「全零 token 特征」下的数字 |
| 借用范围「token 词表与 BPE 合并规则」 | 只有 token 字符串表与张量索引；权重数据不在（偏移 1.1 GB vs 文件 2 MB） |
| 现役模型在用这份词表 | **没有**。`meta.tokenizer` 是 `{"kind": "char"}`，本文件从未被加载 |

补充量化：151,936 个 token 里单字符 token 只有 **256** 个、单字中文 **0** 个；
一篇正文实测字符命中率 **39.5%**（命中的是 ASCII 与标点）。对中文不可用。

**这条错误的性质**：不是代码 bug，是「记账时把推测写成了结论」。
当时只验了「ECE 变了」，没验「为什么变」。已在 `vendor/tokenizer/README.md` 就地纠正。

### 四、自评：三类「看起来完成、实际没效果」

| 项 | 看起来 | 实际 |
|---|---|---|
| 产出率回灌 | `adjusted_shapes 0 → 14`，机制通了 | 权重只变 ±8%，产出分布不变（`signal: weak`） |
| tokenizer 收回 | 文件入仓、ECE 从 0.224 变 0.192 | 喂的是全零特征，与词表无关 |
| 基线 0.608 → 0.672 | 口径修正后指标提升 | 提升来自「不再注入 GGUF」，是正确的修正；但基线仍建在未复核金标上，绝对值不可当标准 |

共同点：**验证只到「数字变了」，没到「为什么变、变了是否意味着目标达成」**。
W8 之后补了 `shape_check` 的反向用例，就是针对这个毛病的；
但 W9 的 tokenizer 复核说明同类问题还在别处。

### 五、当前真实状态（一句话）

```
pipeline 12 stage ok=True   模型 20261204-192436   生成机制：失败率 0.3% / 形状距离 0.021

main.py eval                    → v1 金标 32 条：accuracy 0.781 / ECE 0.224 / tokenizer none
main.py eval --gold gold.v2     → v2 金标 125 条：accuracy 0.672（v2 未经人工复核）
```

两个数字不是同一件事：默认跑 v1（构造 bad 为主，指标虚高），v2 需显式指定。
反馈可通但 `signal: weak`（先验 0.928，权重仅 ±8%）。

链路上没有已知的断裂；**瓶颈不在工程，在标注**。

**语料规模（准确值，替换此前估算）**：272 个正文文件 / 262 万字符 =
**2.25 M token**（Qwen2 官方 merges 实测 0.857 token/字）。
此前按「1.5–2.5 字/token」估的 105–175 万是拿 GGUF 退化口径算的，偏低约 30%。
- **B18 token 互通**：peasy 1.14.0 的 `kind="hf"` 从占位变实现；
  `tools/tokenizer_parity.py` 10 条用例 0 分歧；`span_service` 词表改候选列表
  （hf 优先，GGUF 兜底），结果带 `tokenizer_source`
- **B19 同一文件两种口径差 116%**：hf 4,775 / gguf 10,315 token（6070 字符文档），
  不是此前估的 30%；技术文档英文多，merges 价值被放大
- **判官保持 char**：`mlp:token` 实测 0.503（接近随机）vs `mlp:char` 0.899，
  token 特征对文笔判断几乎无信息量，换 tokenizer 不会改善判官

## F1 文本处理框架（2026-12-05，`docs/FRAMEWORK-V3.md`）

按原始要求重做：「框架先搭全，默认不启用；按需启用，不是按需增量」。
此前三次用现状当需求（零依赖、parser 不做、write 侧无工具），已在计划书第一节逐条纠正。

### 交付

| 层 | 文件 | 默认状态 |
|---|---|---|
| L0 规范化 | `packages/paixu/paixu/textpipe/normalize.py` | **开**（`zh_prose`） |
| L1 切分 | 同包 `segment.py`（章/段/句/子句/词） | **开** |
| L2 标注 | 同包 `annotate.py`（词性/短语块/依存占位） | **关**（`off`） |
| L3 结构 | 同包 `types.py`（Document/Block/Sentence/Clause/Token） | — |

### 口径统一（F1 的核心验收）

三处括号口径此前互不一致：`count.py` 要求全角括号数为 0、`extract.py` 直接 strip、
我的 `textfilters.PAIRS` 做配对校验。现在 `normalize.measure()` **逐项复刻 count.py**，
由 `tools/test_normalize_parity.py` 对拍：

```
对拍 6 个真实文件 × 8 字段（han/paren/quote_l/quote_r/half/cont/paras/titles）
→ 0 处差异
```

### 句切分的边界（新增能力）

按标点裸切会把收尾引号甩到下一句，对白归属就丢了。实测 6 条用例全过：

| 输入 | 输出 |
|---|---|
| `他推开门。」` | 1 句 |
| `「走。」他说。` | 2 句 |
| `好……` | 1 句（连续标点不拆） |
| `真的吗？！` | 1 句 |
| `甲。乙！丙？` | 3 句 |

### 为什么不加 `textpipe` 的 cordis 配置

因为**还没有服务消费它**。刚吃过「配置有值但挡死更好路径」的亏两次
（`input_hash` 指向不存在的 `gen.jsonl`、`tokens` 写死 GGUF），
这次不先写空配置 —— F2 有消费方时再加。

### 为什么句法模型不随仓分发（这次理由站得住）

| 工具 | 源码许可 | 模型许可 |
|---|---|---|
| HanLP 2.x | Apache-2.0 | 中文模型「**仅供研究与教学使用**」，多语种 CC BY-NC-SA 4.0 |
| Stanford CoreNLP | **GPL-3** | — |
| jieba | MIT | 无模型（词典） |

分发即违约，与 MIT-0 冲突。所以 `annotate.ExternalAnnotator` 只留接口：
未装库时报明确错误并提示许可约束，不静默降级 ——
静默降级会让人以为在用句法，实际拿的是空结果。
- **F1.5 装配层**：`TextpipeConfig` + `Textpipe` + `TextpipeService` 一次建全，
  默认 `enabled: false`（每方法短路返回原值，调用方无需 if）
  - 纠正一个判断：怕「配置挡死更好路径」所以不写配置 —— 错。默认 off 时链路不同，
    不会执行；用「等有需求」回避仍是增量替代完整
  - 真风险是「开了但配错」，改由 `describe()` 兜住，`main.py status` 已能打印
  - 一行开启实测：false → true → 还原，status 三次都对
- **F2a**：`skeleton_gen --textpipe`（默认关）接入 L0；默认路径输出与之前完全相同
  - F2b（切分粒度统一）未做：会把子句从「行级标点切」变成「块→句→子句」，
    分句数分布整体变化，`shape_check` 三阈值需重新校准，必须单独一批
  - 踩坑：`from paixu.textpipe import build` 遮蔽模块级 `build()` → UnboundLocalError，
    改 `build as build_pipe`
- **F2b 切分统一**：`skeleton_gen.load_paragraphs` 改走 `build_document`（L1）
  - 先量后切：同款过滤下长度分布 TV **0.017**（第一轮 0.154 是因为两边过滤器不同，
    不是切分器差异 —— 过滤器做成 `clause_filter` 参数后立刻对齐）
  - 单元数 −19.7%：新切分把「引号内句号」当句末（`他说。` 独立成句）
  - 暴露真回归：新子句保留句号 → `"，".join` 拼出 `。，`；修 `join_clauses()`
  - **shape_check 补第四判据「连续标点 = 0」**：上面那个回归原三判据全过，是盲区；
    反向验证退回旧拼接立刻 rc=1
- **F3 规则版 L2 真接入**：`annotate(doc) -> doc`，pos 打在 L1 Token 上，chunk 用全局 offset
  - 先修 span 缺陷：一个句子的多个子句共用同一 `start`、`Document.text` 用单个 `\n` 拼块
    → span 整体错位且不报错；加 `*_spans` 切分 + `Document.raw` + `verify_spans()`
  - 三个规则 bug：`着` 同时在 u/p 组被 p 抢走、`了` 没进助词组、chunk 跨子句收集 token
  - de_phrase 左边界从「一个字」改成「扩到虚词/标点/动词」，F1 从 0.63 → 1.00
  - 基线（15 句 gold）：POS **0.901** / chunk F1 **1.000** / span 投影 **0 问题**
    （F1=1.0 是小样本产物，不做精度宣称）
  - gold 第一版保留逗号导致假低值 0.709；改「chunk 用文字片段、pos 只标 token」后回升
  - pipeline 加 `annotate` stage（generate 之后），config `enabled: false` 默认关、零开销
- **C1–C4 四份契约落地**（`docs/CONTRACTS-V3.md`）
  - C1：`Span` / `LayerArtifact` / `Document.layers`，键为 `layer:provider`，
    多 provider 并存不覆盖（F4 灰度对比的前提）
  - C2：`labels.py` 标签集；**兜底从 `n` 改成 `UNK`**
  - C3：`HANLP_POS` / `LTP_POS` 单向映射 + chunk 旧名别名（prep_phrase→PP 等）
  - C4：`eval/textpipe_edge.jsonl` 12 条 + `tools/check_textpipe_edge.py` 三条断言
  - **基线三段变化（关键数据）**：`n` 兜底 0.901 → `UNK` 兜底 **0.656 / UNK 32.8%**
    → 补通用高频字后 **0.954 / UNK 1.5%**。中间那个 0.656 证明原 0.901 有相当部分靠蒙。
- **F4 L2Provider 完成**：`provider.py` 三层分离（provider 忠于自身切分 / 投影统一裁决 / chunk 由规则统一算）
  - 三条边界裁决写死在 `project_spans`：完全落入 / 跨边界标 split / 未覆盖标 UNK（不猜）
  - `tools/test_provider_projection.py` 用假 provider 测 5 种边界（含 hallucinated 片段），5/5 过
    —— 投影层是 F4 唯一有判断逻辑的地方，必须能脱离 hanlp 测试
  - `tools/compare_providers.py` 出三方对照；未装的 provider 标「不可用 + 原因 + 许可提示」
  - 许可提示按 provider 分别写（把 HanLP 的说明复制给 LTP 是没核实过的推测）
  - pipeline 的 annotate stage 切到 provider 路径
- **跨域 UNK 46.4% vs 域内 1.5%**：先疑投影 bug，实测不是 ——
  UNK 全来自规则词表没覆盖的字（群/机器/茶水间/对齐/结）。
  gold 是域内测试，生成产物是跨域测试，差 30 倍。
  **这个差距就是 F4 存在的理由**；保留数字，当跨域监控指标用，不靠补词表粉饰
- **F5 一致性闸门**：`validate_document.py`（只遍历 doc 的四类断言）+ `check_pipeline_contract.py`（全链单测）
  - 四类：span 合法 / 层间对齐（按层区分 pos 一对一、chunk 边界对齐）/ 投影可逆 / 必填与标签合法
  - 校验器先错了一次：把 chunk 也按一查 → 61 文档全报错；chunk 本就跨 token，改按层区分后 61/61 自洽
  - **发现一条假检查**：`document.raw != text` 永远为 False（raw 就是传入的 text），
    篡改 gold 后仍 rc=0 才暴露；改成「gold token 数 == doc token 数」后篡改即 rc=1
  - 全链实测：产物 61 → 0 问题；gold 15 → 0 问题；POS 0.954
  - CI 加两项（validate --text / test_provider_projection）；
    check_pipeline_contract 不进 CI（依赖 gitignore 的产物目录，缺数据时静默跳过比不跑更糟）
- **与计划书的差异**：新增 validate_document 而不拆 shape_check —— 后者做分布统计
  （TV/越界/失败率/连续标点），需要语料分布与产物分布两组数据，不是「遍历一个 doc」能覆盖的。
  分工：validate 管单 doc 自洽，shape 管分布对不对。
- **域覆盖率测量（推翻 F3 的 0.954）**：`tools/coverage_report.py` 同一 annotator 跑三组
  - 正文语料（目标域）UNK **40.2%**（111,758 token）／生成产物 46.5%／gold **1.5%**
  - gold 是「同域自测」：自挑的 15 句、词表覆盖的常见字
  - **0.954 只说明能拟合 gold，不说明能覆盖要仿写的书**；已在 FRAMEWORK-V3 订正
  - 定位明确为「域内 baseline + 跨域报警器」，不硬补词表（40% 缺口不是补 200 字能填的）
- **UNK 告警落地**：`annotate` stage 超 20% 明说「标签不可信，要么扩词表要么换 provider」，
  实测 46.2% 时正确触发。UNK 标签本身合法，但不报警就会被当成「模型做了 46% 的判断」
- **自动词表（方向 1）**：`tools/build_lexicon.py` 从语料提高频字词补规则词典
  - 修正上轮说法：「用 BPE 做报警器」是错的 —— BPE 字节级几乎不 OOV，报警器永远不响；
    正确用法是反过来用 BPE 提词补词典
  - 两个坑：`tokens[id]` 是字节映射字符必须 `decode` 还原；必须排除规则已知字
    （否则 `的/一/我/是/不/了` 被标成名词，`两/十` 被标成名词直接坏掉数量短语识别）
  - 效果：正文 UNK 40.2%→**8.5%**、产物 46.5%→**3.2%**、gold 1.5%→**0.0%**；
    gold POS 准确率 0.954 不变
  - **但不能声称改进**：自动词表 1,255 条里 n:1254 / v:1，
    等于把 1,254 个字从「未知」变成「确定是名词」，正确性无标注可测；
    gold 没暴露是因为那 2 个字恰好就是名词
  - 定位：`--lexicon` 可选参数、默认不加载；需要「不落 UNK」的场景用，需要精确词性时不用
- **hanlp 真跑通**（`hanlp 2.1.5` + tok/pos 两个小模型，约 200 MB）
  - 26 条样本 / 271 token：rule UNK 8.9% / hanlp **5.5%**；hanlp **split 132**（48.7% 的 token 跨 L1 边界）
  - **与 rule 一致率 0.701** —— 换 provider 会改变约 30% 的标签，不能随手换
  - `v/n` 比例翻转：rule `n60/v50`，hanlp `v74/n65` —— 规则版把相当多动词当成名词，
    正好印证自动词表那 1,254 个 `n` 的可疑
  - hanlp 的 UNK 5.5% 是**映射缺口**（CTB9 有些标签在契约 12 类里无对应），不是模型不认识
  - 许可：中文模型「仅供研究与教学」，本仓不随包分发模型；config 仍是 `pos: rule`
- **方向 2 完成**：`build_lm_corpus` 切到 `build_document(line_filter=)`
  - 先量差异：token 1,812,716 → 1,852,384（+2.19%），块 +1.5%，
    但两流「同位置相同」只 2.4% —— 不是内容差，是块内拼接符不同导致序列错开
  - 代价：必须重训（token 流变了）。重训 9 分 29 秒：val loss **3.215 → 3.205**，
    perplexity 24.9 → 24.7，在噪声范围内
  - 结论只能说「换了没变坏」，不能说「更好」——口径统一是工程收益不是指标收益
  - 采样开始出现稳定角色名（海尔薇/陆拾/白朴/周崇），但 4M 参数长程一致照样崩
- **方向 3 联网核实**：LTP **不该装**
  - 原文：个人研究者商用需付费、企事业单位一律需付费（ltp.ai 与 GitHub README 一致）
  - 比 HanLP 更严，本仓 MIT-0 不能把它列为推荐
  - 找到真替代：**Stanza**（代码与 zh-hans 模型都是 Apache-2.0，可商用）
- **Stanza 进展**：`StanzaProvider` + `UPOS_POS` 映射已写入；模型已下（720MB→880MB）；
  卡在 `resources.json` —— 这是 stanza 登记处理器用的，手写两种结构都不对（KeyError / ValueError）
  - 猜了 30 分钟，**停在这里不继续猜**；正解是拿一份 stanza 自己生成的样例来抄
  - 手写的那份已删掉，避免下次误以为「配置写好了只是没生效」
- **Stanza 打通**（真因不是「结构猜错」，是 `resources.json` 本来就不该手写）
  - stanza 从 `raw.githubusercontent.com/stanfordnlp/stanza-resources/main/resources_1.15.0.json`
    下这份 541 KB 的索引（286 种语言的处理器清单），手写迷你版缺 `default_processors`/`packages`
  - 网络实测：HF / nlp.stanford.edu / raw.githubusercontent 全 000；
    **hf-mirror 200、ghproxy.net 200**。模型走前者、索引走后者
  - 加载验证：`他/PRON 把/ADP 册子/NOUN 放/VERB 在案/VERB 上/ADP` —— 分词比 hanlp 更接近词
- **三方对比（271 token）**：rule UNK 8.9% / hanlp 5.5% / **stanza 1.5%**；
  split 0 / 132 / **162**；与 rule 一致率 1.000 / 0.701 / **0.646**
  - stanza 的 split 更高不是缺点：它分词更接近词，与字级 L1 错位自然更多，投影层按 L1 切开即可
  - 三家 v/n 一致偏离规则版（n60/v50 → v74/n65 → v78/n68），印证规则版把动词当名词的系统性偏差
  - 定位：stanza = 推荐的外部首选（Apache-2.0 + UNK 最低）；hanlp = 对照；ltp = 不推荐
- **参考资料归档**：`docs/reference/2026-12-05/`（猜想.txt / 训练路线研究 48KB / 骨架 zip 已解压）
  - 附 README 写明来源、性质（参考不入代码路径）、与本仓 train_lm.py 的差异
  - 没把骨架并进 tools/：本仓 train_lm.py 已在跑且有基线，换骨架等于把已验证的换成未验证的
  - zip 内文件名是 GBK，`zipfile` 按 cp437 解成乱码，需 `encode('cp437').decode('gbk')` 转回
- **P1 完成：optimizer + rng 存档**（骨架 P3）
  - `train_lm.py` 加 `--resume` / `--probe`；checkpoint 存 optimizer / rng(torch+numpy+python) / step
  - `--probe` 用**固定 batch**（val_data 首段），不受 rng 影响 —— 随机索引会让对比失效
  - `tools/check_resume.py` 三条断言：三件套齐全 / **动量非零** / 续训后 probe loss 下降
  - 实测：stage1 step 429 / stage2 step 858，动量 27.98→31.11，probe loss 3.3667→3.1256（降 7.2%）
  - 与骨架 P3 的差异：用固定 batch probe 而非「第 1 步 vs 最后一步」——
    后者要求完全相同的随机状态，多线程加载或 GPU 非确定性算子下复现不了
  - 现役模型 `output/lm/gpt-4L256D.pt` 仍是旧格式（无三件套），未重训：成品不需要续训
- **内存实测**：MuMu 1565M + Everything 470M + wetype 280M ≈ 2.3G（加 standby 到 3G）；
  P1 不需要释放（4M 模型峰值 <1G），释放是为 P2 的 30M 准备
- **P2 完成：CUDA 版 torch + 3060 实测**
  - torch 2.15.0+cpu → **2.14.1+cu126**（cu126 索引最高只到 2.14.1；用 `pip index versions`
    查的，此前我用 `curl | grep` 解析 HTML 得出 2.9.1 是错的）
  - 对齐验证 `tools/check_gpu_parity.py`：cpu-fp32 / gpu-fp32 / gpu-bf16 三方对比，
    **gpu-fp32 vs cpu-fp32 相对差 1.17e-07**，bf16 差 5.25e-04（各自容差内）
    —— 容差按精度分开定，一刀切 1e-2 会掩盖 fp32 偏差
  - **GPU 加速比约 10 倍**：4L/256d 从 180 秒降到 17.6 秒
  - **A①（12L/768d，87.84M）在 12GB 上跑通，显存峰值仅 3.85 GB** ——
    骨架估「16-24G」高了 4-6 倍，原因是本仓词表收缩到 3,368（骨架按完整词表估）
  - A② 实测 **12.04M** 参数而非骨架说的 30M，同理
  - 回滚：`pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0+cpu`；
    变更前快照在 `output/torch-freeze-before-cuda.txt`
- **A④ 实测（24L/1024d，306.02M）**：显存 7.77GB/65% 能跑，但 **3 epoch val 4.887，
  比 A① 训 1 epoch 的 4.055 更差**；epoch 2（5.017）比 epoch 1（4.967）还高 —— 学不进去
  - 根因是**数据量与参数量不匹配**：1.85M token / 306M 参数 = 0.006，
    经验下限 1:10 需要 30.6M token，差 16 倍；Chinchilla 需要 6.1B，差 2470 倍
  - 语料池总量（所有书「正文」全纳入）1,830,349 字 ≈ 2.48M token，仍差 12 倍
  - 三档 val 与数据比吻合：A②(12M, 0.154) 3.700 / A①(88M, 0.021) 4.055 / A④(306M, 0.006) 4.887
  - **建议调整**：主用 A② 训到收敛，A① 作对照，A④ 留档等语料到 30M token
  - 不是显存问题，是数据问题；A④ 的显存与耗时数据已留档，语料够时直接可用
- **A② 训到收敛（10 epoch）是三档最好**：val **2.941** / 占比 36.3%，显存 0.95GB，总耗时 <7 分钟
  - epoch 9→10 微升（2.934→2.941），已接近收敛，再训是过拟合
  - 四档对比：A②(12M,10ep) 2.941 / A②(12M,1ep) 3.700 / A①(88M,1ep) 4.055 / A④(306M,3ep) 4.887
  - **参数越多 val 越差**，与 token/参数比完全吻合（0.154 / 0.021 / 0.006）
  - 采样对照：A② 有完整主谓宾（「他把这一句在心里写一遍。」「尔卡没有说话。」），
    A④ 全是高频字随机拼接（「父了。」「她的。」「三笔。」）
  - 仍存问题（不掩盖）：「他把…记下」重复十几次，「）（」包裹被学进去 ——
    这是该数据量下的上限，加模型没用，要么加数据要么加去重
  - 结论：主力 A②(10ep)，A① 对照，A④ 留档等语料到 30M token
- **清洗语料（ROI 第 1 步）**：`strip_wrapping_brackets()` 去掉「整行括号包裹」排版
  - 蜀山正文 100% 是 `（他说。）（他写。）` 包裹格式，占语料 70%+（120,985 行里 84,929 行含右括号）
  - 模型把排版当语言模式学进去，采样全是 `（父了。）（她的。）`
  - 只处理整行包裹，行内括号不动；严格校验拼接后长度等于原串
- **修目录匹配 bug（ROI 第 2 步）**：`"正文" in p.parts` 是精确匹配，
  点子库目录叫 `02-正文` → 215 章被整个漏掉。改子串匹配后 263 → **479 文件**、
  1.85M → **2.70M token**
- **效果：val 变差但可读性大幅提升**（验证了用户「太重视结果」的判断）
  - val 2.941 → **3.774**（变差）；3-gram 重复 0.252 → **0.157**；
    括号密度 0.084 → **0.000**；实词比例 0.291 → **0.331**
  - val 变差三因都不是缺点：语料 +46%、去掉括号捷径、唯一 token 3368→3674（ln(V) 8.12→8.21）
  - 采样出现完整动作链与人物名（魏成河/老周/于建），旧模型没有
- **新增 `tools/readability.py`**：五个指标（括号密度/3-gram 重复/平均句长/实词比例/标点完整率）
  - **采样必须多采几条合并**：同一模型两次采样括号密度能差 0.066 对 0.000
  - 自己踩的 bug：标点完整率第一版恒为 0（`re.split` 吃掉了句号）。
    恒零指标比没指标更危险
- **扩 ctx 256→512（ROI 第 3 步）**：对话密度 0.111 → **0.261**（2.4 倍），重复率 0.134 → **0.101**
  - ctx 256 只能看 190 字，一轮对话还没说完就滑出窗口；512 能看 380 字
  - 采样首次出现完整对话轮次（「人。」她开口…「二十岁。」「我不记得了。」）
  - 显存仍只有 0.98GB/8%，训练 8 分 28 秒
- **差点得出错误结论（重要教训）**：3 条采样对比时结论是「a2clean 最好、ctx512 对话 0.000」，
  10 条采样后**结论反转**（0.111 vs 0.261）
  - 单条采样起点随机，对话段稀疏，3 条没采到就误判「模型不会写对话」
  - **采样数不够的对比比不做对比更危险**：给出确定但错误的结论
  - `readability.py` 默认 count=5，模型对比用 10
- **当前最优配置**：479 文件清洗语料 + 6L/384d + **ctx 512** + 10 epoch
  = val 3.876 / 重复 0.101 / 句长 13.8 / 实词 0.321 / 对话 0.261
  - 不是最大模型（A④ 306M 更差），不是最低 val（a2 的 2.941 最高但全是格式噪音）
  - 三步合计不到 1 小时，效果比换更大模型明显

