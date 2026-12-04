# ai-dacao 改造计划书（v1，2026-12-04）

> **已被 `docs/CONSTRUCTION-PLAN.md` 取代（2026-12-05）**。本文保留作为依据，
> 不再逐条维护；编号、顺序、验收以施工清单为准。差异见该文 §11。

> 依据：`docs/RESEARCH-2026-12-04.md`（外部调研）+ 本仓实测现状。
> 定位：这是一份**可执行计划**，不是愿景稿。每个阶段都有验收命令与回滚方式；
> 没有验收方式的条目，一律不写进来。
> 前置判断：**不做重写**。代码量不大（`stack/` 731 行），痛点在边界与契约；
> 重写 178M 的内容库与 GUI 是负收益。

## 1. 现状事实（先对齐，不评价）

| 项 | 实测值 | 来源 |
|---|---|---|
| 编排代码 | `stack/` + `main.py` 共 731 行 | `wc -l` |
| 服务 | write / paixu / peasy / evolve / pipeline / span / govrule(+lock) | `stack/cordis.yml` |
| CLI 命令 | status / check / generate / pipeline / feedback / eval / ledger / route / bench | `main.py` |
| 内容资产 | `packages/write` 178M | `du -sh` |
| 判定器 | `easy_ai.quality`（契约 v1，进程内 facade） | `docs/PEASY_CONTRACT.md` |
| 训练集 | 601 条（300 人写 + 300 退化 + 1 反馈） | `docs/STATUS_REPORT.md` |
| 金标 | `eval/gold.jsonl` 32 条 + `tools/eval_gold.py` 门禁 | 同上 |
| 硬编码 | `stack/cordis.yml` 的 `F:/models/deepseek-r1-1.5b-tokenizer.json` | 实测 |
| 测试 | 本仓无 `tests/`；验证靠 `eval` 与 `tools/*` | `ls` |

## 2. 问题清单（每条带证据与后果）

| 编号 | 问题 | 证据 | 后果 |
|---|---|---|---|
| R1 | **数据契约缺失**：`train.jsonl` / `selected.jsonl` / `quality.jsonl` / `ledger.json` 只有约定俗成的字段 | 各文件散落，无 schema | 字段漂移只能靠运行时报错；换人接手必踩 |
| R2 | **服务职责重叠**：`pipeline` 既做编排又做门禁与训练触发 | `pipeline_service.py` 的 `stages` 列表 | 改一处影响全链；无法单独测试 stage |
| R3 | **配置烤盘符**：tokenizer 路径写死 F: | `cordis.yml`、`eval_gold.py`、`span` 配置 | 换机即挂；违反铁律 5 |
| R4 | **评测门只有绝对值，没有回归基线** | `eval_gold.py` 只比 `min_accuracy` | 劣化只要不破线就放行 |
| R5 | **判定器仍走对象注入**：`model._tokenizer = get_tokenizer(...)` | `eval_gold.py` 第 43–47 行 | 绕过 tokenizer spec；已导致过一次 ECE 抖动（见 PEASY_CONTRACT 附录） |
| R6 | **无测试层**：没有单元/契约测试 | 目录事实 | 每次改动靠人肉跑 `status`/`eval` |
| R7 | **观测不统一**：ai-dacao 有 `span` 服务，peasy 有 `telemetry`，两套 | `stack/services/span_service.py` vs `easy_ai.telemetry` | trace 拼不起来，排障靠猜 |
| R8 | **状态文件自由字典**：`state.json` 结构由代码现写现读 | `pipeline_service._save` | 无法校验、无法迁移、resume 语义脆弱 |

## 3. 目标架构

### 3.1 分层（依赖只向内）

```
app/          CLI、Cordis 装配、pipeline 编排（薄）
  ↓
ports/        端口接口（QualityPort / GeneratorPort / ContentPort / EvalPort / TracePort）
  ↓
domain/       能力实现：write（内容 SSOT）、paixu（生成/选样）、peasy 适配
  ↓
contracts/    数据与接口契约（JSON Schema + 校验器 + 迁移脚本）
  ↓
adapters/     文件系统、peasy 进程内/stdio、LLM provider、Mock
```

规则：
- `domain/` 不 import `app/`；`contracts/` 不 import 任何实现；
- 端口用 `typing.Protocol` 定义，实现放 `adapters/`；
- 所有跨边界数据**必须**过 `contracts/` 校验（进也校、出也校）。

### 3.2 端口清单（先做五个，够用就停）

