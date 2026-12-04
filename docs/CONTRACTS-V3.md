# CONTRACTS-V3：四份契约

> 立此文档的原因：F4 要接外部 provider，F5 要把两个消费者收口到 Document。
> 如果先写代码再定契约，F3/F4 的输出往哪挂、F5 怎么取数都会返工。
> 所以这份文档优先于代码 —— 但**契约必须能落地成可断言的检查**，
> 否则只是一纸说明。

## 契约 1：Document schema —— 层结果挂 `doc.layers`

### 问题

现在 L2 的产物是**原地写回**的：`token.pos`、`sentence.chunks`。
单 provider 时够用，但 F4 要「rule / hanlp / ltp 三方对比」时就不成立 ——
第二个 provider 会覆盖第一个，对比无从做起。

### 设计

```python
@dataclass
class LayerArtifact:
    layer: str          # "L2.pos" / "L2.chunk"
    provider: str       # "rule" / "hanlp" / "ltp"
    version: str        # 契约版本，变了就升
    spans: list[Span]   # [{start, end, label}]，start/end 是**全局字符 offset**

@dataclass
class Span:
    start: int
    end: int
    label: str
```

`Document.layers: dict[str, LayerArtifact]`，键是 `f"{layer}:{provider}"`。

**并存的规则**：
- 每个 provider 各写自己的键，互不覆盖；
- `token.pos` / `sentence.chunks` 保留为**默认 provider 的投影**（方便调用方直接用）；
- 默认 provider 由 config 的 `annotate.pos` 决定。

**为什么 L1 不挂 layers**：L1 的产物（blocks/sentences/clauses/tokens）是结构化树，
不是 span 列表。硬塞进 layers 会丢失父子关系。L1 的正规表示就是 `Document` 本身，
`layers` 只承载「可替换的标注层」。

### 断言

| 检查 | 方法 |
|---|---|
| 每个 span 的 offset 能投影回原文 | `doc.text[s.start:s.end]` 非空且等于对应单元 |
| 同一层多 provider 不互相覆盖 | 跑两个 provider 后，`layers` 有两个键 |
| 默认 provider 的投影与 layers 一致 | `token.pos` 等于 `layers["L2.pos:rule"]` 中对应 span 的 label |

## 契约 2：内部标签集

### POS（12 + 1）

| 标签 | 含义 | 备注 |
|---|---|---|
| `n` | 名词 | |
| `v` | 动词 | |
| `a` | 形容词 | |
| `d` | 副词 | |
| `p` | 介词 | |
| `c` | 连词 | |
| `u` | 助词 | 的地得着了过 |
| `m` | 数词 | |
| `q` | 量词 | |
| `r` | 代词 | |
| `w` | 标点 | |
| **`UNK`** | **未命中** | **兜底值，不假装成任何实词类** |

### 一条必须改的错误

我最初用 `n` 兜底。这等于把「未知」伪装成「名词」——
下游（F5 的评测、F4 的对比）无法区分「这个词真是名词」和「规则没覆盖到」，
准确率会被虚高，而错误类型被掩盖。

**兜底必须是 `UNK`。** 代价是基线数字会下降，但那个下降才是真实的。

### chunk（5 + 1）

| 标签 | 含义 | 旧名 |
|---|---|---|
| `NP` | 名词短语 | —（规则版暂不产出） |
| `VP` | 动词短语 | —（规则版暂不产出） |
| `PP` | 介词短语 | `prep_phrase` |
| `DP` | 「X 的」定语短语 | `de_phrase` |
| `NUMP` | 数量短语 | `numeral` |
| **`O`** | **未构成短语** | — |

改用 NP/VP/PP/DP/NUMP 是为了与外部标签集可映射（契约 3）。
旧名保留为别名，读入时自动转换，写入时只用新名。

## 契约 3：映射表（内部 ↔ 外部）

### POS

| 内部 | HanLP（CTB/PKU） | LTP（863） |
|---|---|---|
| `n` | NN / NR / NS / NT / NZ | n / nh / ns / ni |
| `v` | VV / VA / VC / VE | v |
| `a` | JJ / VA | a / z |
| `d` | AD | d |
| `p` | P | p |
| `c` | CC / CS | c |
| `u` | DEC / DEG / DEV / AS / SP / MSP | u |
| `m` | CD / OD | m |
| `q` | M | q |
| `r` | PN / DT | r |
| `w` | PU | wp |
| `UNK` | 任意未列出的 | 任意未列出的 |

映射表落在 `packages/paixu/paixu/textpipe/labels.py`，**单向**（外部 → 内部）。
内部 → 外部只在导出对比报告时用，避免两边都维护。

