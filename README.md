# AI大操练（ai-dacao）

三合一整合工程：**唯一入口**，`write` / `paixu` / `peasy-ai` 作为子包，由 Cordis 配置树挂载。
三个旧仓的远端已删除，历史以 bundle 形式留在本仓。

## 快速开始

### 先决定要哪一种检出

仓里 35% 是内容（170 MB 正文与设定），代码只有几 MB。**只改代码时不要完整 clone**：

```bash
# 代码侧工作（8 MB，实测）：改 stack / contracts / ports，跑契约与冒烟
git clone --filter=blob:none --sparse --depth=1 https://gitee.com/siwpan98/ai-dacao
cd ai-dacao
git sparse-checkout set --skip-checks \
  stack tools contracts ports adapters app main.py pyproject.toml README.md CHANGELOG.md \
  vendor eval data packages/paixu packages/write/tools packages/write/package.json
```

这条路径能跑 `tools/contract_selftest.py`、`contract_smoke.py`、`migrate_data --check`；
**跑不了** `status` / `pipeline` / 内容 gate —— 它们要读正文与 `PKM/index.json`。
完整 clone（238 MB）才是全量工作用的。决策依据见 `docs/REPO-SPLIT-DECISION.md`。

### 完整检出

**不要 `pip install` 本仓。** 它依赖仓根下的 `vendor/`、`eval/`、`data/`、`packages/`，
这些不随 wheel 分发，装完从任意目录调用只会得到「找不到仓根」并退出 2。
`pip install -e .` 可以用（editable 指向开发树），但更直接的是 `python main.py`。

```bash
# 依赖：Python 3.11+；Cordis 运行时默认取仓内 vendor/cordis/src（CORDIS_SRC 可覆盖）
python -m pip install -e ".[textgen,ml,cst,gguf]"

# PKM 索引是派生物，不入库；第一次 status 之前必须先建，否则报
# FileNotFoundError: packages/write/PKM/index.json
cd packages/write && npm ci --no-audit --no-fund && npm run pkm:build && cd ../..

python main.py status          # 挂载服务并打印健康（退出码 0/1/2）
python main.py check           # 《格物录》世界观 SSOT 校验
python main.py generate -n 10
python main.py pipeline -n 5   # scan → generate → check → span
python main.py pipeline --resume
python main.py feedback --role good --limit 5  # 把 selected 的 top 标为质量正样本
python main.py route --text "待判定文本"
python main.py eval            # 金标回归（质量门）
python main.py ledger          # 数据台账
python main.py bench --data <dataset.jsonl> --pretrain <dir>
```

`status` 验收快照（2026-12-04）：

```
write: {'docs': 1813, 'links': 2851}
paixu: write 资产: ...\packages\write（来源 索引，41.7 ms）
peasy: {'available': True, 'contract': 'peasy.quality.manifest/v1', 'model_ready': True, ...}
span: {'ok': True, 'problems': [], 'cards': 5}
```

## 结构

```
main.py                 # 唯一 CLI
stack/
  cordis.yml            # 配置树：只写服务 id
  registry.py           # 服务白名单：id → 实现类
  services/             # write / paixu / peasy / span / pipeline
packages/
  write/                # 事实源：正文/设定/模板/零件/PKM
  paixu/                # 生成/选样/训练/闭环
  peasy-ai/             # 自研 AI 核心（easy_ai）
                        # 运行时只依赖 easy_ai.quality 契约 peasy.quality.v1
                        # 见 docs/PEASY_CONTRACT.md
bundles/                # 旧三仓完整历史（write/paixu/peasy-ai）
eval/gold.jsonl         # 固定金标集（v1 32 条；v2 125 条见 eval/gold.v2.jsonl）
data/ledger.json        # 数据来源台账
contracts/              # 七个数据契约 + 校验器（draft-07 子集，零三方依赖）
ports/ adapters/ app/   # 端口 / 适配器 / 装配（quality 支持进程内与 stdio 两种 transport）
vendor/tokenizer/       # 评测用词表（2 MB，含来源与许可记账）
docs/CONSTRUCTION-PLAN.md    # 施工清单：唯一执行口径，T01–T23 + 能力轨 E1–E3
docs/CONSTRUCTION-LOG.md     # 施工流水：每项的改前 → 改后与实测
docs/archive/BASELINE-2026-12-04.md  # 摸底基线（已归档；活数据在 output/eval/baseline.json）
docs/ABILITY-TRACK.md        # 能力轨：调研依据、E1 负结果、E2/E3 路线
docs/PEASY_CONTRACT.md       # 与 peasy-ai 的契约边界（peasy.quality.v1）
docs/GOLD-REVIEW.md          # 金标复核判据与操作
docs/DATA_LEDGER.md          # 台账字段说明
docs/archive/           # 历史文档（不维护，保留决策依据）
docs/references/        # 大模型/自进化资料归档
docs/references/audits/ # DeepSeek/元宝/第三方尽调报告归档
HANDOFF.md              # 交接清单
```

## 服务与流水线

| 服务 | 能力 |
|---|---|
| `write` | 资产索引、`kb_ask` 引用问答、world-bible 校验 |
| `paixu` | write 索引、生成、自动评审 |
| `peasy` | `easy_ai` 后端状态、推理 |
| `span` | 统一坐标（字节/行列）校验 |
| `pipeline` | scan → generate → train → review → select → evolve → check → span，带 `state.json` 与 `--resume` |

流水线每阶段写 `output/pipeline/state.json`；失败即停，`--resume` 跳过已完成阶段。
流水线的 stage 耗时与状态见 `main.py trace`；能力路线的调研与结论见 `docs/ABILITY-TRACK.md`；历史文档（复盘、旧路线、拆分方案）在 `docs/archive/`。

## 边界与已知缺口

- Cordis 运行时默认取**同级目录**的 `allin/vendor/cordis/src`（`CORDIS_SRC` 可覆盖）；换机时保持 ai-dacao 与 allin 同根目录布局即可，无硬编码盘符。
- `packages/write` 未带 `node_modules`；全量 `npm run check` 需先 `npm install`（新仓已验：0 错误 / 2 警告 / PASS）。
- pipeline 已接 train/review/select（peasy-ai）；review 三档：accept/audit/negative。
- `span` 默认只验 AST；token 扫描按需，tokenizer 缓存后首载 0.44s。
- tokenizer 可选，用 `AI_DACAO_TOKENIZER` 指定；不设则 span 只验 AST（不烤盘符）。

## 迁移

旧三仓远端已删并复核 404；本地归档在 `G:/_archive-ai-dacao/`；
bundle 在 `bundles/`，均 `git bundle verify` 通过。
