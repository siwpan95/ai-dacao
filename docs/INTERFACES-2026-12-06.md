# 当前接口汇总

> 2026-12-06。基于 `9a85ffa`（远端 47 个新提交同步后）。
> 全部条目由代码/配置读取得出，不是凭记忆描述。

## 一、入口契约（`agent.contract.yml`）

```yaml
schema: agent-entry-contract/v1
repo: ai-dacao
role: 内容质量路由/流水线（peasy 快筛 + 规则门 + 可选 govrule 裁判）
entrypoint: python main.py status
verification: python main.py eval
controlled_by: agent
owns: 质量路由逻辑/训练与模型注册/数据台账
forbids: 会话总控/govrule DSL 解释权/外部仓库状态管理
```

**这是本仓对外最重要的一行**：别的仓调它只需要知道两个命令 ——
`python main.py status` 验活、`python main.py eval` 验证。

## 二、CLI：11 个子命令

| 子命令 | 参数 | 作用 |
|---|---|---|
| `status` | — | 资产与模型状态 |
| `check` | `--level {fast,deep,hygiene,all,world}` | 检查（五档） |
| `generate` | `-n` `--seed` | 生成文本 |
| `pipeline` | `-n` `--seed` `--resume` `--stage` | 跑流水线阶段 |
| `eval` | — | 评测（契约里的验证入口） |
| `ledger` | — | 数据台账 |
| `route` | `--text` | 质量路由：给一段文本判 good/bad |
| `audit` | `{list,accept,negative}` | 复核 select 分出的 audit 档 |
| `feedback` | `--role {good,bad}` `--limit` | 导出反馈样本 |
| `bench` | `--data` `--pretrain` | 基准测试 |
| `trace` | `--path` `--limit` `--detail` | 查看 pipeline trace |

## 三、Cordis 服务栈（`stack/`）

配置树 `stack/cordis.yml` 是**唯一清单**，实现走白名单（`impl` 是显式类路径）。
挂载方式：`python stack/main.py --demo`。

### 3.1 服务与方法（8 个服务 / 37 个公开方法）

#### `write` —— 写作资产索引

| 方法 | 返回 | 作用 |
|---|---|---|
| `summary()` | dict | 文档数 / 链接数 |
| `kb(query)` | str | 知识库问答 |
| `full_check(level="fast")` | dict | 全量检查（含 world 档） |
| `check_world()` | str | 世界观一致性 |

#### `paixu` —— 生成与评审

| 方法 | 参数 | 作用 |
|---|---|---|
| `scan()` | — | 扫描写作资产 |
| `generate(n=10, seed=1, archive=None)` | — | 生成 n 条 |
| `auto_review(archive, model, out)` | — | 自动评审落盘 |

#### `peasy` —— 质量判定（本仓最核心的对外能力）

| 方法 | 参数 | 作用 |
|---|---|---|
| `status()` | — | 后端与模型状态 |
| `gold_path()` | — | 当前金标路径 |
| `train_reviewer(human_dir, machine_file, epochs)` | — | 训练复核模型 |
| `route(text, accept, escalate)` | 见 §3.3 | **质量路由**（本仓对外主接口） |
| `review_archive(archive)` | — | 批量复核归档 |
| `select(archive, out, min_confidence)` | — | 按置信度分流 |
| `audit_list(limit)` | — | 列出待人工复核项 |
| `audit_set(item_id, decision)` | — | 记录人工裁定 |
| `add_feedback(role, limit)` | — | 追加反馈样本 |

`route()` 是给外部用的主接口：给文本 + 两个阈值，返回**四个 action 之一**。

**注意 `accept` / `escalate` 是阈值参数名，不是 action 名。** 这是本汇总第一版写错的地方。

#### `span` —— 统一坐标校验

| 方法 | 参数 | 作用 |
|---|---|---|
| `count_cards(root)` | — | 数卡片 |
| `check_file(path)` | — | 校验单文件的 span 是否可投影 |

#### `textpipe` —— L0–L5 流水线（默认可关）

| 方法 | 参数 | 作用 |
|---|---|---|
| `enabled()` | — | 是否启用 |
| `normalize(text)` | — | L0 规范化 |
| `process(text, path, line_filter)` | — | 全流程 |
| `document(text, path, line_filter)` | — | 只出 Document |
| `tokens(text)` | — | 切分 |
| `describe()` | — | 当前装配状态（自查用） |

**关键设计**：`enabled()=False` 时每个方法直接返回原值，
调用方可以无条件调用，行为与不接线完全一致。

#### `pipeline` —— 状态机

| 方法 | 参数 | 作用 |
|---|---|---|
| `run(n, seed, resume, only)` | — | 跑流水线 |
| `stage_names()` | — | 阶段名列表 |
| `stages_map()` | — | 阶段详情 |

#### `govrule` —— 规则裁判（可选）

| 方法 | 作用 |
|---|---|
| `available()` | 是否可用 |
| `status()` | 状态 |
| `run()` | 执行 |

#### `evolve` —— 演进

| 方法 | 作用 |
|---|---|
| `step()` | 走一步 |

### 3.3 `route()` 的四个 action（实测校准）

签名：`route(text, accept=None, escalate=None)`。
两个参数是**阈值**，缺省从模型 meta 读，兜底 `accept=0.75` / `escalate=0.55`。

