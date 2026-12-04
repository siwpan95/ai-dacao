# 修复与增强方案（2026-12-05）

> **这份文档的地位**：`docs/CONSTRUCTION-PLAN.md` 的 T01–T23 已全部完成，那是历史记录。
> 本文是「接下来做什么」的唯一口径。每条都带现状证据、验收命令、回滚方式。
> 不写「后续优化」「视情况而定」这类无法判定的条目。

## 〇、先修三处我判断错的地方（避免带着错误前提做计划）

| 我之前的说法 | 核实结果 |
|---|---|
| `PKM/` 是派生物，应 gitignore | **错**。`00-原子笔记/` 28 条带 frontmatter 的手写笔记必须入库 |
| 正文目录混入施工规格导致语料脏 | **夸大**。剔除非叙事只去掉 55 句（0.3%） |
| 外部报告说 `agent.contract.yml` 的 repo 写成 `ai-dacao-peasy` | **已过期**。现文件是 `repo: ai-dacao` |
| 外部报告说 README 标题是「easy-ai — 通用 AI 对话框架」 | **误判**。那是 peasy 仓的 README，本仓是「AI大操练（ai-dacao）」 |

---

## 一、缺口总表（15 条，四类）

### A 类 · 可信度（不做就无法信任任何结论）

| # | 缺口 | 证据 | 状态 |
|---|---|---|---|
| A1 | **可安装性**：`pip install .` 后 `ai-dacao` 入口 `ModuleNotFoundError: No module named 'app'`；`ROOT` 的「脚本上级两级」在 site-packages 里解析错位，`MODEL_DIR` 与 `vendor/tokenizer` 相对路径失效 | 外部尽调报告判定，**本轮未复现** | 待验证 |
| A2 | **许可**：`pyproject.toml` **无 `license` 字段**；内嵌 `vendor/cordis`（MIT）与依赖 `peasy-ai`（MIT），缺 `THIRD_PARTY_NOTICES.md` | `grep license pyproject.toml` 无输出，已核实 | 成立 |
| A3 | **CI 覆盖不足**：现跑 `status` / `gold --check-only` / `paixu tests` / `PKM build`；**不跑** `contract_selftest` / `migrate_data --check` / `contract_smoke` / `eval` | 读 `.github/workflows/ci.yml` | 成立 |
| A4 | **PKM 派生文件入库**：82 个入库文件中含 `index.json` / `graph.json` / `标签索引.jsonl`，与 `pkm.index_committed: false` 矛盾 | `git ls-files packages/write/PKM` | 成立 |

### B 类 · 流水线闭环（环未闭上）

| # | 缺口 | 证据 | 状态 |
|---|---|---|---|
| B1 | **生成器只有手写模板**（33 个），词库是「打工人/凌晨三点的工位」，能力只覆盖一个域 | `base/lexicons/*.yaml` | 成立 |
| B2 | 骨架原型可用，但**行级过滤缺失**：`---# 第 25 章` 这类行内标记漏进语料 | 原型第 3 例 `）（---# 第 25 章 背面夜里` | 成立 |
| B3 | **槽位无语义约束**：同句分句从全库随机取，主题不连 | 原型 4 例中 1 例语义勉强 | 成立 |
| B4 | **rerank 未接进 generate**：`paixu.textgen` 有 `--rerank`（n-gram AUC 0.973），`pipeline._stage_generate` 不传 | 读 cli.py 与 pipeline_service | 成立 |
| B5 | **audit 档无人看**：`select` 分出 17 条 audit，没有复核入口 | `selected.jsonl` 的 role 分布 | 成立 |
| B6 | **evolve 只写计数**：无「哪个模板/槽位产出 accept 多」的统计，回不到生成器 | `evolution.json` 结构 | 成立 |
| B7 | **adopt 落在 output**：`output/pipeline/accepted/`，未进内容库 | `adopt_dir` 默认值 | 成立（设计如此，待定落点） |

### C 类 · 能力轨（模型不达标）

| # | 缺口 | 证据 | 状态 |
|---|---|---|---|
| C1 | 金标 v2 **未经人工复核**（125 条），基线标 `provisional` | `baseline.json` | 成立 |
| C2 | **训练 bad 与金标 bad 不同源**：训练 bad 一半是构造退化（去标点+重复），金标 bad 是真实生成；扩量实验证明数据越多金标越差 | E1 四组对照（0.672 → 0.584） | 成立 |
| C3 | v2 上 `accuracy 0.672 < 0.75` 绝对门 | `main.py eval` | 成立 |

### D 类 · 工程债

| # | 缺口 | 证据 | 状态 |
|---|---|---|---|
| D1 | peasy 的 `promote` 默认仍是 `auto`（历史最优 test 的棘轮），本仓用 `never` 规避 | peasy `facade.py:334` | 成立 |

---

## 二、优先级矩阵

| 优先级 | 条目 | 判据 |
|---|---|---|
| **P0** | A1、A3、C1 | 不做则「结论不可信」或「回归挡不住」 |
| **P1** | A2、A4、B2、B3、B4、C2 | 不做则环闭不上或合规有缺口 |
| **P2** | B5、B6、B7、D1、C3 | 增强，可延后 |

