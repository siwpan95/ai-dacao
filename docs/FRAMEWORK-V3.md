# FRAMEWORK-V3：文本处理分层框架

> 立此文档的原因：我此前三次用「现状」当「需求」——「零三方依赖」是现状，
> 「parser 做不了」是推断，都被我写成了约束。这份计划书按原始要求重写：
> **把框架搭全，默认不启用；按需启用，不是按需增量。**

## 一、三处判断纠错（含实证）

| 我说过 | 事实 | 性质 |
|---|---|---|
| 「write 侧没有括号工具」 | `通用润色包/tools/count.py` 计数全角括号并要求为 0；`extract.py` 用 `strip("（）()")` 去括号 | **我没查** |
| 「零三方依赖是定位」（用来否决 parser） | 那是**现状描述**。现状不等于需求；锁死依赖会挡住后面所有层 | **把现状当需求** |
| 「骨架生成不需要句法树，所以不做 parser」 | 理由不成立：需求会变，且「不做」应该是配置项而不是能力缺失 | **用当下需求封死未来** |

第三条还有一个后果：三处括号口径互不一致（`count.py` 要求 0 个、`extract.py` 直接 strip、
我的 `textfilters.PAIRS` 做配对校验）。**这正是「按需增量」的产物** ——
每遇到一个需求补一处，没有统一层。

## 二、调研结论

### 2.1 组件化是共识（三家架构一致）

| 框架 | 机制 | 可借鉴的点 |
|---|---|---|
| spaCy | `config` 里声明 `pipeline = ["tok2vec","tagger","parser","ner"]`，可 `disable` / `exclude`；registry + entry points 注册组件 | **声明式装配**：pipeline 是配置，不是代码路径 |
| Stanza | `Pipeline('zh', processors='tokenize,pos,depparse')` | **按处理器列表组合**，只加载用到的 |
| HanLP | `Component` 抽象根 + `Pipe`（算法 + 输入字段 + 输出字段绑定）+ `Pipeline`；可 save/load 为 JSON | **输入/输出字段显式声明**，组件间靠 Document 交换 |

三家的共同点：**能力是组件，装配是配置，缺失的组件不影响其他组件**。
这正好解决「默认不启用但要能启用」。

### 2.2 许可矩阵：这才是「句法 parser 不能随仓分发」的真理由

| 工具 | 源码许可 | 模型许可 | 能否随 MIT-0 仓分发 |
|---|---|---|---|
| HanLP 2.x | Apache-2.0 | 中文模型**「仅供研究与教学使用」**，多语种 CC BY-NC-SA 4.0 | **不能** |
| Stanford CoreNLP | **GPL-3** | — | **不能**（传染） |
| jieba | MIT | 无模型（词典） | 可以 |
| LTP / pkuseg | 未逐字核实 | 未逐字核实 | 待查（不冒充结论） |
| 自训（本仓 `train_lm.py`） | 自有 MIT-0 | 自有 | 可以 |

**结论**：不是「零依赖所以不做」，而是**没有一个既能商用、又能随仓分发的中文句法模型**。
所以设计成「接口 + 内置启发式实现 + 可选外部适配器（用户自装、自担许可）」，
而不是「不提供这个能力」。

### 2.3 规范化：NFKC 对本仓有害

标准清洗管线（Project Navi 六阶段）是 `null → 不可见字符 → NFKC → 同形字 → re-NFKC → 转义`。
但 **NFKC 会把全角 `（）` 转成半角 `()`**，而本仓的正文用全角括号做排版标记
（`count.py` 要求全角括号为 0 恰说明它们是「要处理的标记」而不是正文）。

所以本仓的规范化必须**分层且可关**：

| 阶段 | 做什么 | 默认 |
|---|---|---|
| 不可见字符 | 零宽、BOM、方向控制符 | **开** |
| 空白规整 | 连续空行压缩、行尾空白 | **开** |
| 全角/半角 | 数字字母半角化 | **开** |
| 标点统一 | 半角 `,` → 全角 `，`（中文语境） | **开** |
| NFKC | 兼容字符合成 | **关**（会改全角括号） |
| 同形字 | 西里尔/希腊字母冒充拉丁 | **关**（与中文无关） |

