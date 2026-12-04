# Changelog

本仓的变更记录。格式参考 Keep a Changelog，版本号按语义化版本。

改造期的逐项流水（改前 → 改后、实测数字）在 `docs/CONSTRUCTION-LOG.md`，
这里只记「对外可见的版本变化」。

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