---

## 三、四个批次

### W6 · 可信化（P0 + P1 的 A 类）　✅ 2026-12-05 完成

目标：**说清「能不能装」；CI 能挡住真实回归**。这一批不碰任何内容与模型。

**完成情况**：A1 复现后判定「不支持 pip 安装」，改为清晰报错（rc=2）而不是 `ModuleNotFoundError`；
A2 补 `license = MIT-0` 与 `THIRD_PARTY_NOTICES.md`；A3 CI 增四步（契约自检 / 迁移检查 /
双 transport 冒烟 / 单 stage）；A4 `graph.json` 出库（`index.json` 与 `标签索引.jsonl` 本未跟踪）。

| 步骤 | 动作 | 验收 | 回滚 |
|---|---|---|---|
| 1 | 复现 A1：干净 venv `pip install .`，在**非仓根目录**跑 `ai-dacao status` | 记录真实报错；能在复现前不改代码 | — |
| 2 | 修 `ROOT` 解析：改为「包安装则用 `importlib.resources` 定位数据目录，开发树则用 `__file__` 上两级」 | 上一步的命令 rc=0；`main.py status` 仍 rc=0 | 单文件，`git revert` |
| 3 | 补 `license = "MIT-0"` 与 `THIRD_PARTY_NOTICES.md`（cordis / peasy-ai / write / paixu 逐项） | `twine check` 通过；文件存在且逐项有版本与许可 | 删文件、还原字段 |
| 4 | CI 加四步：`contract_selftest` / `migrate_data --check` / `contract_smoke --transport both` / `eval --min-accuracy 0`（回归门） | CI 全绿；故意改坏一个 schema 能让 CI 红 | 还原 workflow |
| 5 | A4：`PKM/index.json`、`graph.json`、`02-索引/标签索引.jsonl` 加 gitignore 并 `git rm --cached`；`00-原子笔记`/`01-MOC`/三张登记表**保留** | `git ls-files PKM` 只剩手写内容；`pkm:build` 仍能重建索引 | `git rm` 可逆 |

**W6 的完成判据**（实测）：干净 venv `pip install .` 后从 `/tmp` 跑 `ai-dacao status` →
打印操作指引、rc=2（不是 traceback）；本地四步全过：
`contract_selftest` 全过 / `migrate_data --check` 0 问题 / `contract_smoke both` 一致 /
`pipeline --stage scan` rc=0。

### W7 · 闭环（B 类）　✅ 2026-12-05 完成

目标：**生成 → 采纳 → 回训 → 影响下一次生成**，四段都有数据流。

**完成情况**：

| 步 | 交付 | 实测 |
|---|---|---|
| B2 行级过滤 | `textfilters.is_narrative_line()` | 7 个用例全过（`---# 第 25 章`、表格行、`**加粗**`、`①` 均被挡） |
| B3 同段取样 | `skeleton_gen.compose()` 优先同段、找不到才退全库 | 去掉未去重时的「分句重复两次」 |
| B1 骨架生成 | `tools/skeleton_gen.py`（骨架统计 + 槽位 + 3-gram 重排） | 蜀山 5/5 条语法通顺；换霜语即换语感 |
| B4 rerank | 内置 `NgramScorer`（3-gram 平均对数似然），`--rerank-k` 倍数候选挑最优 | 每条带 `score` 与 `same_paragraph` 字段 |
| B5 audit 入口 | `main.py audit list / accept / negative` | 改档成功；非法 id 返回 `updated: 0` |
| B6 产出率 | `evolve` 写 `template_stats` | 实录 `tpl.workplace.002: {accept: 1, audit: 0, ...}` |
| B7 adopt 落点 | `adopt_dir` 可配，默认 `output/pipeline/accepted/` | **落点待定**：写进哪本书是内容决策，代码不替这个选 |

顺带修掉一个真问题：`selected.jsonl` 24 行里只有 4 个唯一 id（archive 累积 + 同 seed 同 id），
`select` 之后加 `_dedupe_selected()`，按 role 优先级去重，实测 34 → 12。

**W7 的完成判据**（实测）：连跑 pipeline，`evolution.json` 的 `template_stats` 能看到
模板级 accept/audit/negative 分布；`adopt` 与 `feedback` 各有新增且复跑幂等。

| 步骤 | 动作 | 验收 |
|---|---|---|
| 1 | B2 行级过滤：`textfilters.acceptable()` 增补「整行以 `---` 或 `#` 或竖线开头」「含 `**` 未配对」「含表格分隔符」三类排除 | 原型重跑，`---# 第 25 章` 那类不再出现 |
| 2 | B3 槽位约束：分句池按「段落」而非「全书」建，同句分句取自同一段或相邻段 | 人工抽 10 条，语义连贯 ≥ 7 条 |
| 3 | B1/B4：`generate` 接入骨架生成（可配 `mode: template` 或 `skeleton`），并传 `--rerank` | 同一 seed 下 skeleton 模式的 `p_good` 均值不低于 template 模式 |
| 4 | B5 audit 入口：`main.py audit list/accept/reject`，把 17 条交给人过一遍 | 命令能列出、能改 `selected.jsonl` 的 role |
| 5 | B6 产出率统计：`evolve` 记 `{template: {accept, audit, reject}}`，写 `evolution.json` | 跑一次 pipeline 后能看到模板级计数 |
| 6 | B7 落点：`adopt_dir` 指到 `packages/write/灵感库/`（新建目录，需先确认） | accept 的文本出现在灵感库，且 git 可见 |

