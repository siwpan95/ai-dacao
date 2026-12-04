# AI大操练（ai-dacao）

三合一整合工程：**唯一入口**，`write` / `paixu` / `peasy-ai` 作为子包，由 Cordis 配置树挂载。
三个旧仓的远端已删除，历史以 bundle 形式留在本仓。

## 快速开始

```bash
# 依赖：Python 3.11+；Cordis 运行时默认取同级 allin/vendor/cordis/src（CORDIS_SRC 可覆盖）
python -m pip install -e ".[textgen,ml,cst,gguf]"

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
docs/RETROSPECTIVE.md   # 本次复盘
docs/SELF_EVOLUTION.md  # 自研 AI 进化环 v0
docs/EVOLUTION_ROADMAP.md # 进化路线与升级清单
eval/gold.jsonl         # 固定金标集（32 条）
data/ledger.json        # 数据来源台账
docs/STATUS_REPORT.md   # 现状分析与对标报告
docs/RESEARCH-2026-12-04.md  # 调研：协议/编排/契约/迁移/数据质量
docs/REFACTOR-PLAN.md   # 改造计划书：分阶段、带验收与回滚（已按指示暂缓）
docs/BASELINE-2026-12-04.md  # 摸底基线：实测数据与「调整 or 大改」的判定
docs/CONSTRUCTION-PLAN.md    # 施工清单：唯一执行口径，T01–T23 + 能力轨 E1–E3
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
peasy review 的缺陷与增强记录见 `docs/PEASY_REVIEW.md`；进化环见 `docs/SELF_EVOLUTION.md`；完整路线与 P0/P1 清单见 `docs/EVOLUTION_ROADMAP.md`。

## 边界与已知缺口

- Cordis 运行时默认取**同级目录**的 `allin/vendor/cordis/src`（`CORDIS_SRC` 可覆盖）；换机时保持 ai-dacao 与 allin 同根目录布局即可，无硬编码盘符。
- `packages/write` 未带 `node_modules`；全量 `npm run check` 需先 `npm install`（新仓已验：0 错误 / 2 警告 / PASS）。
- pipeline 已接 train/review/select（peasy-ai）；review 三档：accept/audit/negative。
- `span` 默认只验 AST；token 扫描按需，tokenizer 缓存后首载 0.44s。
- tokenizer 可选，用 `AI_DACAO_TOKENIZER` 指定；不设则 span 只验 AST（不烤盘符）。

## 迁移

旧三仓远端已删并复核 404；本地归档在 `G:/_archive-ai-dacao/`；
bundle 在 `bundles/`，均 `git bundle verify` 通过。
