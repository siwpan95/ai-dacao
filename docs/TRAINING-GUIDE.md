# 模型训练指南（ai-dacao 训练链路）

> 面向：在本仓训练模型的人。运行时消费侧见 peasy-ai 仓 `docs/MODEL-USAGE-GUIDE.md`，
> 框架扩展见 `docs/AI-DEV-GUIDE.md`。
> 本文不烤盘符：`<PEASY_SRC>` 占位符 = peasy-ai 独立仓的 `src` 目录，自行替换或传参。
> 所有数字为时点实测，换机 / 换金标 / 换 peasy 版本后必须重跑。

## 1. 本仓训两类模型（别混）

| | 判别式：质量判定模型 | 生成式：textgen 小模型 |
|---|---|---|
| 回答的问题 | 「这段文本是不是 slop（good/bad）」 | 「给定上下文，下一段写什么」 |
| 训练入口 | `tools/train_quality_local.py` | `packages/paixu/paixu/textgen/train.py`、`main.py bench` |
| 模型形态 | MiniMLP（char/hybrid 特征），peasy.quality.v1 | linear / TextCNN（numpy 手写） |
| 现役基线 | 金标 accuracy 0.9062（2026-12-05） | 基线见 `docs/archive/BASELINE-2026-12-04.md` |
| 权重位置 | `output/models/peasy/`（gitignore，他机重训） | `output/`（gitignore） |

**概念区分**：两者都不是微调大模型——是本仓自研的小模型 + peasy 训练器。
大模型（Qwen 等）在本链路里的角色是**资源**（词表 / 参照 / 语料源），不是被训练对象（见 §4）。

## 2. 质量判定模型：标准链路（三步 + 一道门）

```bash
# 1) 构造合成增强数据（确定性 seed=17，硬断言与金标零重叠）
python tools/build_quality_aug.py --out data/quality/train_aug.jsonl

# 2) 训练（走 peasy.quality.v1 QualityService.train）
python tools/train_quality_local.py --peasy-src <PEASY_SRC>

# 3) 金标评测（默认 eval/gold.v3.jsonl）
python tools/eval_quality_gold.py --peasy-src <PEASY_SRC>
```

**金标门是命门**：训练器按金标准确率决定 `promoted`——不达标不发布，
模型目录保留可回溯版本号。别绕过这道门直接换现役权重。

| 时点实测 | 数字 |
|---|---|
| 纯模型（无增强）金标 | 0.7500（只学到来源指纹） |
| 纯模型 + 160 条合成增强 | **0.9062**（2026-12-05 @SIWPAN） |
| 域内 test (n=156) | 0.9167 |
| 参照：TF-IDF + LogReg | 0.6875 |

数据纪律三条：

1. 金标一个字不动：增强只补训练侧覆盖，评测侧永远是真金标；
2. 金标太薄就别调参：32 条金标 1 条 = 3.125pp，扩标前不跑阈值扫描调优；
3. 数据来源进台账：`data/ledger.json`，字段说明见 `docs/DATA_LEDGER.md`。

## 3. peasy 训练器侧能力（1.15.0 时代口径）

| 能力 | 说明 | 用法 |
|---|---|---|
| vocab_size 断言 | 现役模型与 tokenizer spec 两边都声明且不等 → `NoModelError`，不再静默用旧权重 | spec 带 `vocab_size` 即启用 |
| 续训 checkpoint | 纯 SGD：可复现续训靠 **rng 状态 + epoch**（权重在 pkl 里），没有「m/v」那回事 | `resume={"rng_state":..., "epoch":n}` |
| ln(V) 判据 | 随机猜测基线参照（V 类比为哈希特征维度 256/266，是类比不是等价） | `history["ln_v"]` / `loss_ratio` / `learned` |
| seed 隔离 | `train(..., seed=...)` 显式隔离随机流；**默认沿用全局 rng**——逐候选单独播种实测把金标 0.9062 打到 0.8125，别开 | 只在 config 显式 `resume_seed` 才生效 |
| 候选评估后上线 | 候选模型先评后晋，`promote=never` 时不写现役 meta | `quality train` 契约方法 |