## 三、分层框架

```
L0 normalize   文本规范化（去噪、空白、标点口径）
L1 segment     切分（章 → 段 → 句 → 子句 → 词）
L2 annotate    标注（词性 / 依存 / 短语块），可插拔
L3 structure   结构（Document / Block / Sentence / Clause 的统一数据载体）
L4 produce     生成与改写（骨架、模板、重排）
L5 evaluate    评测（形状对齐、token 计量、质量判官）
```

每层都是「接口 + 内置实现 + 可选实现 + 配置开关」。核心规则：**上层只依赖接口，不依赖具体实现。**

### L0 normalize

| 项 | 内容 |
|---|---|
| 接口 | `normalize(text: str, profile: str) -> NormalizedText`（含 `changes: list[Change]`） |
| 内置 | 不可见字符剥离、空白规整、全角半角、标点统一（零依赖，`unicodedata` + `str.translate`） |
| 可选 | NFKC / 同形字映射（默认关） |
| 复用 | **口径必须与 `通用润色包/tools/count.py` 对齐**：全角括号计数、引号配对、半角标点检测 |
| 产出 | 每处改动带位置与原因，可回溯（不是静默改文本） |

### L1 segment

| 层 | 内置实现 | 可选实现 |
|---|---|---|
| 章 | 正则识别 `第N章` / `# 第N章`（复用 `extract.py` 的三种写法） | — |
| 段 | 空行切分 | — |
| 句 | 标点切分（`。！？…` + 引号收尾处理） | — |
| 子句 | 逗号/分号切分 | — |
| 词 | **字级**（现状） | jieba（MIT，可随仓）/ 自训 BPE（已有 `train_lm.py`） |

### L2 annotate（本轮只建接口，默认全关）

| 能力 | 接口 | 内置（零依赖，规则版） | 可选适配器 |
|---|---|---|---|
| 词性 | `pos(tokens) -> list[Tag]` | 虚词表 + 后缀规则（`的/地/得`、`了/着/过`、`们`） | jieba.posseg / HanLP |
| 短语块 | `chunks(tokens, tags) -> list[Chunk]` | 基于虚词边界的「的」字结构、数量词块、介词块 | — |
| 依存 | `dep(sentence) -> list[Arc]` | **不实现**（规则做不出可靠依存） | HanLP / LTP（用户自装，许可自担） |
| 成分 | `constituency(sentence)` | 不实现 | 同上 |

**为什么内置只做词性与短语块**：这两个能用规则做到「有用」；依存做不出可靠结果，
硬做会得到看起来像树、实际没信息量的东西。接口留着，实现留空，由外部填。

### L3 structure

统一数据载体，避免每层各造一套字典：

```python
@dataclass
class Token:    text: str; start: int; end: int; pos: str = ""
@dataclass
class Clause:   tokens: list[Token]; text: str
@dataclass
class Sentence: clauses: list[Clause]; text: str; quote: bool = False
@dataclass
class Block:    sentences: list[Sentence]; kind: str = "prose"   # prose / dialogue / meta
@dataclass
class Document: blocks: list[Block]; path: str; meta: dict
```

**所有层之间只传 Document**（HanLP 的做法）。好处：换实现不改调用方；
坏处：需要一次性的结构定义成本 —— 这个成本现在付，比以后改十处便宜。

### L4 produce

现有 `skeleton_gen` / `paixu` 模板生成接入 L0–L3：
- 语料先过 L0 规范化，再走 L1 切分（现在是各自实现，口径会漂）
- `compose` 的骨架统计改为基于 `Sentence`/`Clause` 对象，不再用字符串 split

### L5 evaluate

现有 `shape_check`（形状对齐）、`eval_gold`（判官）、`span`（token 计量）纳管，
统一从 Document 取数，不再各自读文件。

## 四、配置（默认全关的按需启用）

`stack/cordis.yml`：