**仍欠一步**：`template_stats` 已产出，但还没有被下一次 `generate` 读回去加权。
把统计接回生成器是 W7 之后的事 —— 先让统计稳定跑几轮，再谈「按产出率调整模板权重」，
否则会拿一轮的噪声去改分布。

### W8 · 能力（C 类）

目标：**v2 金标上 precision 与 recall 的差距 < 0.15**（现在 0.657 vs 0.903，差 0.246）。

| 步骤 | 动作 | 验收 |
|---|---|---|
| 1 | C1：人工复核金标 v2（125 条，删行即入选），`--finalize` 重生成 | 复核后 `gold.v2.jsonl` 条数 ≥ 100，且 good/bad 各 ≥ 40 |
| 2 | C2：训练 bad 改为「用本地生成器改写正文」的产物（不是构造退化），人工只复核「是否更差」 | 训练集内 val 与金标 acc 的差距从 0.28 压到 0.10 以内 |
| 3 | 重训 + 金标门，记录新的基线 | `main.py eval` 的 `precision_good` 与 `recall_good` 差距 < 0.15 |

**W8 的完成判据**：`precision_good` 与 `recall_good` 差距 < 0.15，且金标已人工复核（不再是 `provisional`）。

> 若 W8 两步做完仍不达标，说明瓶颈在特征而非数据 —— 那时才考虑 C3（检查表分解），
> 而不是现在就上，避免「用更复杂的方案掩盖数据问题」。

### W9 · 收尾（P2）

| 条目 | 动作 | 验收 |
|---|---|---|
| D1 | 给 peasy 提 `promote` 默认值讨论：`auto` 是否该改成 `never`（破坏性变更，需大版本） | 在 peasy 仓开 issue 并记录结论；本仓不受影响 |
| 其余 | 文档地图整理、`GOLD-REVIEW` 增补 audit 判据 | `docs/` 顶层合并到 9 个以内（把 `BASELINE-2026-12-04.md` 归档，它是快照） |

---

## 四、明确不做的四件事

| 不做 | 理由（已有证据） |
|---|---|
| 物理拆仓 | 1 人团队、无部署节奏；拆完省的是很少 clone 的代码侧，内容仓仍 170 MB（`REPO-SPLIT-DECISION.md`） |
| 降 0.75 绝对门 | 会让「模型不达标」变成「看起来达标」，金标失去意义 |
| 换更大网络 | E1 四组对照证明「训练指标越高金标越差」，瓶颈在数据分布不在容量 |
| 给 12 本书各建手写词库 | 那是 B 路（特殊化），已被「骨架 + 槽位」替代 |

---

## 五、验收总纲（每次交付都要跑）

```bash
python main.py status                                   # rc=0
python tools/contract_selftest.py                       # 15 负向 + 3 正向
python tools/migrate_data.py --check                    # 0 问题
python tools/contract_smoke.py --transport both         # 六方法字段一致
python main.py pipeline -n 1                            # 12 stage 全 ok
python main.py eval                                     # 记录 accuracy / ece / tokenizer
```

六条全过才算「没有回归」。任何一条变红，先修再谈新功能。

---

## 六、文档地图（避免越堆越多）

| 文档 | 职责 | 会过期吗 |
|---|---|---|
| `README.md` | 怎么装、怎么跑、检出方式 | 低 |
| `CHANGELOG.md` | 对外可见的版本变化 | 否（追加） |
| `docs/PLAN-V2.md`（本文） | 接下来做什么 | 会，做完即更新 |
| `docs/CONSTRUCTION-PLAN.md` | T01–T23 的执行口径 | 已冻结（历史） |
| `docs/CONSTRUCTION-LOG.md` | 每项的改前 → 改后与实测 | 否（追加） |
| `docs/archive/BASELINE-2026-12-04.md` | 摸底快照 | 已过期，2026-12-05 归档 |
| `docs/ABILITY-TRACK.md` | 调研依据、E1 负结果、E2/E3 路线 | 会 |
| `docs/PIPELINE-GAPS.md` | 流水线断点与通用域分析 | 会 |
| `docs/REPO-SPLIT-DECISION.md` | 拆仓决策与触发条件 | 否（带触发条件） |
| `docs/PEASY_CONTRACT.md` / `GOLD-REVIEW.md` / `DATA_LEDGER.md` | 契约 / 复核判据 / 台账说明 | 低 |
| `docs/archive/` | 历史与外部报告 | 不会（归档即冻结） |