> 详细修复记录：peasy-ai 仓 `docs/TRAINING-GAPS-FIXED.md`（2026-12-05，33 tests OK + 金标复验 0.9062）。

## 4. Qwen2.5-0.5B-Instruct 在训练链路里的三种用法

本地已有 ModelScope 快照（HF 格式：config.json + model.safetensors + tokenizer）。
它是**资源**，不是被训练对象：

### 用法 A：tokenizer（零依赖，已实测，推荐先用这个）

- peasy 侧：`quality.tokenizer.HFTokenizer` 直接加载其 `tokenizer.json`
  （实测 2026-12-06：vocab 151643，编解码回环通过，零改动）；
- 本仓侧：`AI_DACAO_TOKENIZER=<快照目录>/tokenizer.json`（或 `--tokens`），
  hf 分支与 peasy 同算法，历史实测正文压缩率 0.887 token/字、英文 0.27/字；
- 不设则 token 计数不启用（span 只验 AST）。

**缓存直连**（1.3.0 起）：用 `tools/model_cache.py --json --tokenizer` 从本地缓存
（HF / ModelScope）直接取就绪快照的 tokenizer 路径，不必手拼盘符：

```bash
export AI_DACAO_TOKENIZER="$(python tools/model_cache.py --peasy-src ../peasy-ai/src \
  --json --tokenizer | python -c 'import json,sys;print(next(r["tokenizer"] for r in json.load(sys.stdin) if r.get("tokenizer")))')"
```
〔本机 @SIWPAN 2026-12-06 时点〕实测：Qwen2.5-0.5B 快照的 tokenizer 在 paixu
链路加载成功，「中国的首都是北京。」9 token /「hello world」2 token。换机重跑。

### 用法 B+：缓存里的其它模型（不是训练对象）

- `tools/extract_pdf_corpus.py --check-cache` 探测 PDF-Extract-Kit；本机
  〔@SIWPAN 2026-12-06〕17G 缓存含 43 个 `.incomplete`，**不就绪**，
  工具自动降级 pymupdf 文本层，显式指定 pdfkit 会被拒绝（exit 3）；
- `tools/separate_audio.py --check` 探测 HTDemucs（HF 来源，就绪）；
  `--input <wav>` 走离线缓存做四轨分离，输出不进 git。

### 用法 B：本地推理底座（需可选依赖）

- 推理消费不在本仓：装 `pip install 'peasy-ai[hf]'` 后由 peasy-ai 的
  `hf_local` provider 进程内加载（见 peasy 仓使用指南 §2）；
- 用途：给生成式流水线做「更强的小模型参照」或离线兜底对话；
- 生成质量预期按 0.5B 校准，别拿它当评审员。

### 用法 C：语料蒸馏（大模型 → 训练样本）

- 思路：用更大模型生成/改写训练文本（正例 + 定向负例），扩 `data/train.jsonl`；
- 纪律：**大模型产出一律进训练侧，金标侧保持人工**——0.75→0.9062 的教训就是
  评测侧被来源指纹污染；合成数据生成器已有确定性 seed + 零重叠断言的模板
  （`tools/build_quality_aug.py`），接大模型时沿用同一纪律；
- 相关调研与负结果：`docs/ABILITY-TRACK.md`（E1）。

## 5. 换机复现清单

```bash
# 0) 依赖：Python 3.11+；peasy extra 必装（漏装时 status 报「服务未就绪」）
python -m pip install -e ".[textgen,ml,cst,gguf,peasy]"

# 1) PKM 索引（派生物不入库，不建则 FileNotFoundError）
cd packages/write && npm ci --no-audit --no-fund && npm run pkm:build && cd ../..

# 2) 训质量模型（§2 三步）
# 3) 评测（§2 第 3 步；退出码 0 才算过）
# 4) status 验收：四行都打印且 peasy.available=True，不是「没报错」
python main.py status
```

> 权重不复现就白训：`output/` 不入库，clone 不会带权重；每台机器按本指南重训，
> 结果对不上时先怀疑数据版本与 peasy 版本，再怀疑代码。