```yaml
- id: textpipe
  config:
    normalize:
      profile: zh_prose        # zh_prose / zh_raw / ascii
      nfkc: false              # 会改全角括号，默认关
      homoglyph: false
    segment:
      word: char               # char / jieba / bpe
    annotate:
      pos: rule                # rule / off / jieba / hanlp
      chunk: rule              # rule / off
      dep: off                 # off / hanlp / ltp（需自装 + 自担许可）
```

**关键**：`dep: off` 是配置值，不是「没有这个能力」。装上适配器、改一行配置即可启用。

## 五、复用纪律（防止再写一套）

新增任何文本处理逻辑前，先查 `packages/write/tools/TOOLS_MAP.md` 与
`通用润色包/tools/`。已存在的口径以**那里为准**，本仓只做封装与统一，不另立标准。

| 现有资产 | 本仓如何使用 |
|---|---|
| `count.py` 的括号/引号/半角口径 | 作为 L0 的验收标准，不重新定义 |
| `extract.py` 的章题识别（三种写法） | 作为 L1 章切分的实现来源 |
| `textfilters.PAIRS` | 降级为 L0 的一个检查项，不再单独使用 |
| `paixu.textgen.tokenizer` | 作为 L1 词切分的一个实现 |

## 六、批次与验收

| 批次 | 内容 | 验收 |
|---|---|---|
| **F1** | L0 + L3 + 三处括号口径统一 | 同一段文本，`count.py` 与 L0 的括号计数一致；48 个已知变体用例全过 |
| **F2** | L1 切分（章/段/句/子句），接 `skeleton_gen` | 切分结果与现有 `load_paragraphs` 在重叠部分一致率 ≥ 95% |
| **F3** | L2 接口 + 规则版词性/短语块（默认关） | `pos: off` 时零开销；`pos: rule` 在 20 句上人工抽检 ≥ 80% 正确 |
| **F4** | L2 外部适配器骨架（HanLP/LTP，默认关、不装依赖） | 未装库时报明确错误，不静默降级 |
| **F5** | L4/L5 收口 | `shape_check` 与 `eval_gold` 从 Document 取数，结果与现在一致 |

## 七、明确不做（这次理由站得住）

| 不做 | 理由 |
|---|---|
| 随仓分发中文句法模型 | HanLP 中文模型「仅供研究与教学」，CC BY-NC-SA；Stanford 是 GPL-3。分发即违约 |
| 自己训句法模型 | 需要树库（CTB/UD 中文），语料与标注成本远超本仓能力，且与「写小说」目标无关 |
| 用 NFKC 做默认规范化 | 会把全角括号转半角，破坏现有排版标记（`count.py` 要求全角括号为 0 正说明它们是标记） |

三条都是「有具体代价」的判断，不是「现在没有所以不做」。

## 八、实现进度

| 层 | 文件 | 状态 |
|---|---|---|
| L0 | `paixu/textpipe/normalize.py` | **已实现**，口径对拍 0 差异（`tools/test_normalize_parity.py`） |
| L1 | `paixu/textpipe/segment.py` | **已实现**（章/段/句/子句/词），句切分 6 条边界用例全过 |
| L2 | `paixu/textpipe/annotate.py` | **接口 + 规则版 + off + 外部占位**，默认 off |
| L3 | `paixu/textpipe/types.py` | **已实现**，`to_dict`/`from_dict` 可序列化 |
| L4 | `tools/skeleton_gen.py`、`paixu/textgen` | 待接（F2） |
| L5 | `tools/shape_check.py`、`eval_gold.py` | 待接（F5） |

F2 起把 `skeleton_gen.load_paragraphs` 与 `build_lm_corpus` 的切分换成 `build_document`，
验收标准：在重叠部分与现有实现的段落/句子一致率 ≥ 95%。

## 九、装配层（2026-12-05 补）

### 一次判断纠错

我原本打算「等 F2 有消费方再加 cordis 配置」，理由是怕重演
「配置看着有值、实际挡死更好路径」。这个判断是错的：

**那个 bug 的成因是配置被启用后把更好的路径挡住了。默认 `off` 时链路根本不同，
等于不执行，不会造成影响。** 用「等有需求再加」来回避，仍然是「增量替代完整」。

所以改成一次建全，三件都到位：

