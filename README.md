# AI大操练（ai-dacao）

训练 AI 的综合工程：`write`（内容）/ `paixu`（引擎）/ `methods`（方法论）分层，由 Cordis 配置树挂载。

## 仓结构（2026-12-06 起）

| 目录 | 是什么 | 在版本控制里 |
|---|---|---|
| `packages/methods/` | 方法论四包（模板/零件/母题/润色） | 本仓 |
| `packages/paixu/` | 排版与资产引擎（**已被 SOP 整包 vendored** → `SOP/vendor/paixu/`，契约见 `docs/split/contracts/not-split/ai-dacao-paixu.yml` 的 `consumers`） | 本仓 |
| **`../ai-dacao-write/`** | **内容仓（正文/设定/审校）** | **独立仓 [ai-dacao-write](https://gitee.com/siwpan98/ai-dacao-write)，相对路径 `../ai-dacao-write` 自愈发现** |
| `app/` `ports/` `adapters/` `contracts/` `stack/` | 核心代码与契约 | 本仓 |

> 〔2026-12-06 @SIWPAN 时点〕正文 141MB 已拆到独立仓，本仓归档约 **10MB**（体积数字会漂，以 `du` 现场为准）。旧仓 bundle 回退源移至
> `../_archive-ai-dacao/bundles/`（仓外）。

## 快速开始

### 先决定要哪一种检出

仓里大部分是内容（〔2026-12-06 时点〕170 MB 正文与设定），代码只有几 MB。**只改代码时不要完整 clone**：

```bash
# 代码侧工作（〔2026-12-06 时点〕8 MB）：改 stack / contracts / ports，跑契约与冒烟
git clone --filter=blob:none --sparse --depth=1 https://gitee.com/siwpan98/ai-dacao
cd ai-dacao
git sparse-checkout set --skip-checks \
  stack tools contracts ports adapters app main.py pyproject.toml README.md CHANGELOG.md \
  vendor eval data packages/paixu
# write 内容仓是独立仓，约定检出在同级：../ai-dacao-write（write_service 按相对路径自愈发现）
git clone https://gitee.com/siwpan98/ai-dacao-write ../ai-dacao-write
```

这条路径能跑 `tools/contract_selftest.py`、`contract_smoke.py`、`migrate_data --check`；
**跑不了** `status` / `pipeline` / 内容 gate —— 它们要读正文与索引缓存（`output/pkm/index.json`）。
完整 clone（238 MB）才是全量工作用的。决策依据见 `docs/REPO-SPLIT-DECISION.md`。

### 完整检出

**不要 `pip install` 本仓。** 它依赖仓根下的 `vendor/`、`eval/`、`data/`、`packages/`，
这些不随 wheel 分发，装完从任意目录调用只会得到「找不到仓根」并退出 2。
`pip install -e .` 可以用（editable 指向开发树），但更直接的是 `python main.py`。

```bash
# 依赖：Python 3.11+；Cordis 运行时按 CORDIS_SRC > 仓内 vendor > 同级 allin 探测
# peasy extra 必带：它声明 peasy-ai>=1.14.1（提供 easy_ai.quality / peasy.quality.v1）。
# 漏装时 venv 会停在旧版 easy_ai 1.0.1，main.py status 报
# 「服务未就绪: ['peasy', 'evolve', 'pipeline']」——不是代码坏了，是依赖没齐。
python -m pip install -e ".[textgen,ml,cst,gguf,peasy]"

# PKM 索引是派生物，不入库；第一次 status 之前必须先建，否则索引摘要为空
cd ../ai-dacao-write && npm ci --no-audit --no-fund && npm run pkm:build

python main.py status          # 挂载服务并打印健康（退出码 0/1/2）
python main.py check           # 《格物录》世界观 SSOT 校验
python main.py generate -n 10
python main.py pipeline -n 5   # scan → generate → check → span
python main.py pipeline --resume
python main.py feedback --role good --limit 5  # 把 selected 的 top 标为质量正样本
python main.py route --text "待判定文本"
python main.py eval            # 老质量门（venv 缺模块时会失败，见「边界与已知缺口」）
python main.py ledger          # 数据台账
python tools/model_cache.py --peasy-src ../peasy-ai/src --json  # 模型缓存台账（只读）
python tools/extract_pdf_corpus.py --input <PDF> --out output/corpus/x.jsonl
python tools/separate_audio.py --check   # HTDemucs 缓存探测（--input 才真分离）
python main.py bench --data <dataset.jsonl> --pretrain <dir>
```

### 外部调用已训练模型（`tools/model_cli.py`）

不启服务、不装 Cordis 装配，子进程直接调用，输出为**单行 JSON**（稳定协议）：

```bash
# 质量判定模型（判别式，金标门晋级）—— 真实可用
python tools/model_cli.py manifest
python tools/model_cli.py classify --text "这段写得通顺、标点完整。"
printf '%s\n' '第一段' '第二段' | python tools/model_cli.py route
printf '%s\n' '{"id":"外部-42","text":"文字结构完整。"}' \
  | python tools/model_cli.py classify --jsonl

# 0.5M LM smoke（CPU 流程验证产物，禁止当生成质量结论）
python tools/model_cli.py generate --prompt "他推开门" --tokens 20
```

`generate` 的每条输出都强制带 `status:"smoke"` 与 `production_ready:false`；
模型目录走 `AI_DACAO_QUALITY_MODEL_DIR`（默认 `output/models/peasy`），
不写盘符。契约测试：`python -m pytest tools/test_model_cli.py -q`（6 项）。

`status` 的验收标准是**四行都打印且 peasy.available=True**，不是「没报错」。
旧快照（2026-12-04 的具体条数/耗时）已不可复现，故不再抄数字；当时形如：

```
write: {'docs': 1813, 'links': 2851}
paixu: write 资产: ...（来源 索引，耗时）
peasy: {'available': True, 'contract': 'peasy.quality.manifest/v1', 'model_ready': True, ...}
span: {'ok': True, 'problems': [], 'cards': ...}
```

〔本机 @SIWPAN，2026-12-05 当时态〕当时 venv 漏装 `peasy` extra，实测 `python main.py status`
以退出码 2 报 `mount failed: 服务未就绪: ['peasy', 'evolve', 'pipeline']`；
装上 extra 后重测即可，别拿旧数字当现状。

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
eval/gold.jsonl         # 历史金标（32 条，保留作回归基线）
eval/gold.v3.jsonl      # 当前评测默认（83 条：30 good / 53 bad）
                        # v2 未入库；非同源候选见 docs/GOLD-NONSHARED-REPORT.md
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
docs/QUALITY-MODEL.md        # 本地质量模型：合成增强、金标 0.9062、复现命令
docs/TRAINING-GUIDE.md       # 模型训练指南：两类模型、金标门、Qwen 快照与缓存直连
tools/model_cache.py         # 本地 HF/ModelScope 缓存台账（只读，复用 peasy 探测）
tools/extract_pdf_corpus.py  # PDF→语料（残缺缓存自动降级 pymupdf，不假装用模型）
tools/separate_audio.py      # HTDemucs 离线缓存探测 + 四轨音频分离
docs/QUALITY-MODEL-RESULT.json  # 机器可读评测结果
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

质量判定模型（判别式，与上面的生成式流水线不同路）单列：合成增强把纯模型金标从
0.75 提到 0.9062（2026-12-05〔本机 @SIWPAN〕实测），训练/评测入口是
`tools/train_quality_local.py` 与 `tools/eval_quality_gold.py`，详见 `docs/QUALITY-MODEL.md`。
模型权重在 `output/models/peasy/`（被 gitignore，他机需重训）。

流水线每阶段写 `output/pipeline/state.json`；失败即停，`--resume` 跳过已完成阶段。
流水线的 stage 耗时与状态见 `main.py trace`；能力路线的调研与结论见 `docs/ABILITY-TRACK.md`；历史文档（复盘、旧路线、拆分方案）在 `docs/archive/`。

## 训练链路（2026-12-06 实测）

> 本机时点事实（@SIWPAN，2026-12-06）；数字会漂，命令不会——以现场输出为准。

```bash
# 训一次质量判定模型（走 peasy 的 peasy.quality.v1 QualityService.train）
python tools/train_quality_local.py --peasy-src ../peasy-ai/src

# 实测输出（节选）
#   gold_accuracy: 0.9062    gold_n: 32
#   candidates: {mlp:char 0.739, mlp:hybrid 0.894, linear:hybrid 0.844}
#   version: 20261206-052648   promoted: true   model_dir: output/models/peasy
```

* 数据：`data/quality/train_aug.jsonl`（合成负样本 + 本仓训练集合并）；金标 `eval/gold.jsonl`；
* **金标门决定晋级**（`promoted`）——不达标不发布，模型目录保留可回溯的版本号；
* **消费方**：peasy 的 `quality.model_dir` 指向 `output/models/peasy` 即可 `quality classify`；
  agent 的 `agent ai` 走 peasy 的 `local-tiny`（AICore）——训练链路的模型服务判定面，对话面用 AICore。

## 边界与已知缺口

- Cordis 运行时按 `CORDIS_SRC` > 仓内 `vendor/cordis/src` > 同级 `allin/vendor/cordis/src` 的优先级探测（源码见 `stack/main.py`）；仓内已有 vendor，单独 clone 也能起，无硬编码盘符。
- 质量训练/评测走 peasy-ai **独立仓**的 `peasy.quality.v1`，不是本仓 `.venv` 的旧 `easy_ai.ai.*`：脚本用 `--peasy-src` 指向独立仓 `src`，详见 `docs/QUALITY-MODEL.md`。
- `python main.py eval` 走老 `tools/eval_gold.py`，它依赖本仓 venv 里不存在的 `easy_ai.ai.{calibration,model_store,rules}`；质量金标请用 `tools/eval_quality_gold.py`（默认金标 `eval/gold.v3.jsonl`）。
- 质量模型口径（哪个版本、哪个金标、多少分）见 `docs/QUALITY-MODEL-STATUS.md`；跨机 json 不能当本机结论。
- dse-core 已于 2026-12-05 退役：`checker-dse` 从 `cordis.yml` 注销，插件归档到 `tools/plugins/retired/`，CI 不再安装该依赖。
- `../ai-dacao-write` 未带 `node_modules`；全量 `npm run check` 需先 `npm install`（新仓已验：0 错误 / 2 警告 / PASS）。
- pipeline 已接 train/review/select（peasy-ai）；review 三档：accept/audit/negative。
- `span` 默认只验 AST；token 扫描按需，tokenizer 缓存后首载 0.44s。
- tokenizer 可选，用 `AI_DACAO_TOKENIZER` 指定；不设则 span 只验 AST（不烤盘符）。

## 迁移

旧三仓远端已删并复核 404；bundle 在 `bundles/`（write/paixu/peasy-ai 三个），
来源与校验见 `bundles/README.md`。本地归档目录随机器环境变化，不再写死盘符；
换机后以 bundle 为准恢复历史。
## 许可

MIT No Attribution（MIT-0，见 [LICENSE](LICENSE)）。第三方组件的来源与许可记账见
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与 vendor 内各目录的记账文件。
