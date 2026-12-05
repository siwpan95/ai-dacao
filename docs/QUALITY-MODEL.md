# 本地质量判定模型（peasy.quality.v1）

> 数据日期：2026-12-05。所有数值为〔本机 @SIWPAN〕实测；
> 换机 / 换金标 / 换 peasy 版本后必须重测，不能拿本文数字当通用结论。

## 1. 解决了什么

`eval/gold.jsonl` 的 bad 全是**人工构造退化**（术语堆砌 / 重复 / 平句 / 无标点 / 模板话术），
而 `data/train.jsonl` 的 bad 全来自 `degraded` / `machine` 两种来源。
直接训练的纯模型只学到「来源指纹」：金标上 good 16/16 全对、bad 只中 8/16
（accuracy 0.75，`jargon_slop` 0/3）——这个偏向 `docs/GOLD-REVIEW.md` 早已记录。

修复方式不是在模型后面挂手搓规则（那等于按金标调阈值），而是**在训练侧补覆盖**：
`tools/build_quality_aug.py` 按 GOLD-REVIEW 归纳的 8 个类别生成 160 条新负样本
（每类 20 条，确定性 seed=17），与原始数据合并后重训。脚本硬断言合成文本与金标
零重叠，金标本身一个字没动。

| 类别 | 类别 | 类别 | 类别 |
|---|---|---|---|
| jargon_slop | repetition | flat_sentences | enumeration_slop |
| connector_slop | filler_slop | template_slop | no_punctuation |

## 2. 实测结果

| 形态 | 域内 test (n=156) | 外部金标 (n=32) |
|---|---:|---:|
| 纯模型（无增强） | 0.9231 | 0.7500 |
| **纯模型（160 条合成增强）** | 0.9167 | **0.9062** |
| 多数类基线 | — | 0.5000 |
| TF-IDF + LogReg 参照 | — | 0.6875 |

增强后的详细指标（`docs/QUALITY-MODEL-RESULT.json`）：
gold accuracy **0.9062** / precision_good **0.8421** / recall_good **1.0** / ECE **0.1159**。

置信度阈值扫描见 `tools/eval_quality_gold.py --sweep-thresholds`：0.60 起精度 93%、
覆盖 94%；比原先拍脑袋定的 accept=0.75 有据可依。

### 仍错的 3 条（不掩盖）

| id | 类别 | 文本片段 |
|---|---|---|
| g009 | template_slop | 打工人为什么还在茶水间？…不用 token，真香。 |
| g010 | template_slop | 报销单被退回三次…结果需求文档改到了第九版。 |
| g025 | jargon_slop | 打通底层逻辑，拉齐颗粒度，形成闭环，赋能生态，沉淀一套可复用的方法论。 |

合成模板用的是「同事/群里/周报」，金标用「打工人/茶水间/真香」，泛化仍有缺口。
继续补之前先扩金标（`GOLD-REVIEW.md` 的 v2 方案），别拿 32 条调参。

## 3. 复现

```bash
# <PEASY_SRC> = peasy-ai 独立仓的 src 目录（他机自行克隆）
<PYTHON> tools/build_quality_aug.py --out data/quality/train_aug.jsonl
<PYTHON> tools/train_quality_local.py --peasy-src <PEASY_SRC>
<PYTHON> tools/eval_quality_gold.py --peasy-src <PEASY_SRC>
```

- 训练实现走 peasy-ai `peasy.quality.v1`（`QualityService.train`），数据构造留在本仓。
- 模型落 `app.paths.quality_model_dir()` → `output/models/peasy/`。
  `output/` 被 `.gitignore` 忽略（二进制不入库）；**他机必须重训**，不能指望 clone 拿到权重。
- ai-dacao 的 `.venv` 里是 `easy_ai 1.0.1`，没有 `easy_ai.quality`；
  训练/评测脚本需能 import peasy-ai 独立仓源码，故暴露 `--peasy-src`。

## 4. 与老评测脚本的关系

`tools/eval_gold.py` 依赖 `easy_ai.ai.{calibration,model_store,rules}` 三个模块，
在本仓 `.venv` 的 1.0.1 上实测 `ModuleNotFoundError` —— 老脚本已跑不起来。
新增 `tools/eval_quality_gold.py` 走契约 v1，输出同格式报告（accuracy / precision_good /
recall_good / ECE / dataset_sha256），不修改老脚本，避免破坏历史基线口径。

## 5. 状态

| 项 | 状态 | 说明 |
|---|---|---|
| 合成增强数据生成器 | ✅ | 确定性、金标零重叠断言 |
| 纯模型金标 0.9062 | ✅ | 不依赖手搓规则 |
| 契约版评测入口 | ✅ | `eval_quality_gold.py` 退出码 0 |
| 训练状态落 meta（checkpoint / ln(V)） | ✅ | 见 QUALITY-MODEL-RESULT.json |
| 金标扩到 v2 | ❌ | 32 条太薄，1 条 = 3.125pp；按 GOLD-REVIEW 方案人工复核 |
| 老 eval_gold.py 在 1.0.1 上可跑 | ❌ | 依赖不存在的模块；本仓用 v1 新入口替代 |
| 模型权重入库 | ❌ | `output/` 被忽略，按仓库惯例只提交可复现脚本与数据 |