| 件 | 文件 | 作用 |
|---|---|---|
| 配置 | `paixu/textpipe/config.py` | `TextpipeConfig`，支持 cordis dict 与环境变量两种装配 |
| 装配 | `paixu/textpipe/pipeline.py` | `Textpipe`，`enabled=False` 时**每个方法立刻返回原值** |
| 服务 | `stack/services/textpipe_service.py` + `registry.py` + `cordis.yml` | 进容器，`ctx.textpipe` 可无条件调用 |

**关键性质**：调用方不需要 `if service:`。关着时 `normalize()` 返回原文、
`document()` 返回空 `Document`、`tokens()` 返回空表 —— 行为与不接线完全一致，零开销。

### 真正的风险改由 `describe()` 兜住

「开了但配错」（比如把实现写死成一个更差的）才是真风险。对策不是不写配置，而是**可自查**：

```
$ python main.py status
textpipe: {'enabled': False, 'normalize': {'profile': 'zh_prose', 'nfkc': False, ...},
           'annotate': {'pos': 'off', 'chunk': 'off', 'dep': 'off'}}
```

本项目已经中过两次「配置有值但不生效」：`input_hash` 指向不存在的 `archive/gen.jsonl`、
`span.tokens` 写死旧词表。两次都是**没有一处能打印实际装配状态**。现在有了。

### 一行开启实测

```
enabled: false → status 报 enabled: False
enabled: true  → status 报 enabled: True（其余字段不变）
还原           → 回到 False
```

### 调用方接入状态（如实列出，不写成「已完成」）

| 调用方 | 状态 |
|---|---|
| `main.py status` | **已接**（`describe()` 输出） |
| `tools/skeleton_gen.py` 语料加载 | 待接（F2） |
| `tools/build_lm_corpus.py` | 待接（F2，可用 `TextpipeConfig.from_env()`） |
| `tools/shape_check.py` | 待接（F5） |
| `stack/services/span_service.py` | 待接（F5，token 计量改从 Document 取） |

`from_env()` 已经实现（`AI_DACAO_TEXTPIPE` / `_PROFILE` / `_WORD` / `_POS`），
tools 侧接入时不需要再新增配置机制 —— 这是「框架先建全」的实际用处。

## 十、F2 进展：L0 接入 tools（切分粒度统一待做）

F2 拆成两半，先做风险低的那半：

| 半 | 内容 | 状态 |
|---|---|---|
| F2a | `skeleton_gen` 接入 L0 规范化（`--textpipe`，默认关） | **已完成** |
| F2b | 切分从「行级 + `re.split`」换成 `build_document` | **未做**，会改变子句粒度，需重新校准 `shape_check` 阈值 |

### F2a 实测

```
python tools/skeleton_gen.py -n 2 --corpus <书> --seed 7            # 默认，行为不变
python tools/skeleton_gen.py -n 2 --corpus <书> --seed 7 --textpipe # 打印装配状态后处理
→ 两条输出完全相同（该语料没有需要规范化的字符，符合预期）
```

### 为什么不顺手做 F2b

`skeleton_gen` 现在按「行 → 标点切分」得到子句，`build_document` 按
「块 → 句 → 子句」得到。前者把「一句话」也当子句，后者会先切句。

**这会让分句数分布整体变化**，`shape_check` 的三条阈值（TV ≤ 0.10 / 越界 0 / 失败率 ≤ 2%）
都要重新校准。所以它单独一批，不能顺手混进来 ——
混进来的结果是阈值失效却看不出来。

### 一处踩坑（记账）

`from paixu.textpipe import build` 写进 `skeleton_gen.main()` 会**遮蔽模块级的 `build()`**
（骨架统计函数），后面 `build(paragraphs, ...)` 直接 `UnboundLocalError`。
改成 `build as build_pipe`。这类遮蔽在动态语言里只会在运行时炸，所以记在这里。

## 十一、F2b 完成：切分统一到 L1

### 对照实验（先量再切）

同一本书（蜀山，8,749 段），两种切分在**同款过滤条件**下对比：

