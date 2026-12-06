# Changelog

本仓的变更记录。格式参考 Keep a Changelog，版本号按语义化版本。

改造期的逐项流水（改前 → 改后、实测数字）在 `docs/CONSTRUCTION-LOG.md`，
这里只记「对外可见的版本变化」。

## [1.4.0] - 2026-12-06（已训练模型的外部 CLI 接入口）

### 新增

- `tools/model_cli.py`：外部进程可直接调用的模型命令行入口，只读、不改权重。
  - quality 模型：`classify` / `route` / `manifest`，支持 `--text` 单条、stdin 逐行、
    `--jsonl`（每行 `{"id":...,"text":...}`，保留外部 id）；结构化输出一律单行 JSON；
  - 模型目录走 `app.paths.quality_model_dir()` / `AI_DACAO_QUALITY_MODEL_DIR`，
    peasy 实现走 `--peasy-src` / `PEASY_SRC` / 同级仓，**不烤盘符**；
  - `manifest` 优先读磁盘 `manifest.json`（含 metrics/dataset_sha256），避免
    `QualityService.manifest()` 从 meta.json 构造时丢指标；
  - LM：`generate` 子命令委托 `tools/sample_lm.py`（词表哈希断言与 id 映射不重写），
    输出强制带 `status=smoke` / `production_ready=false` / 警告文案。
- `tools/test_model_cli.py`：6 项子进程契约测试（JSON 协议、批量、id 保留、
  非法 JSONL 报错、manifest 指标、smoke 标注），全部通过。

### 边界

- quality 是**判别式质量模型**，不是对话模型；LM 是 0.5M 流程验证产物，
  未过金标门，禁止当生成质量结论或对外服务。两类在 CLI 层分开，不混成一个模型。

## [1.3.0] - 2026-12-06（本地缓存接入：台账 / PDF 语料 / 音频分离）

### 新增

- `tools/model_cache.py`：本地模型缓存台账（复用 peasy-ai `easy_ai.models.cache`，
  `--peasy-src` / `PEASY_SRC` 覆盖），只读输出 repo / 类型 / 体积 / `ready`
  / tokenizer 路径；来源只写 HF / ModelScope。
- `tools/extract_pdf_corpus.py`：PDF → 语料 jsonl。默认 `pymupdf` 文本层后端；
  `--check-cache` 探测 PDF-Extract-Kit 快照；残缺缓存（`*.incomplete`）下显式
  请求 `pdfkit` 后端以退出码 3 拒绝，`ocr` 后端明确报未实现——不静默假装用了模型。
- `tools/separate_audio.py`：HTDemucs 离线缓存探测 + 音频四轨分离（需 demucs /
  torch / soundfile；输出落 `output/audio/`）。

### 实测（〔本机 @SIWPAN 2026-12-06 时点〕）

- 缓存台账：HTDemucs 80MB 就绪、Qwen2.5-0.5B 953MB 就绪（tokenizer 可用）、
  PDF-Extract-Kit 16721MB / **43 个 `.incomplete` 残留 → 不就绪**；
- Qwen 缓存 tokenizer 经 `AI_DACAO_TOKENIZER` 在 paixu 链路加载成功：
  「中国的首都是北京。」→ 9 token，「hello world」→ 2 token；
- PDF 样本 32 页全部提取到 `output/corpus/`（pymupdf 文本层，未用残缺模型）；
- HTDemucs 离线加载 1.7s、1s 音频分离 9s，四轨 wav 落盘。

### 边界

- 17G 权重、语料输出、音频分轨全部不进 git；工具不写盘符，探测根走环境变量。

## [1.2.0] - 2026-12-06

**物理拆仓**：内容与代码分离。方法论留在主仓，正文拆到独立仓。

### Changed

