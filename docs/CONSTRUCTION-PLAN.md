# ai-dacao 施工清单（v1.1，2026-12-05）

> 整合三份来源：`docs/archive/RESEARCH-2026-12-04.md`（外部依据）、`docs/archive/REFACTOR-PLAN.md`（v1 分阶段）、
> `docs/archive/BASELINE-2026-12-04.md`（实测摸底；2026-12-05 归档，活数据在 `output/eval/baseline.json`）。
> 本清单是**唯一执行口径**：编号、顺序、验收命令都在这里；与旧文档冲突时以本文为准。
> 旧文档保留作为依据，不再逐条维护。

## 0. 一页总览

| 波次 | 主题 | 项数 | 体量 | 关键判据（做完能测出什么） |
|---|---|---|---|---|
| W0 | 止血 | 4 | S | pipeline 25.4 s → < 10 s；`grep -r "F:/models"` 为空 |
| W1 | 立契约 | 4 | M | 六类数据文件 100% 过 schema；字段漂移变成启动期报错 |
| W2 | 端口化 | 4 | M | 两种 transport 的 `route` 结果逐字段相同 |
| W3 | 拆 stage | 4 | M | `--stage eval` 单跑；数据变了 `--resume` 会重训 |
| W4 | 评测门 | 4 | M | 人为劣化退出码 1；阈值曲线可输出 |
| W5 | 收尾 | 3 | S | `status`/`eval`/`pipeline` 全绿，版本 1.0.0 |
| E | 能力轨（并行） | 3 | L | 金标上 `precision_good` 从 0.696 提到 ≥ 0.85 |

关键路径：**T02 → T04 → T05 → T06 → T09 → T10 → T13 → T15 → T18 → T21 → T23**。
其余项可并行，但 T17 必须在 T18 之前（否则基线锁的是错的指标）。

编号映射：

| 本清单 | 旧编号 | 说明 |
|---|---|---|
| T01 | — | 摸底 S1，本轮已修 |
| T02 | 新增 | 摸底 S2，从 P3 提到 W0 |
| T03–T04 | P6 部分 / R3 | 去盘符提前，残留清理延后 |
| T05–T08 | P1 / R1、R8 | 契约，不变 |
| T09–T12 | P2 / D2 | 端口化，范围缩小（见 §7） |
| T13–T16 | P3 / R2 | 拆 stage，新增 T15 |
| T17 | 新增 | 摸底能力层，原计划漏项 |
| T18–T19 | P4 / R4 | 评测门 |
| T20 | 新增 | 摸底 S4，训练空转 |
| T21–T23 | P5、P6 | 观测统一与收尾 |

## 1. 施工原则（五条，每条可判定）

| 编号 | 原则 | 来源 | 判定方式 |
|---|---|---|---|
| G1 | 先有接缝，再搬逻辑。每步都可回滚，不做大爆炸 | 绞杀者四阶段 | 任一项失败，`git revert` 单个 commit 可恢复 |
| G2 | 契约版本独立于包版本；破坏性变更升 v2 | Pact 三件套 | `schema/` 目录里版本号与 `pyproject` 版本号无关联 |
| G3 | 单条 < 5 ms 且 QPS > 10 走进程内；批量 > 1000 条或 > 30 s 才允许桥接 | D2 判定标准 | 同一进程不混用两种 transport 调同一方法 |
| G4 | 标注是瓶颈，不是模型容量 | FineWeb-Edu | 扩标注的优先级高于换网络结构 |
| G5 | 一次只动一段，动之前先跑基线 | 本仓实测 | 每项都带「改前数字 / 改后数字」 |

## 2. W0 · 止血（S，半天内）

### T01　修 CI 的契约窗口　`已完成`

- 动作：`peasy-ai==1.1.0` → `>=1.8,<2`；去掉重复 `setup-python`
- 证据：干净 venv（1.12.0 + pypinyin/PyYAML/numpy）`status` rc=0，`eval` 数字不变
- 验收：CI `smoke` job 绿
- 回滚：改回一行

### T02　gate 拆成「内容门」与「卫生门」

现状：`write.full_check()` 走 `npm run check`，21.2 s。拆开单跑 9 个检查器，耗时差两个数量级：

| 档 | 检查器 | 耗时 | 进 pipeline 的 gate |
|---|---|---|---|
| fast | world_bible / consistency / package / pkm / rules / prose_style | 4,437 ms | 是（默认） |
| deep | dse_check（叙事包三道门，子进程调 dse CLI） | 8,325 ms | 否，`--deep` 时跑 |
| hygiene | sync_check（双端 git 同步） | 5,799 ms | 否，`check --hygiene` 或 CI |