| | 旧：行级 + 标点切 | 新：块 → 句 → 子句 |
|---|---|---|
| 单元数 | 30,822 | 24,737（−19.7%） |
| 段落/块 | 8,749 | 7,542 |
| 平均长度 | 7.2 字 | 7.3 字 |
| 1-5 字占比 | 35.7% | 34.0% |
| 6-10 字占比 | 51.1% | 52.3% |
| **长度分布总变差** | — | **0.017** |

**结论：切分器可以替换。** 长度分布几乎不动（0.017），单元数少 19.7% 的原因是
新切分把「引号内的句号」当句末（`他说。` 独立成句），旧实现把它并进前一片。

### 一个必须先做的诊断

第一轮对比显示 TV = 0.154、单元数 +245%，看起来「切分器差异巨大」。
实际原因是**两边的过滤器不同**：旧实现要求 `len ≥ 4` 且 `acceptable(片+"。")`，
新实现什么都没过滤。加上同款 `clause_filter` 后 TV 立刻降到 0.017。

**所以差异在过滤器，不在切分器。** 这也说明过滤器必须做成参数（`clause_filter`），
不能藏在某一方的实现里 —— 否则换切分器就等于换过滤口径，两者混在一起没法归因。

### 替换后暴露的真回归：`。，`

新切分的子句保留句号，`compose` 里 `"，".join(...) + "。"` 就拼出 `。，`：

```
修前：挂得住是因为钉子上有那个圈。，圈画在那里。
修后：挂得住是因为钉子上有那个圈。圈画在那里。
```

`join_clauses()` 按「前一片是否以句末标点结尾」决定插不插逗号。

### shape_check 补第四条判据（补盲区）

**上面那个 `。，` 回归，原有三条判据全部通过**（TV 0.034 / 越界 0 / 失败率 0）——
分布对了不等于输出能看。

新增：

| 判据 | 阈值 | 含义 |
|---|---|---|
| 连续标点 | **0** | `。，` / `，，` / `。。` 等拼接缺陷 |

反向验证：把 `join_clauses` 临时退回 `"，".join`，`shape_check` 立刻 `rc=1`；
改回来 `rc=0`。**检测器会失败，才证明它在检测。**

### 现在的形状判据（四条）

```
形状总变差距离  0.034  ≤ 0.10  通过
越界产出           0  = 0     通过
抽样失败率       0.0  ≤ 0.02  通过
连续标点           0  = 0     通过
```

蜀山与霜语两本都过。

## 十二、F3 完成：规则版 L2 真接入

定位按规格摆正：**规则版不是拼精度，是零依赖、确定性、可回归的 baseline**——
给 F4（外部模型）当对照，给 F5（评测）当稳定输入。三条硬约束写进模块 docstring：
全覆盖不抛异常 / 确定性 / 坐标贴 L1。

### 0. 先修了一个会污染整条链的缺陷

上一版里一个句子的**多个子句共用同一个 `start`**，`Document.text` 又用一个 `\n`
拼 blocks（原文是 `\n\n`）。后果：第二个块之后所有 span 整体错位，
而且**不报错**。

修法两件：
1. `split_sentences_spans` / `split_clauses_spans` 返回 `(text, start, end)`，偏移逐级传递；
2. `Document` 增加 `raw` 字段保存规范化后的原文，span 的坐标系指向它。

`verify_spans()` 把这件事变成可断言：`doc.text[start:end] == 单元.text`，任一处不成立就报。

### 1. 规则分层（按确定性从高到低）

| 层 | 内容 | 例 |
|---|---|---|
| L1 词典 | 单字词表 | `的/地/得/着/了/过` → u，`在/从/把/被` → p |
| L1.5 上下文 | 后接体标记（`了/着/过/得`）→ 动词 | `亮着`、`蹲着`、`开得` |
| L2 正则 | 数字串整段匹配 | `一二三` → m |
| L3 后缀 | `们`→r、`子/儿/头`→n、`走/说/看/放`→v | — |
| 兜底 | 一律给 `n`，**绝不返回空** | 生僻字 |

冲突按顺序胜出，先命中者返回 —— 不依赖字典迭代顺序，因此确定性成立。

### 2. 三个实测踩出来的规则 bug