| 端口 | 方法 | 进程内实现 | 桥接实现 |
|---|---|---|---|
| `QualityPort` | `classify / route / review / select / train / manifest` | `easy_ai.quality.QualityService` | `easy_ai.quality.open_client(transport="stdio")` |
| `GeneratorPort` | `generate(n, seed, out)` | `paixu` 现有实现 | 无（本地生成无远程需求） |
| `ContentPort` | `scan / check_world / full_check` | `write` 现有实现 | 无 |
| `EvalPort` | `run(dataset, baseline) / compare` | `easy_ai.evaluation.Harness` | 可选 HTTP（peasy `serve`） |
| `TracePort` | `span(name, **attrs)` | `easy_ai.telemetry.Tracer` | JSONL 文件（共享给 span 服务） |

### 3.3 传输策略（关键决策 D2）

```
热路径（逐句分类/评审）        → 进程内 facade（默认）
批量/离线（训练、评测、导出）  → 可选 stdio 桥接（同一契约）
跨机器 / 多客户端              → 暂不做（peasy serve 已具备 HTTP，但本仓不用）
```

判定标准写死，避免以后争论：
- 单条延迟 < 5 ms 且 QPS > 10 → 进程内；
- 单次批量 > 1000 条或耗时 > 30 s → 允许桥接；
- 同一进程内**不混用**两种 transport 调同一方法（避免语义分叉）。

切换只改配置：`quality.transport = "in_process" | "stdio"`，业务代码不动。

### 3.4 数据契约（本轮要补齐的六个）

| 契约 | 文件 | 必填字段 |
|---|---|---|
| `dataset.v1` | `data/train.jsonl` | `text` / `label` / `split` / `source` |
| `label.v1` | `output/labels/quality.jsonl` | `text` / `label` / `source` / `at` |
| `selected.v1` | `output/pipeline/selected.jsonl` | `text` / `peasy` / `confidence` / `role` / `p_good` |
| `report.v1` | `output/eval/*.json` | `gold` / `accuracy` / `precision_good` / `recall_good` / `ece` / `model_version` / `dataset_sha256` |
| `ledger.v1` | `data/ledger.json` | `sources[]`（`id` / `kind` / `license` / `count` / `sha256`） |
| `pipeline-state.v1` | `output/pipeline/state.json` | `run_id` / `fingerprint` / `stages`（每项 `status` / `started` / `ended` / `result`） |

实现方式：`contracts/schemas/*.json`（JSON Schema draft-07）+ `contracts/validate.py`
（50 行纯函数，不引 pydantic）。校验失败**报错并指出行号**，不静默跳过。

### 3.5 与 peasy-ai 的边界（承接 ADR-0001）

- 只 import `easy_ai.quality` / `easy_ai.evaluation` / `easy_ai.telemetry` 三个公开面；
- 不 import `easy_ai.packs.*` 内部类，不碰 `current.pkl`；
- 判定器升级只允许改 `pyproject` 的版本范围，不改业务代码（1.8 → 1.11 已实测两次）。

## 4. 关键决策（ADR 摘要）

| 编号 | 决策 | 选项与取舍 | 结论 |
|---|---|---|---|
| D1 | 不重写，走绞杀者 | 重写：风险高、收益低（内容库不参与逻辑）；绞杀：每步可回滚 | **绞杀** |
| D2 | 契约优先 + 进程内热路径 + 可选桥接 | 纯进程内：耦合；纯桥接：热路径加 IPC；契约优先：两者共存 | **契约优先**（见 3.3） |
| D3 | 数据契约用 JSON Schema，不引 pydantic | pydantic 多一个重依赖；Schema 可被非 Python 工具消费 | **JSON Schema** |
| D4 | 评测门升级为「基线 + 阈值扫描」 | 只加绝对值：挡不住劣化；加基线：需要存历史报告 | **基线 + 扫描** |
| D5 | 观测统一到 peasy telemetry | 两套 trace 拼不起来；自研 span 无 OTel 字段 | **统一** |
| D6 | 不引入 Broker / 消息队列 / 微服务 | 单机单用户，收益为零 | **不做** |

## 5. 分阶段计划

> 每个阶段独立可交付、可回滚；上一阶段验收不过，不进下一阶段。
> 工作量：S（半天内）/ M（1–2 天）/ L（3 天以上）。

### P0 · 冻结与度量（S）

**目标**：改造前先有「什么都没坏」的基准。