- 动作：
  1. `packages/write/tools/cordis.yml` 按三档分组，`package.json` 加 `check:fast` / `check:deep` / `check:hygiene`；
  2. `write_service.full_check()` 走 fast 档；新增 `full_check(level="deep"|"hygiene")`；
  3. `main.py check` 默认 fast，加 `--deep` / `--hygiene` / `--all`；
  4. pipeline `gate` stage 只等 fast 档；CI 的 `write-gate` job 跑 `--all` 保底。
- 动哪些文件：`packages/write/tools/cordis.yml`、`packages/write/package.json`、`stack/services/write_service.py`、`main.py`
- 验收：`time python main.py pipeline -n 2` → gate < 6 s，全链 < 10 s；`check --deep` 仍跑得出 dse 三道门；`check --all` 总耗时与现在 21 s 相当
- 回滚：`package.json` 的 `check` 脚本改回单条
- 风险：dse 与 sync 不进流水线 gate 后，二者退化只在 CI 与手动检查时暴露——CI `write-gate` job 必须保持绿，这一条写进 CI 注释

### T03　清残留（1.8 MB + 2 MB）

- 动作：删 `packages/peasy-ai/`（build/lib 里是 1.1.0 源码，会误导 grep 与 IDE）、`output/peasy-test/`
- 前置：过冗余三查——确认 `stack/`、`tools/`、`eval/` 无引用；`bundles/peasy-ai.bundle` 保留完整历史
- 验收：`grep -rn "peasy-test\|packages/peasy-ai" --include=*.py .` 为空
- 回滚：从 `bundles/peasy-ai.bundle` 取回

### T04　去符盘（铁律 5）

| 位置 | 现值 | 改法 |
|---|---|---|
| `stack/cordis.yml` | `tokens: F:/models/deepseek-r1-1.5b-tokenizer.json` | 删掉该行，改空；靠 `AI_DACAO_TOKENIZER` 注入 |
| `paixu/textgen/span.py:127` | `--tokens` 默认硬编码 | 默认改 `None` |
| `paixu/textgen/tokenizer.py:8` | 文档注释里的路径 | 改成「由环境变量指定」 |

- 行为变化：未配置 tokenizer 时 `span` 只验 AST（当前无该文件时本来也是这个行为，实测 145 ms）
- 验收：`grep -rn "F:/models" --include=*.py --include=*.yml .` 为空；`status` 仍 rc=0
- 回滚：无风险

## 3. W1 · 立契约（M，1–2 天）

### T05　六个 schema

`contracts/schemas/` 下新增，均 draft-07：

| 契约 | 落盘位置 | 必填字段 |
|---|---|---|
| `dataset.v1` | `data/train.jsonl` | `text` / `label` / `source`（`split` 可选） |
| `label.v1` | `output/labels/quality.jsonl` | `text` / `label` / `source` / `at` |
| `selected.v1` | `output/pipeline/selected.jsonl` | `text` / `peasy` / `confidence` / `role` / `p_good` |
| `report.v1` | `output/eval/*.json` | `gold` / `accuracy` / `precision_good` / `recall_good` / `ece` / `model_version` / `dataset_sha256` |
| `ledger.v1` | `data/ledger.json` | `sources[]`（`id` / `kind` / `license` / `count` / `sha256`） |
| `pipeline-state.v1` | `output/pipeline/state.json` | `run_id` / `fingerprint` / `stages`（每项 `status` / `started` / `ended` / `result`） |

- 验收：每个 schema 能被 `jsonschema` 之外的纯 Python 校验器消费（见 T06）
- 注意：`split` 是**可选**字段，不是必填。实测 `peasy` 的 `train()` 内部按 7:1.5:1.5 自动划分
  （698 条 → train 506 / val 103 / test 89），数据文件里不需要预先切分；
  保留 `split` 只为将来「预划分固定测试集」用，迁移脚本不补该字段

### T06　`contracts/validate.py`

- 接口：`validate(kind: str, payload: dict) -> list[str]`，纯函数，50 行以内，不引 pydantic
- 错误信息带**行号与字段路径**，不静默跳过
- 两档：`PEASY_STRICT=0` 只打印 warn，`=1` 抛 `ContractError`
- 验收：喂一条缺字段的 `{"text": "x"}` → 返回 `["行 1: 缺少 label"]`

### T07　`tools/migrate_data.py`