| bug | 现象 | 修法 |
|---|---|---|
| `着` 同时进 u 组和 p 组 | 后赋值的 p 抢走它，`亮着` 的「着」被当介词，介词短语一路吞到句末 | p 组去掉「着」 |
| `了` 没进助词组 | 被 `是有了在` 那条 `setdefault` 判成动词 | 助词组补「了」 |
| chunk 跨子句收集 token | 子句边界丢失，`到` 的宾语吞掉整句 | 逐子句扫，介词宾语遇动词即终止 |

第三条是**结构错误**，另两条是**词表错误**，都会让下游拿到错位的坐标或错误的短语。

### 3. de_phrase 左边界

只取「的」前一个字，`纸上的` 会变成 `上的`（F1 因此掉 0.19）。
改成往前扩到虚词/标点/动词为止。

### 4. 基线数字（`tools/eval_textpipe.py`，15 句 gold）

| 指标 | 实测 | 下限 |
|---|---|---|
| POS 准确率 | **0.901**（118/131） | 0.75 |
| chunk F1 | **1.000**（P 1.00 / R 1.00，16/16） | 0.60 |
| span 投影 | **0 问题** | 0 |

**chunk F1 = 1.0 是小样本的产物，不是普遍水平。** 15 句 16 个 chunk，
规则刚好覆盖了这几类（de_phrase / numeral / prep_phrase）。
换成整本书的随机抽样，数字一定掉。**这个基线用来做回归对照，不用来宣称精度。**

> **订正（2026-12-05 追加）**：`0.901` / `0.954` 只在**那 15 句 gold** 上成立。
> 用 `tools/coverage_report.py` 量真实目标域（小说正文 30 篇 / 111,758 token），
> UNK 占 **40.2%**。所以这些数字**不代表**规则版可用，只代表「在自挑样本上可用」。
> 详细数据见第十五节。

顺带一个教训：第一版 gold 里保留了逗号（`，/w`），而 L1 切分不吃逗号，
逐位置比对整体错位，POS 一度只有 0.709 —— 那不是规则差，是 gold 错。
改成「chunk 用文字片段、pos 只标 token」后回到 0.885 → 再修规则到 0.901。

### 5. 注册成可选 stage

`pipeline` 新增 `annotate` stage，位置在 `generate` 之后：

```yaml
annotate:
  enabled: false     # 关着时 stage 返回 skipped，零开销
  pos: rule          # off / rule / external
```

开启后对最新一批产物做 L1 + L2 并输出结构统计（实测 52 条产物）：

```
句 103 / 子句 173 / token 2770
pos: n 1560, w 277, u 196, q 159, p 141, m 132, v 114, d 87, c 75, r 29
chunks: numeral 132, prep_phrase 130, de_phrase 76
span_problems: []
```

`off` 与 `enabled: false` 都零开销，这是默认档的硬要求。

## 十三、F4 完成：L2Provider 接口 + 三方对比

### 为什么拆成「provider + 投影」两层

模型自带分词 ≠ L1 切分。HanLP 会把「推开门」切成 `推开/门`，L1 是字级 `推/开/门`。
若让 provider 直接写 `token.pos`，每个 provider 都得自己处理边界对齐 ——
同一段逻辑写三遍，各写各的错法。

所以：

| 层 | 职责 |
|---|---|
| provider | 只做一件事：`analyze(text) -> [(片段, 标签)]`，忠于模型自己的切分 |
| 投影 | 统一裁决：把任意切分投影回 L1 单元 |

### 三条边界裁决（写死在 `project_spans` 里）

| 情形 | 裁决 |
|---|---|
| 片段完全落在一个 L1 单元内 | 该单元取外部标签 |
| 片段跨多个 L1 单元 | 按 L1 边界切开，每段取该标签，`split=True` |
| L1 单元未被覆盖 | `UNK`（**不猜**） |

第三条最容易做错：猜一个标签会让下游以为模型真认识。

### 投影自测（不依赖 hanlp）

`tools/test_provider_projection.py` 用**假 provider** 造五种边界，5/5 通过：