- **`packages/write` 拆为 submodule** → [ai-dacao-write](https://gitee.com/siwpan98/ai-dacao-write)。
  用 `git subtree split` 拆出独立历史（**25 个 commit**，只有触及 write 的提交）；
  主仓保留同一路径，训练管线、PKM 双根、门禁**零改动**。
- **tag 自动归档 149 MB → 9.7 MB**（submodule 在归档里只有 gitlink，不含内容）。
- `bundles/`（46 MB 旧仓回退源）移至仓外 `../_archive-ai-dacao/bundles/`。
- 源码发布包白名单调整：write 的工具随 write 仓走，主仓包 611 文件 / 3.58 MB。

### Fixed

- 全新 clone（无 `output/pkm/index.json`）时 `main.py status` 抛 `FileNotFoundError`：
  改为返回空摘要 + 提示「先跑 pkm:build」，不再崩。
- write 仓 `.gitignore` 漏 `output/` 规则（父仓有、子仓没有）：
  索引缓存 25 MB 误入库，已移除并补规则（force push 清理历史）。

### Added

- `docs/REPO-SPLIT-EXECUTION.md`：拆仓执行方案与实测数据（取代旧决策文档的「暂不拆」结论）。
  `docs/REPO-SPLIT-DECISION.md` 已加「已被取代」横幅（其体积/克隆实测仍有效）。
- `tools/data_manifest.py` + `data/MANIFEST.json`：声明 real:synthetic 比例（**48.1%**）、
  长度分布、去重率、合成样本对真实语料的 8-gram 新颖度（中位 **100%**）。

## [1.1.0] - 2026-12-06

方法论与内容解耦；数据质量整改。本版起可只发布源码（约 4 MB），不含作品正文。

### Added

- **方法论库独立**：`packages/methods/`（模板包 / 零件库 / 母题库 / 润色包），
  与内容库 `packages/write/` 物理分离。PKM 扫描器支持**双根**（`packages/methods` 存在即挂载），
  内容侧 174 处 `[[通用模板包/…]]` 链接**无需改写**即可跨根解析。
- `packages/methods/METHODS.md`：四类方法论资产的统一注册表（入口 / 路径 / 校验命令）。
- `tools/check_methods_registry.py`：注册表引用路径门禁，挂 `npm run check:methods`。
- **品类化润色技能**：`SKILL.md` 改名「品类润色」，三条通用铁律 + 参数全部从 profile 读；
  `profile.py use` 强制校验 `min_han`，缺则拒绝生成配置。
- `profiles/_template/`：新品类接入三步（复制 → 填参 → use），含字段说明。
- `23-剧本评估模板`（Coverage）：一页评估 logline / 结构 / 人物 / 品类契约 / comps。
- `docs/GENRE-MATRIX.md`（9 品类矩阵）、`docs/HOLLYWOOD-ALIGNMENT.md`（15 工位对照）、
  `docs/AI-DACAO-NORTH-STAR.md`（大方向：训练 AI 顺手写书）。
- `tools/audit_training_data.py`：训练数据只读审计（lineage / 多样性 / 长度 / 污染）。

### Changed

- **质量模型重训**：隔离 291 条 JSON 残渣脏样本后，v3 金标 **0.8434 → 0.9398**（+9.6pp），
  v1 0.8438 → 0.9375。旧权重备份 `output/models/peasy.bak-before-clean/`。
- SFT 任务分布 **47.2% → 80.0%**（逗号阈值 3→2、章节默认 3→12）。
- 索引缓存移出内容目录：`PKM/index.json` → `output/pkm/`，PKM 体积 30MB → 1.9MB。
- 润色包 `config.base.json` 与 `profiles/shushan/` 分层：8 个蜀山实测参数下移，base 只剩结构项。

### Fixed

- 「不禁」假阳性：豁免条件依赖已被括号清洗掉的格式，改为语义判据（后接心理动词才报）。
- 索引迁移漏改 3 处消费方（`stack/`、`paixu/stack/`、`kb_ask.py`），`main.py status` 恢复。
- 语料误收 `.bak` 备份目录：570 → 479 个文件。
- 契约冒烟缺 `easy_ai` 时抛裸 Traceback，改为可操作提示（退出码 2）。
- `git archive` 在 `core.autocrlf=true` 下的行尾漂移：发布包强制 `core.autocrlf=false`。
- 搬迁丢失的 LF 规则：补 `packages/methods/.gitattributes`。

### Removed

- 291 条 `source=machine` 的脏样本（JSON 对象被序列化进 text 字段），隔离至 `data/quarantine/`。
- `dse-core` 依赖退役。

## [1.0.0] - 2026-12-05

首个正式版本。此前是 0.1.0 的「可运行骨架」。

### 架构

- **四层分离**：`stack/`（Cordis 装配，615 行）→ `app/`（装配与 stage）→
  `ports/` + `adapters/`（端口与实现）→ `contracts/`（数据契约）。
  `domain` 层是 `packages/{write,paixu}` 与外部 `easy_ai`。
- **数据契约**：七个 `draft-07` schema（dataset / dataset-manifest / label / selected /
  report / ledger / pipeline-state），`contracts/validate.py` 自实现子集校验，
  **未实现的关键字报错而非静默跳过**。四个写入点接入 `guard()`，`PEASY_STRICT=1` 时抛错。
- **质量端口**：`QualityPort` 两个实现（进程内 facade / stdio 桥接），配置或环境变量切换，
  业务代码不动。`peasy_service` 不再直接 import `easy_ai.quality`。
- **stage 化流水线**：十个 stage 各有命名方法，`--stage` 可单跑、`--list-stages` 可枚举，
  逐 stage `input_hash` 决定 `--resume` 跳过谁。

### 质量与门禁

- **金标门**：训练产出候选后，用金标评估；提升 < 0.02 且未连续三次优于现役 → 候选留
  `versions/`、现役不动。取代了「peasy 用历史最优 test 做棘轮」的旧机制。
- **评测回归门**：`--baseline` 比较，accuracy 跌 > 0.02 或 ECE 涨 > 0.05 则失败；
  口径不同（tokenizer 或金标不同）**拒绝比较**（退出码 2）。
- **评测口径**：按 `manifest.tokenizer` 的 spec 决定是否注入词表，与训练口径一致。
- **阈值扫描**：`--sweep-thresholds` 输出 precision / coverage 曲线。

### 观测

- 一次 pipeline 一条 trace，每个 stage 一个 span（`easy_ai.telemetry`）；
  `main.py trace [--limit] [--detail]` 与 `peasy-ai trace doctor` 读同一份 jsonl。

### 数据

- 训练集 1,194 条（人写 600 / 构造退化 299 / 生成器真实输出 293），
  分层抽样按书名、`good` 与退化源不重叠。
- 金标 v2 125 条（good 72 / bad 53，其中生成器输出 37），候选集与复核判据见
  `docs/GOLD-REVIEW.md`。
- 词表入仓 `vendor/tokenizer/`（2.0 MB，含来源与许可记账）。

### 工程

- 去符盘：`F:/models` 七处 → 0；tokenizer 由环境变量或仓内路径提供。
- gate 分三档（fast 2.8 s / deep / hygiene），检查器并发 4 路；pipeline 25.4 s → 5.8 s。
- 契约自检 `tools/contract_selftest.py`：15 条坏数据必须报错、3 条合法数据必须通过。
- 冒烟 `tools/contract_smoke.py --transport both`：六方法字段集合两种 transport 完全一致。

### 已知边界

- 金标 v2 **未经人工复核**，基线标 `provisional`；
- 在 v2 上 `accuracy 0.672 < 0.75` 的绝对门——按原标准模型不达标，能力轨 E2/E3 在做；
- `packages/write` 的 449 万字内容库与 `paotuan` GUI 未动；
- 物理拆仓（`docs/archive/REPO_SPLIT.md`）未执行，本轮只做逻辑边界。

## [0.1.0] - 2026-12-04

三仓合一：`write` / `paixu` / `peasy-ai` 并为一个工程，单一入口 `main.py`，
Cordis 配置树挂载六个服务，双端公开。