改动：
- 记录 `python main.py status` 与 `python main.py eval` 的当前输出到 `docs/baseline-2026-12-04.json`；
- 新增 `tools/contract_smoke.py`：对 `peasy.quality.v1` 六个方法各打一次，断言响应字段齐；
- 把 `PYTHONHASHSEED` 固定进 smoke 脚本（写死 `env`），复现确定性。

验收：
```bash
python tools/contract_smoke.py            # 退出码 0，输出六行 OK
python main.py eval                       # 与 baseline 数字一致
```
回滚：删文件即可。风险：无。

### P1 · 数据契约（M）

**目标**：让 R1/R8 消失；历史文件可迁移。

改动：
- `contracts/schemas/{dataset,label,selected,report,ledger,pipeline-state}.v1.json`；
- `contracts/validate.py`：`validate(kind, payload) -> list[str]`（纯函数）；
- `tools/migrate_data.py`：对现有 jsonl/json 做一次「补齐缺省字段 + 校验」，输出 `.bak`；
- 所有读写点接上校验（先 warn 后 fail 两档，用 `PEASY_STRICT=1` 切 fail）。

验收：
```bash
python tools/migrate_data.py --check      # 0 错误
python tools/migrate_data.py --apply      # 生成 .bak 并重写
python main.py status && python main.py eval
```
回滚：`cp *.bak` 覆盖。风险：历史文件字段不全 → 迁移脚本只补默认值，不改已有值。

### P2 · 端口化（M，依赖 P1）

**目标**：把 `pipeline` 的直接调用改成端口调用，为 transport 切换铺路。

改动：
- `ports/{quality,generator,content,eval,trace}.py`（Protocol）；
- `adapters/quality_inproc.py`（`QualityService`）与 `adapters/quality_stdio.py`（`open_client`）；
- `app/wiring.py` 按 `quality.transport` 选实现；
- `peasy_service` 改为薄壳：只持有端口，不直接 import `easy_ai.quality`。

验收：
```bash
PEASY_STRICT=1 python main.py route --text "……"      # in_process
QUALITY_TRANSPORT=stdio python main.py route --text "……"  # 同一结果
python tools/contract_smoke.py                        # 两种 transport 都跑
```
回滚：删 `ports/`/`adapters/`，恢复 `peasy_service` 旧实现（有 git 记录）。风险：stdio 子进程启动慢（首请求），用「首次调用预热」规避。

### P3 · pipeline 拆解（M，依赖 P2）

**目标**：R2 消失；stage 可单独跑、可枚举下一步。

改动：
- `app/stages/{scan,generate,check,gate,train,review,select}.py`，每个 stage 一个函数；
- stage 注册表 `STAGES = {"scan": fn, ...}`，pipeline 只按名字调度；
- `pipeline-state.v1` 记录每 stage 的 `status/result/fingerprint`；`--resume` 跳过已完成且指纹一致的 stage；
- 可选：用 peasy `orchestration` 的 `StateGraph` 承载 stage 链（若收益明显再加，首版不引）。

验收：
```bash
python main.py pipeline --stage eval-only     # 只跑 eval stage
python main.py pipeline --resume              # 已完成 stage 不重跑
python main.py pipeline -n 3                  # 全链
```
回滚：`pipeline` 保留旧 `stages` 列表，用 `PIPELINE_V2=0` 走旧路径一周。风险：stage 间共享状态 → 只通过 `state` dict 传递，禁止模块级全局。

### P4 · 评测门升级（S，依赖 P1）

**目标**：R4 消失；劣化必被挡。

改动：
- `report.v1` 落盘到 `output/eval/<date>-<model>.json`；
- `tools/eval_gold.py` 增加 `--baseline`：准确率跌幅 > 0.02 或 ECE 涨幅 > 0.05 即失败；
- 增加 `--sweep-thresholds`：在 val 上扫 0.5–0.95，输出 precision/coverage 曲线，供 `accept/escalate` 阈值选型；
- pipeline 的 `gate` stage 调它；失败则不训练、不晋升。

验收：
```bash
python main.py eval --baseline output/eval/baseline.json   # 人为劣化时退出码 1
python main.py eval --sweep-thresholds                      # 输出曲线表
```
回滚：`--baseline` 可选，不传即旧行为。风险：无。

### P5 · 观测统一（S，依赖 P2）

**目标**：R7 消失；一次 pipeline 一条 trace。

改动：
- `span` 服务改为 `easy_ai.telemetry` 的薄适配：同一 `trace_id` 贯穿 pipeline；
- stage 开始/结束打 `span`（`kind=step`），`eval` 打 `kind=retrieval`? 否——用 `step` + `eval.accuracy` 属性；
- `main.py trace` 子命令读取 `.peasy/traces.jsonl`（与 peasy P6 的 `trace doctor` 同格式）。