| 用例 | 情形 | 结果 |
|---|---|---|
| `same_split` | 切分一致 | split 0 |
| `coarse_split` | 模型切「推开」 | split 2（推、开 各得 v） |
| `shifted_split` | 模型切「推/开门」 | split 2 |
| `partial_cover` | 只覆盖前三个字 | 后两个 `UNK` |
| `missing_fragment` | 模型吐出原文没有的片段 | 跳过并计数 |

**必须能脱离外部库测试**：投影层是 F4 里唯一有判断逻辑的地方，没装 hanlp 就测不了它，
等于把最关键的一段留到「以后有人装了再说」。

### 三个 provider 的可用性

```
provider      可用   token    UNK%   split  skip     与rule一致
rule           是     271    8.9%       0     0           —
hanlp          否   未安装 hanlp。中文模型「仅供研究与教学使用」；多语种 CC BY-NC-SA 4.0
ltp            否   未安装 ltp。LTP 的模型许可需自行确认（本仓未逐字核实，不做承诺）
```

未装的 provider **不报错退出**，而是标「不可用 + 原因 + 许可提示」——
灰度报告的价值恰在于「告诉你现在能用哪几个」。
许可提示按 provider 分别写：把 HanLP 的说明复制到 LTP 上，会让人以为 LTP 也受同一限制，
而那是没核实过的推测。

### 一个必须如实记的数字：跨域 UNK 46%

`annotate` stage 开启后跑真实生成产物：

```
provider rule   items 59   tokens 3155
pos: UNK 1464, w 313, n 286, u 222, q 186, p 160, m 156, v 139, d 99, c 86, r 34, a 10
```

**UNK 占 46.4%**，而同一个规则版在 gold 集上只有 1.5%。

先查是不是投影 bug —— 不是。投影正确传递了规则版自己的标签，
UNK 全部来自**词表没覆盖的字**：群、机器、茶水间、对齐、结。

所以这是**跨域覆盖不足**：
- gold 集是我挑的、词表覆盖的常见字句子 → 同域测试，1.5%
- 生成产物是职场段子域 → 跨域测试，46.4%

**这个 30 倍的差距就是 F4 存在的理由**：规则版作为 baseline 在域内可用，
换域就崩；要跨域只能接外部模型。

补词表能让这个数字好看，但那是针对输出调参 —— 换一批产物又崩。
所以保留 46.4%，把它当**跨域监控指标**用：规则版的 UNK 比例超过阈值，
就说明当前语料已经跑出词表覆盖范围，该切 provider 了。

## 十四、F5 完成：一致性闸门

### 两个新工具

| 工具 | 作用 | 依赖 |
|---|---|---|
| `tools/validate_document.py` | **只遍历 doc** 的四类断言校验器 | 无（可 `--text` 单条） |
| `tools/check_pipeline_contract.py` | 全链单测：产物 → doc → 校验 → gold 对齐 | 需要 `output/pipeline/archive` |

### 四类断言（`validate` 函数）

| 类 | 断言 |
|---|---|
| 层内 span 合法 | `0 <= start < end <= len(raw)` 且切出非空串 |
| 层间引用可解析 | **按层区分**：`L2.pos` 与 L1 单元一对一；`L2.chunk` 只要求边界落在 token 边界上 |
| 投影可逆 | 上面两条合起来保证「从 span 反查唯一 L1 单元」 |
| 必填字段 + 标签合法 | `raw` 非空、layer/provider/version 非空、`token.pos ∈ POS_TAGS` |

### 校验器自己先错了一次

第一版把 `L2.chunk` 也按「一对一对齐」检查，结果 **61 个文档全报错**。
chunk 本来就跨多个 token（`把册子` = 三个 token），一刀切必然误报。

改成按层区分后 61/61 自洽。**校验器的误报和漏报一样有害**：
误报会让人习惯性忽略它，漏报会让错误流到下游。

### 一致性闸门的反向验证（关键）

写了检查不等于检查有效。第一次的断言是：

```python
if document.raw != text:     # 永远是 False —— raw 就是传进去的 text
    gold_mismatch.append(...)
```

篡改 gold 后仍然 `rc=0`，才发现这是**一条永远不会失败的假检查**。

改成「gold 的 token 数必须等于 doc 的 token 数」之后：