### gold 字段 ↔ Document 字段

| gold | Document |
|---|---|
| `text` | `doc.raw`（必须逐字相等，否则拒绝评测） |
| `pos`（`字/标签` 串） | `token.text` / `token.pos`，按出现顺序对齐 |
| `chunks`（`[类型, 片段]`） | `layers["L2.chunk:rule"].spans`，片段在 `doc.raw` 里 find 转 offset |

**「逐字相等」是硬约束**：gold 的 text 与 doc.raw 不等就拒绝评测并报错，
不做「相似度容忍」——容忍会掩盖切分口径漂移。

## 契约 4：边界回归集

`eval/textpipe_edge.jsonl`，覆盖以下类别（每类至少 1 条）：

| 类别 | 例 | 期望行为 |
|---|---|---|
| 空串 | `""` | 不抛异常，0 块 0 句 |
| 纯标点 | `"。。。！！！"` | 切分不崩，token 全 `w` |
| 纯空白 | `"   \n\n\t  "` | 0 块 |
| 超长单句 | 2000 字无标点 | 1 句，不递归溢栈 |
| 引号嵌套 | `「他说：「走。」」` | 收尾引号吸收正确 |
| 跨边界词 | `"他推开门"` + 标点在中间 | span 不错位 |
| 中英混排 | `"他说 OK，就这样。"` | 英文串不被拆坏 |
| emoji | `"他笑了🙂"` | 不崩，emoji 归 `UNK` |
| 数字/小数 | `"3.14 是圆周率"` | `3.14` 不被误切 |
| 全角半角混用 | `"３个"` + `"3个"` | 都能识别为数词+量词 |

**这些不是精度测试，是健壮性测试**：要求「不抛异常 + span 可投影」，
不要求标签正确。规则版对 emoji 标 `UNK` 就是正确行为。

## 落地顺序

| 步 | 内容 | 依赖 |
|---|---|---|
| C1 | `Span` / `LayerArtifact` / `Document.layers` + 三条断言 | 无 |
| C2 | `labels.py` 标签集 + `UNK` 兜底（**会拉低基线，如实记录**） | C1 |
| C3 | 映射表 + 旧 chunk 别名转换 | C2 |
| C4 | 边界回归集 + 评估器支持 | C2 |

C1–C4 完成后再进 F4。F4 的最大坑是「模型自带分词 ≠ L1 切分」，
这个坑的裁决规则要先在 C1 的 span 投影里立好 —— 投影冲突时以 **L1 单元边界为准**，
外部 token 跨边界就按 L1 边界切开并标记 `split=true`。

## 落地状态（2026-12-05）

四份契约全部落地成**可执行的检查**，不是文档承诺。

| 契约 | 落地位置 | 验证 |
|---|---|---|
| C1 Document schema | `types.py` 的 `Span` / `LayerArtifact` / `Document.layers` | `check_textpipe_edge.py` 断言 span 可投影 |
| C2 标签集 + UNK 兜底 | `labels.py` 的 `POS_TAGS` / `CHUNK_TAGS` | 边界检查逐 token 校验 `pos ∈ POS_TAGS` |
| C3 外部映射表 | `labels.py` 的 `HANLP_POS` / `LTP_POS` / `normalize_*` | 内部标签单向收口，别名转换可测 |
| C4 边界回归集 | `eval/textpipe_edge.jsonl` 12 条 | `tools/check_textpipe_edge.py` |

### C2 的代价：基线从 0.901 掉到 0.656，再回到 0.954

把兜底从 `n` 改成 `UNK` 之后，同一个 gold 集上：

| 阶段 | POS | UNK 比例 | 说明 |
|---|---|---|---|
| 用 `n` 兜底 | 0.901 | 无此概念 | **虚高**：把「未知」当成「名词」，而 gold 里很多字恰是名词 |
| 改 `UNK` 兜底 | **0.656** | **32.8%** | 真实水平：1/3 的字认不出 |
| 补通用高频字后 | **0.954** | **1.5%** | 词表覆盖到位后的真实水平 |

中间那个 0.656 是关键数据：它证明原来的 0.901 有相当一部分是「蒙对的」。
补词表补的是**通用高频字**（人/门/案/灯/推/开/起/上下里外…），
不是只把 gold 里的字塞进去 —— 后者能让数字好看，但对任何新文本都无效。

### 一个仍在的标签问题

`「」` 这种空引号会产生 1 个句子（2 个 token）。判定为「不崩、span 可投影」通过，
但它其实应该被 L1 过滤掉。**记在这里而不是偷偷放过**：
规则版不做空句过滤，因为空句过滤属于 L1 的 `line_filter` 职责，不是 L2 的。