| action | 触发条件 | 含义 |
|---|---|---|
| `reject` | 规则信号命中（见下表四条） | 直接拒，不走模型 |
| `fast_accept` | `label == "good"` 且 `confidence >= accept` | 放行 |
| `review` | 其余，且 `confidence >= escalate` | 转人工复核 |
| `escalate` | `confidence < escalate`，或后端不可用 | 升级（更谨慎） |

#### 规则信号只查四条（`peasy-ai/src/easy_ai/packs/quality/rules.py`）

| 规则 | 条件 |
|---|---|
| `too_short` | 长度 < 12 字 |
| `repeated_ngram` | 4-gram 最高频次 ÷ 长度 > 0.25 |
| `no_punctuation` | 标点占比 < 0.02 |
| `flat_sentences` | 句长方差 < 1.0 **且** 句数 ≥ 3 |

**「术语堆砌」不在这四条里。** 实测：

```
python main.py route --text "我们要赋能生态，拉齐颗粒度，形成闭环，沉淀方法论，打造抓手，打通底层逻辑。"
→ {'action': 'review', 'label': 'bad', 'confidence': 0.566}
```

判了 bad，但没有 reject —— 因为这类文本长度够、有标点、句长方差也不小，
四条规则一条都不命中，只能靠模型。<u>外部调用方如果指望 `reject` 挡术语堆砌，会落空。</u>

**挂载前提**：`import stack.services.*` 需要 Cordis 运行时，
即 `CORDIS_SRC`（默认 `G:/repos/allin/vendor/cordis/src`）存在，否则报
`ModuleNotFoundError: No module named 'cordis'`。走 `python main.py route` 不需要，
因为它不走 stack 挂载。

返回结构：`{'action': ..., 'label': ..., 'confidence': ..., 'backend': ...}`

实测（2026-12-06，默认阈值）：

```
python main.py route --text "打通底层逻辑，拉齐颗粒度，形成闭环"
→ {'action': 'review', 'label': 'bad', 'confidence': 0.873, 'backend': 'peasy'}
```

判 `bad` 且 0.873 ≥ escalate(0.55)，但 label 不是 good 所以进不了 fast_accept → `review`。合理。

### 3.2 配置树关键项（`stack/cordis.yml`）

| 配置 | 值 | 说明 |
|---|---|---|
| `peasy.transport` | `in_process` / `stdio` | 热路径用 in_process；可用 `AI_DACAO_QUALITY_TRANSPORT` 覆盖 |
| `pipeline.generate_mode` | `template` / `skeleton` | template = 职场段子域；skeleton = 按书统计骨架 |
| `pipeline.skeleton_corpus` | 书目录 | 仅 skeleton 模式必填 |
| `pipeline.annotate.enabled` | `false` | L2 标注，默认关（关着时返回 skipped、零开销） |
| `pipeline.annotate.pos` | `rule` / `hanlp` / `ltp` | 后两者需自装 |

## 四、数据契约

### 4.1 `docs/CONTRACTS-V3.md` 四份（L3 层）

| # | 契约 | 内容 |
|---|---|---|
| 1 | Document schema | 层结果挂 `doc.layers` |
| 2 | 内部标签集 | 词性/短语块标签 |
| 3 | 映射表 | 内部 ↔ 外部标签 |
| 4 | 边界回归集 | 12 条边界用例 |

### 4.2 SFT 数据契约（`paixu/textpipe/sft.py`）

```yaml
schema_version: "sft_v1"
字段: id / instruction / input / output / task_type / source / quality / provenance / length / split
验证: python tools/check_sft_contract.py --data <jsonl> --route A|B
span 回溯: python tools/check_span_roundtrip.py --data <jsonl>
```

### 4.3 质量判定契约（`peasy.quality.v1`）

由 peasy-ai 独立仓定义，本仓只消费。
`route()` 的返回结构：`{label, confidence, model_version}`。

## 五、跨仓调用关系

```
allin（治理仓）
  └─ vendor/cordis  ── 运行时（CORDIS_SRC 可覆盖）

write（JS 插件链）  ←── 子进程 npm run check
                          ↑
ai-dacao（Python 控制面）── stack/ 挂载 8 个服务
  └─ peasy-ai/src  ←─ 质量判定实现（--peasy-src 传入）
```

**边界**：write 的 JS 插件链不重写，通过子进程调用；
服务之间只通过 Cordis 容器拿依赖（`ctx.write` / `ctx.paixu`），不互相 import 实现。

## 六、本次同步新增的接口相关变化

| 变化 | 文件 | 影响 |
|---|---|---|
| 新增 `agent.contract.yml` | 根目录 | 明确入口与职责边界，禁止越界管会话总控 |
| 去硬编码路径 | `tools/*.py` 多处 | 改 `ROOT.parent` 推导 + `PEASY_SRC`，换机即用 |
| 新增 `data_manifest.py` | tools | 数据台账生成 |
| 新增 `audit_training_data.py` | tools | 训练数据审计（含 lineage 检查） |
| 新增 `build_gold_nonshared.py` | tools | 构建「非同源」金标 —— 正是交接文档里的第一优先待办 |
| 新增 `make_source_release.py` / `publish_gitee_release.py` | tools | 打包与发布 |

## 七、验证命令（可直接跑）

```bash
cd G:/repos/ai-dacao

# 入口契约要求的两条
.venv/Scripts/python.exe main.py status
.venv/Scripts/python.exe main.py eval

# 服务栈挂载
.venv/Scripts/python.exe stack/main.py --demo

# 质量路由
.venv/Scripts/python.exe main.py route --text "打通底层逻辑，拉齐颗粒度，形成闭环"
```