```
篡改（text 多一个字符，pos 不变） → gold 对齐 15 条 / 1 问题 / 字段映射断裂 → rc=1
还原                              → 全链自洽 → rc=0
```

### 全链实测

```
provider rule   产物来源 products-20261205.jsonl
环节                    数量      问题  结果
产物 → doc              61       0  通过
gold 对齐               15       0  通过
POS 准确率            0.954       —  通过

全链自洽
```

### CI 加了两项

```yaml
- Document contract (span 可投影 / 层间对齐)
  run: python tools/validate_document.py --text "他把册子放在案上，翻到第三页。"
- Provider projection (假 provider，不依赖 hanlp)
  run: python tools/test_provider_projection.py
```

`check_pipeline_contract.py` **不进 CI**：它需要 `output/pipeline/archive` 里的产物，
而 `output/` 是 gitignore 的。要么在 CI 里先跑一遍 pipeline（需要模型、慢），
要么让它缺数据时静默跳过 —— 后者比不跑更糟。定位是「本地全链自检 + 改契约后手动跑」。

### 与元宝计划的差异（如实）

计划说「shape_check 改成纯校验器：只遍历 doc，不再自己读原始文件」。

我做的是**新增** `validate_document.py`，**没有拆** `shape_check`。理由：
`shape_check` 做的是形状分布统计（TV / 越界 / 失败率 / 连续标点），
它需要「语料分布」和「产物分布」两组数据 —— 那不是「遍历一个 doc」能做的。
把两者硬合成一个工具，会得到一个「既读语料又校验结构」的四不像。

分工是：`validate_document` 管**单个 doc 自洽**，`shape_check` 管**分布对不对**。
两个工具，两种失败含义，报错时能直接定位是哪类问题。

## 十五、域覆盖率：规则版到底在哪个域可用

`tools/coverage_report.py` 用**同一个** annotator 跑三组语料，只换数据：

| 组 | 文档 | token | UNK | 比例 |
|---|---|---|---|---|
| 正文语料（**目标域**） | 30 | 111,758 | 44,928 | **40.2%** |
| 生成产物（生产域） | 60 | 3,208 | 1,492 | **46.5%** |
| gold（评测域） | 15 | 131 | 2 | **1.5%** |

高频未覆盖字：

```
正文语料： quotation 来 行 位 要 事 么 名 今 签
生成产物： 理 回 糙 结 又 次 报 正 会 销 单 退
gold    ： 周 来
```

### 这张表推翻了什么

F3 报告的 `POS 0.954` 是**在 gold 上**测的。而 gold 是自挑的 15 句、
词表覆盖的常见字 —— **同域自测**。

真实目标域 40.2% 的字认不出。换句话说：

- 0.954 说明「规则版能拟合自挑的样本」
- 40.2% 说明「规则版不能覆盖要仿写的书」

两者不矛盾，但**只有后者决定能不能用**。

### 规则版的适用边界

| 场景 | 可用性 |
|---|---|
| 短句、常见字（gold 这类） | 可用 |
| 长篇小说正文 | **不可用**（40% 认不出） |
| 模型生成产物 | **不可用**（46.5%） |

### 不硬补词表的原因

40% 的缺口不是「再补 200 个字」能填的。中文常用字 3000+，
手补到 90% 覆盖要维护一本字典，而字典的维护成本与「接一个外部模型」相比没有优势 ——
后者还带词边界和句法。

所以这一层的定位明确为：**域内 baseline + 跨域报警器**，不是生产标注器。

### 落地成告警（`UNK_WARN = 0.2`）

`annotate` stage 现在会在 UNK 超过 20% 时明确报：

```
unk_rate 0.4621
warning UNK 占 46.2%（阈值 20%）：当前语料超出 rule 的词表覆盖，
        标签不可信。要么扩词表，要么换 provider。
```

**为什么必须报警而不是静默返回数字**：UNK 标签本身是合法的（契约 2 定义它是「未命中」），
但如果没人看比例，下游会把 46% 的 UNK 当成「模型做了 46% 的判断」。
阈值定 20% 而不是 40%，是让「域一换就报警」，而不是等到一半认不出才说。

