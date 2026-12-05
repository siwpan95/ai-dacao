# SFT 数据契约 v1 · 落地状态

> 方案来源：元宝（原文归档在 `docs/reference/2026-12-05/SFT数据契约方案-元宝.txt`）
> 2026-12-05 开始实施，先做「共用底座」。

## 一、核心判断（元宝的，我认同）

> 缺的不是语料，是可回溯的 (instruction, output) 对。
> L0–L5 链本身就是造 SFT 数据最合适的产线。

这**修正了我上一轮的结论**。我原来说「SFT 需要本仓没有的指令数据」，
据此关闭了定位 B；实际上这些数据可以用自建链**生成**，不需要外部来源。

但要划清边界 —— 元宝明确说了：

> 只让它做格式类、抽取类，别让它做知识类（能力天花板会自我固化）

所以能造的是「格式 / 抽取 / 改写 / 续写」，**不能造知识问答**。
这决定了 SFT 之后模型会「按格式输出、按规则改写、接着上文写」，
仍然不会「知道该写什么」。

## 二、契约字段（已实现，`packages/paixu/paixu/textpipe/sft.py`）

| 字段 | 内容 |
|---|---|
| `schema_version` | `"sft_v1"` |
| `id` | `sha256(instruction\|input\|output\|source_json)`，source 按 key 排序 |
| `instruction` / `input` / `output` | 三段文本 |
| `task_type` | `rewrite` / `extract` / `format` / `continue` / `qa` / `classify` |
| `source` | `{kind: owned\|external, doc_id, span: [s,e]\|null, revision, license}` |
| `quality` | `{score, gate: pass\|review\|reject, judge_ver, human_calib_id}` |
| `provenance` | `{pipeline_commit, tokenizer_hash, l0_parity_hash, draft_model, provider}` |
| `length` | `{prompt_tokens, output_tokens, total_tokens}`（按 151,643 词表现算） |
| `split` | `train` / `held_out` / `calib` |

**两处落地调整**（相对元宝的原设计）：

1. `id` 里的 `source` 必须**按 key 排序**再序列化。不排序的话，同一个 source dict
   两次构造会算出不同 id，「id 唯一」这条断言就废了 —— 它本来是用来防重复样本的。
2. `total_tokens` **现算**，不信数据集里写的数。那是生成时的口径，可能与当前词表不同。

## 三、通用断言（8 条）实现状态

| # | 断言 | 状态 | 位置 |
|---|---|---|---|
| 1 | 字段必填率 100% | ✅ | `validate_record` 逐字段查 |
| 2 | id 唯一 | ✅ | `check_dataset` 比对集合 |
| 3 | encode-decode roundtrip | ⬜ **未做** | 需要 tokenizer 反向解码校验 |
| 4 | total_tokens 不超四档窗口 | ✅ | 上限 2048（四档最大） |
| 5 | instruction 与 output 无 13-gram 重叠 | ✅ | `ngram_repeat` |
| 6 | train 与 held_out 近重复 = 0 | ✅ 一半 | 查 doc 级隔离（按 doc 切），不做内容近重复 |
| 7 | 回放语料占比 5–10% | ⚠️ warn | 目前无 replay 标记，占比 0 时只警告不拦 |
| 8 | gate 分布可查 | ✅ | 报告输出 |

**第 6 条只做了一半**：元宝要的是「内容近重复 = 0」（MinHash），我做的是
「doc 级隔离」（train 与 held_out 不共享 doc_id）。后者能挡住「同一章既训又测」，
挡不住「两章写了同样的话」。**这是明确缺口，记在这里。**

## 四、路线 A 断言（8 条）实现状态

| # | 断言 | 状态 |
|---|---|---|
| 1 | span 反投影回原文，字符完全相等 | ✅ `tools/check_span_roundtrip.py` |
| 2 | L0 parity hash 与 `test_normalize_parity.py` 一致 | ⬜ 未接入（`l0_parity_hash` 目前写 `"unset"`） |
| 3 | 草稿只落 rewrite/extract/format/continue，qa → reject | ✅ `ROUTE_A_ALLOWED` |
| 4 | 分歧样本必须带 gold_provider + disagree_rate | ⬜ 未做（尚未用多 provider 生成） |
| 5 | provenance 四件套缺失率 = 0 | ✅ 必填校验覆盖 |
| 6 | instruction 不含 output 原文子串 | ✅ 同第 5 条（13-gram） |
| 7 | 同 doc span 重叠 >0.8 只留一条；单 doc ≤8 条 | ✅ **已补**（2026-12-05） |
| 8 | 固定 prompt 集 + 同口径吞吐 | ⬜ 未做 |

**第 7 条已补**（元宝点名的最大风险：任务模板同质化）。

补之前的实测：200 条里第 726 章贡献 **100 条**、第 727 章 **99 条**、第 728 章 **1 条**。
这种数据训出来的 loss 会很好看，但换一章就不行 —— **假收敛，比不训更危险**。

补之后（`MAX_PER_DOC = 8` + span 重叠 >0.8 去重）：

```
5 章 × 每章恰好 8 条 = 40 条
单 doc 条数：{726: 8, 727: 8, 728: 8, 729: 8, 730: 8}
```

**这个约束直接决定了「要多少本书」**：
2k pilot ÷ 8 条每章 = **250 章**。蜀山 99 章不够，需要多本合起来（语料池共 500+ 章，够）。

## 五、当前进度（2026-12-05）

### 已完成

| 项 | 产物 | 验证 |
|---|---|---|
| 契约定义与校验 | `packages/paixu/paixu/textpipe/sft.py` | `--selftest` 9 项断言全部能触发 |
| 校验器 CLI | `tools/check_sft_contract.py` | 合规样本不误报 |
| pilot 生成器 | `tools/build_sft_pilot.py` | 40 条（5 章×8），两类任务 |
| span 回溯验证 | `tools/check_span_roundtrip.py` | 200/200 通过，0 不匹配 |

### pilot 数据实况

```
生成 40 条（蜀山 726–730 五章，每章上限 8 条）
任务分布 {'continue': 31, 'extract': 9}
契约校验：必填率 100%，gate 全 review，通过
span 回溯：40 条全部匹配原文
```

**gate 全是 `review` 是对的**：元宝说「packs/quality 契约 v1 还没有阈值和人评一致率，
直接拿它自动过滤会悄悄把数据分布带偏」。所以未校准前一律 review，不放行。

### 一个当场被抓住的错

第一版生成器把 `length.total_tokens` 写成 0，校验器 200 条全报「非正数」。
**这正是「检查器会失败才算检查」** —— 如果校验器只看「字段存在」就通过，
这个 0 会被一路带到训练里，然后 loss 曲线莫名其妙。

## 六、下一步（按元宝的顺序）

| 序 | 做什么 | 依据 |
|---|---|---|
| **1** | **扩到 250 章**（多本书合起来）凑 2k pilot | 单 doc 8 条的上限算出 2k÷8=250 章 |
| 2 | 补第 2 条：接 `l0_parity_hash` | 有现成 fixture |
| 3 | 补第 3 条：encode-decode roundtrip | 词表已有 |
| 4 | 补第 6 条的另一半：内容近重复（MinHash） | 现在只做 doc 级隔离 |
| 5 | 加 `rewrite` / `format` 任务（需模型草稿） | 最后做，因为要引入模型 |

**为什么第 1 条优先**：现在 200 条里第 726 章可能贡献了 30+ 条，
而它们来自同一批句式。这种数据训出来的 loss 会很好看，但换成第 900 章就不行。
**这是「假收敛」，比不训更危险** —— 会让人以为方法对了。