- `--check`：只报错，不改
- `--apply`：生成 `.bak` → 补齐缺省字段 → 重写 → 再校验
- 铁律：**只补字段，不改已有值**；行序不变
- 验收：`--check` 0 错误；行数前后一致；`sha256` 只变一次（首次迁移后应稳定）

### T08　读写点接入

- 写入点：`peasy_service.train_reviewer`（dataset）、`add_feedback`（label）、`select`（selected）、`eval_gold`（report）、`pipeline_service._save`（state）
- 读取点：`pipeline._run` 读 state、`evolve.step` 读 selected
- 顺序：先 warn（一周），再 `PEASY_STRICT=1`
- 验收：`PEASY_STRICT=1 python main.py pipeline -n 2` 全绿；故意删一个字段 → 报错指出行号

## 4. W2 · 端口化（M，1–2 天）

### T09　五个 Protocol

`ports/{quality,generator,content,eval,trace}.py`，用 `typing.Protocol`，不引依赖：

| 端口 | 方法 |
|---|---|
| `QualityPort` | `classify / route / review / select / train / manifest` |
| `GeneratorPort` | `generate(n, seed, out)` |
| `ContentPort` | `scan / check_world / full_check` |
| `EvalPort` | `run(dataset, baseline) / compare` |
| `TracePort` | `span(name, **attrs)` |

- 验收：`Protocol` 可被 `isinstance` 之外的静态检查识别（mypy 不强制，先靠实现类自带签名）

### T10　quality 的双 adapter

- `adapters/quality_inproc.py`：包 `QualityService`
- `adapters/quality_stdio.py`：包 `easy_ai.quality.open_client(transport="stdio")`
- 两者必须抛**同一异常类型**（`error.data.code` 已在 1.8.0 还原）
- 验收：见 T12

### T11　wiring 与配置切换

- `app/wiring.py` 按 `quality.transport`（`in_process` 默认 / `stdio`）选实现
- `peasy_service` 改为薄壳：只持有 `QualityPort`，不再直接 `from easy_ai.quality import QualityService`
- 配置：`quality.transport`、`quality.bridge.timeout_s`
- 注意：**基线版本是 1.12.0**，`>=1.8,<2` 范围内行为一致，已在 ai-dacao 实测 1.8 → 1.11 → 1.12 三次

### T12　`tools/contract_smoke.py`

- 六个方法各打一次，断言响应字段齐、异常 code 一致
- 强制 `PYTHONHASHSEED=0`（写进子进程 env）
- 两种 transport 都跑：`--transport in_process|stdio|both`
- 验收：两种 transport 输出逐行相同（除 `backend` 字段）

## 5. W3 · 拆 stage（M，1–2 天）

### T13　stage 函数表

- `app/stages/{scan,generate,check,gate,train,review,select,evolve,span}.py`，每个导出一个函数
- `STAGES = {"scan": fn, ...}`，pipeline 只按名字调度
- 禁止模块级全局；stage 间只通过 `state` dict 传递
- 验收：`python -c "from app.stages import STAGES; print(sorted(STAGES))"` 输出 9 项

### T14　`pipeline-state.v1` 落盘

- 每 stage 记 `status`（`pending/running/ok/failed/skipped`）/ `started` / `ended` / `result` / `ms`
- 原子写（已有 `.tmp` + `os.replace`）
- 验收：`state.json` 过 `pipeline-state.v1` 校验

### T15　修 fingerprint（**真缺陷**）

现状：

```python
digest = hashlib.sha1(f"{n}:{seed}".encode())
digest.update(gold.read_bytes())
digest.update(git rev-parse HEAD)
```

**不含 `data/train.jsonl`**。后果：改了训练集 → fingerprint 不变 → `--resume` 跳过 train → 继续用旧模型，且没有任何提示。

- 改法：fingerprint 覆盖「每个 stage 的输入哈希」——`dataset_sha256` + `gold_sha256` + 代码版本 + `n` / `seed`
- 分 stage 存 `input_hash`，resume 时逐 stage 比对，而不是全局一个
- 验收：改一行 `data/train.jsonl` → `--resume` 时 train 重跑、scan 跳过；再跑一次全部 skipped
- 回滚：保留旧全量 fingerprint 作为 `legacy_fingerprint` 字段，读旧 state 时降级为「全部重跑」

### T16　单 stage 命令

- `main.py pipeline --stage eval`（可逗号分隔 `--stage eval,train`）
- `--list-stages` 打印依赖与输入
- 验收：`--stage eval` 在 1 s 内完成，且不改动其他 stage 的 `state`

## 6. W4 · 评测门（M）

### T17　重建金标（**新增项，必须先做**）