验收：
```bash
python main.py pipeline -n 1 && python main.py trace list   # 至少 N 个 span、0 error
```
回滚：`span` 保留旧接口。风险：trace 文件增长 → 用 peasy 的 `stream_ttl` 思路做按天切分。

### P6 · 收尾（S）

- 删掉 `packages/peasy-ai/` 的旧副本（先过冗余三查：确认 `stack/` 与 `eval/` 不再引用）；
- `docs/` 合并：`PEASY_CONTRACT.md` + 本文 + 调研报告，其余归档到 `docs/archive/`；
- 版本 1.0.0 + `CHANGELOG`（本仓首次正式版本）。

验收：`python main.py status` / `eval` / `pipeline -n 1` 全绿；`grep -r "F:/models" .` 为空。

## 6. 测试策略

| 层 | 手段 | 覆盖什么 |
|---|---|---|
| 契约 | `tools/contract_smoke.py`（两组 transport） | 六个方法字段齐、异常类型一致 |
| 数据 | `contracts/validate.py` + `--check` | 历史文件与新增写入 |
| 行为 | gold 集 + 基线对比 | 判定质量不劣化 |
| 端到端 | `main.py pipeline -n 1 --resume` | 编排、断点、幂等 |
| 确定性 | `PYTHONHASHSEED=0/1/4` 三组跑 eval | 指标不随进程变化 |

原则：**不引入 pytest 到本仓之前**，先用 `tools/*.py` + 退出码；等 P3 完成、stage 可独立调用后，再评估是否引入。

## 7. 风险与缓解

| 风险 | 影响 | 缓解 |
|---|---|---|
| 契约校验过严，历史数据全挂 | 阻塞改造 | 先 warn 一档（`PEASY_STRICT=0`），迁移后再切 fail |
| stdio 桥接首请求慢 | 交互卡顿 | 预热 + 超时 30s + 失败回退进程内（记日志） |
| stage 拆分后结果漂移 | 内容质量下降 | 每 stage 用同一 fingerprint；改前后各跑一次 `pipeline -n 3` 对比产物 sha |
| 观测统一导致旧 `span` 调用方断 | 局部报错 | `span` 保留同名方法，内部换实现 |
| 改造中途 data 行数变化 | 误判为回归 | 迁移只补字段、不改内容；用 `dataset_sha256` 对账 |

## 8. 里程碑与验收（一眼可跑）

| 里程碑 | 通过条件 |
|---|---|
| M0（P0 完成） | `contract_smoke` 0 退出；`eval` 与 baseline 一致 |
| M1（P1 完成） | `migrate_data --check` 0 错误；三个契约文件有 schema；`eval` 不变 |
| M2（P2 完成） | 两种 transport 的 `route/classify` 结果逐字段相同 |
| M3（P3 完成） | `pipeline --resume` 不重跑；`--stage` 单独可跑 |
| M4（P4 完成） | 人为劣化 eval 退出码 1；阈值曲线可输出 |
| M5（P5 完成） | 一次 pipeline 产生一条可读 trace |
| M6（P6 完成） | `F:/models` 无残留；`status`/`eval`/`pipeline` 全绿；版本 1.0.0 |

## 9. 不做清单（明确排除，避免反复讨论）

- 不做微服务拆分、不引消息队列、不引 Pact Broker；
- 不重写 `packages/write` 内容库与 `paotuan` GUI；
- 不引入 Django/FastAPI/pydantic 到本仓；
- 不在本轮做「判定器物理拆仓」（REPO_SPLIT.md 的迁移步骤保持待执行，逻辑边界先做实）；
- 不做模型层面的架构升级（Transformer/预训练）——那是另一条线，与本改造正交。

## 10. 与 peasy-ai 的协同点

| peasy 能力 | ai-dacao 用法 | 状态 |
|---|---|---|
| `quality.v1`（facade + stdio） | `QualityPort` 两种实现 | 已具备（1.11.0） |
| `evaluation`（指标/门禁/报告） | `EvalPort`，报告落 `report.v1` | 已具备，待接 |
| `telemetry`（span + jsonl + doctor） | `TracePort`，pipeline 打点 | 已具备，待接 |
| `packs`（清单/加载器） | 未来把「选样/评审」做成可注册能力 | 可选，不急 |

> 版本策略：`peasy-ai>=1.11,<2`；契约破坏性变更会升 `v2`，届时按 `docs/PEASY_CONTRACT.md` 迁移。