现状问题：32 条金标里 16 条 bad **全是构造退化**（模板腔 / 重复 / 术语堆砌 / 平句 / 枚举 / 无标点 / 连接词 / 填充），
模型学到的是「认退化指纹」。实测 `precision_good = 0.696`、`recall_good = 1.0`：
**没有一条人写被漏掉，但 30% 的人写被判成 bad**。

- 动作：
  1. good 从 16 扩到 60：从 `packages/write` 的 491 篇正文里按作者/体裁分层抽样，人工过一遍（每条 < 30 秒）
  2. bad 从 16 扩到 60：**至少 50% 来自 `paixu` 生成器的真实输出**（不是人工构造），剩下保留构造类型作为对照组
  3. 每条标 `source`（`handwritten` / `generated` / `constructed`）与 `difficulty`（`easy` / `hard`）
- 判定标准：新金标上 `precision_good` 与 `recall_good` 的差距 < 0.15，且 `constructed` 子集的准确率不高于 `generated` 子集 10 个点以上（否则说明模型只会认指纹）
- 验收：`python tools/eval_gold.py --report-by-source` 输出分组指标
- 回滚：旧 `gold.jsonl` 保留为 `gold.v1.jsonl`

> 为什么必须在 T18 之前：先用基线锁住一个测错目标的指标，等于把错误固化成回归门。

### T18　基线对比

- `tools/eval_gold.py --baseline <path>`：准确率跌 > 0.02 或 ECE 涨 > 0.05 即退出码 1
- 报告落 `output/eval/<date>-<model_version>.json`，符合 `report.v1`
- 首次基线：T17 完成后的第一份报告
- 验收：手动把某条 good 改判 → 退出码 1

### T19　阈值扫描

- `--sweep-thresholds`：val 上扫 0.5–0.95，输出 precision / coverage 曲线
- 配置里 `accept` / `escalate` 的默认值改为「从曲线取」而非拍脑袋
- 验收：输出一张表（阈值 / precision / coverage / 命中数），`accept=0.75` 有对应行

### T20　训练按需化（**新增项**）

现状：`train` 每次都跑 1.4 s，返回 `promoted: false`，模型版本不变——**只产指标不产模型**。

- 动作：
  1. `train` stage 加前置：`dataset_sha256` 与上次相同且模型存在 → `skipped: "unseen_data_unchanged"`
  2. 训练结果若 `promoted: false` 但 `val_accuracy` 高于现役 → 记 `shadow` 候选，不晋级；连续 3 次优于现役才晋级（避免单次抖动）
  3. `state.json` 记 `candidates` 与 `promoted_reason`
- 验收：连续两次 `pipeline`，第二次 train 显示 skipped；改训练集后重跑会训练；`promoted_reason` 非空
- 风险：阈值改成「连续 3 次」后，短期不会晋级 → 属于预期行为，写进文档

## 7. W5 · 收尾（S）

### T21　观测统一

- `span` 服务改为 `easy_ai.telemetry` 薄适配，`TracePort` 唯一出口
- pipeline 一次运行一个 `trace_id`，每 stage 一个 span（`kind=step`），属性带 `stage` / `ms` / `ok`
- `main.py trace list|show` 读 `.peasy/traces.jsonl`（与 peasy `trace doctor` 同格式）
- 验收：`python main.py pipeline -n 1 && python main.py trace list` → span 数 = stage 数，0 error

### T22　文档合并

- 保留：`README.md`、`CONSTRUCTION-PLAN.md`（本文）、`PEASY_CONTRACT.md`（`BASELINE` 已于 2026-12-05 归档）
- 归档到 `docs/archive/`：`RETROSPECTIVE.md`、`SELF_EVOLUTION.md`、`EVOLUTION_ROADMAP.md`、`REPO_SPLIT.md`、`RESEARCH-2026-12-04.md`、`REFACTOR-PLAN.md`、`STATUS_REPORT.md`、`PEASY_RELEASE.md`、`PEASY_REVIEW.md`、`GOVRULE_ADAPTER.md`
- 验收：`docs/` 顶层 ≤ 8 个 md

### T23　版本 1.0.0

- `pyproject.toml` `0.1.0` → `1.0.0`；新增 `CHANGELOG.md`
- 验收：`main.py status` / `eval` / `pipeline -n 1` 全绿；`grep -r "F:/models"` 为空

## 8. 能力轨（E，与结构改造并行，不阻塞）

这一轨**不改代码结构**，只改数据与判定路线。触发条件是 T17 完成。

| 编号 | 动作 | 验收 | 依赖 |
|---|---|---|---|
| E1 | 标注扩量：good 300 条（分层抽样 + 人工筛）、bad 300 条（生成器产出为主） | 训练集 698 → 1200 条；`source` 分布合理 | T17 |
| E2 | LLM 弱标注：用本地/远程模型给候选打分，人工只复核分歧样本 | 人工复核量 < 30%；与人工标注一致率 > 0.7 | E1 |
| E3 | 判定路线选择：小模型做快筛 + LLM 做终判，或小模型蒸馏 LLM | 在 60 条 hard 子集上 `precision_good ≥ 0.85` | E2 |

E3 的判断口径（避免自欺）：

| 指标 | 现役（698 条 / 19k 参数） | 目标 |
|---|---|---|
| precision_good | 0.696 | ≥ 0.85 |
| recall_good | 1.0 | ≥ 0.90 |
| 单条延迟 | 0.1 ms | 快筛 ≤ 5 ms，终判不限 |
| 人工复核占比 | 未统计 | < 20% |

达不到就不要宣称「自研 AI 提升了」——只是把规则门换了个说法。

## 9. 验收总表

| 里程碑 | 通过条件 | 对应项 |
|---|---|---|
| M0 | `pipeline -n 2` < 10 s；`grep F:/models` 为空 | T02–T04 |
| M1 | `migrate_data --check` 0 错误；`PEASY_STRICT=1` 全链绿 | T05–T08 |
| M2 | 两种 transport 的 `route` 逐字段相同 | T09–T12 |
| M3 | `--stage eval` 可单跑；数据变更后 `--resume` 重训 | T13–T16 |
| M4 | 新金标 120 条；人为劣化退出码 1；阈值曲线可输出；二次 pipeline train skipped | T17–T20 |
| M5 | 一次 pipeline 一条 trace，span 数 = stage 数 | T21 |
| M6 | `docs/` 顶层 ≤ 8；版本 1.0.0；三命令全绿 | T22–T23 |
| M7（能力轨） | hard 子集 `precision_good ≥ 0.85` | E1–E3 |

## 10. 不做清单

- 不做微服务拆分、不引消息队列、不引 Pact Broker；
- 不重写 `packages/write` 内容库（449 万字）与 `paotuan` GUI；
- 不引 Django / FastAPI / pydantic 到本仓；
- 本轮不做判定器物理拆仓（`REPO_SPLIT.md` 保持待执行，逻辑边界先做实）；
- 不做模型架构升级（Transformer / 预训练）——那是 E3 之后的事，与结构改造正交；
- **不做「为了统一而统一」**：paixu 自带的 `textgen/eval.py` 是「回归要能随手跑」的有意重复，
  在 E1 完成、peasy 评测层被验证可用之前，不强行合并两套训练栈（见 §11 第 4 条）。

## 11. 本次整合对旧文档的四处修订

| # | 修订 | 理由 |
|---|---|---|
| 1 | 新增 T17「重建金标」，并置于 T18 之前 | 旧计划 P4 直接加基线对比；摸底证明金标 bad 全是构造退化，先加基线会把「测错的目标」固化成回归门 |
| 2 | 新增 T20「训练按需化」，并修 fingerprint | 旧计划未提 S4；实测每次 `promoted: false`，且 fingerprint 不含训练集 → 改数据后 `--resume` 会用旧模型，属真缺陷 |
| 3 | T02「gate 拆分」从 P3 之后提到 W0 | 成本约 1 小时，收益 17 s/次（pipeline 25.4 s → < 10 s），是全部条目里收益成本比最高的一项 |
| 4 | P2「端口化」范围缩小，且不合并两套训练栈 | `peasy_service` 已在 `1d11c0a` 全走契约，端口化只剩「加 Protocol + 择实现」；paixu 的评估器是有意重复，合并收益为负（除决条件见不做清单最后一条） |

## 12. 执行入口

```bash
cd G:/repos/ai-dacao
.venv/Scripts/python.exe main.py status          # 施工前后各跑一次，数字对比
.venv/Scripts/python.exe main.py eval
time .venv/Scripts/python.exe main.py pipeline -n 2 --seed 7

# 单阶段（T16 完成后）
.venv/Scripts/python.exe main.py pipeline --stage eval

# 契约（T12 完成后）
.venv/Scripts/python.exe tools/contract_smoke.py --transport both
```

每完成一项，在 `docs/CONSTRUCTION-LOG.md` 追加一行：`T编号 | 日期 | 改前 → 改后 | commit`。
没有日志的项不算完成。
