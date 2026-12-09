# paixu

两个能力，共用一条「内容」的思路：

1. **`paixu`** —— 按**拼音**给文本行排序：自动剥离行首编号与前导标点，输出原文（不带编号）。
2. **`paixu-textgen`** —— 内容库驱动的随机文案生成：模板 + 词库 + 权重 + 可选段，
   并能接上评审闭环、自动循环、粉碎机与成品库，构成一个可运转的「脚本自动机」。

> 一句话场景（排序）：把「3. 张三」「1、李四」「（2）王五」这种乱序名单，按 zhang / li / wang 排好，
> 且**不破坏原文** —— 排序只看清洗后的键，输出仍是原样那一行。
>
> 一句话场景（生成）：写 YAML 定义「谁 / 在哪 / 做什么 / 结果如何」，它按权重随机组合出文案；
> 不满意就标 `+`/`-`，权重会自动调整。

设计取舍见 `docs/`：文本生成为主 → [docs/textgen.md](docs/textgen.md)；
闭环与循环 → [docs/plans/2026-12-03-automaton-loop.md](docs/plans/2026-12-03-automaton-loop.md)；
待办的实测与调研 → [docs/plans/2026-12-03-todo-feasibility.md](docs/plans/2026-12-03-todo-feasibility.md)；
当前待办清单（按优先级）→ [docs/TODO.md](docs/TODO.md)；跨仓接口契约 → [docs/INTERFACES.md](docs/INTERFACES.md)；库存层（索引卡+仓储）→ [docs/INVENTORY.md](docs/INVENTORY.md)；猜想台账 → [docs/CONJECTURES.md](docs/CONJECTURES.md)；批量车卡 → [docs/CARDMILL.md](docs/CARDMILL.md)；大循环前半段 `tools/loop.py`；筛子链 → [docs/SIEVE.md](docs/SIEVE.md)；世界观五层覆盖 → [docs/WORLD_COVERAGE.md](docs/WORLD_COVERAGE.md)；L4/L5 套版与后台 → [docs/CARD_SCHEMAS.md](docs/CARD_SCHEMAS.md)；三仓架构与试点结论 → [docs/ARCH_REVIEW.md](docs/ARCH_REVIEW.md)；自动评审 → [docs/AUTO_REVIEW.md](docs/AUTO_REVIEW.md)；无人值守 → [docs/UNATTENDED.md](docs/UNATTENDED.md)；GGUF/自研 AI 增强实验 → [docs/PEASY_ENHANCE.md](docs/PEASY_ENHANCE.md)；Tokenizer 吸收 → [docs/TOKENIZER_ABSORPTION.md](docs/TOKENIZER_ABSORPTION.md)；统一坐标 → [docs/UNIFIED_SPANS.md](docs/UNIFIED_SPANS.md)；第二实现 → [docs/SECOND_IMPLEMENTATION.md](docs/SECOND_IMPLEMENTATION.md)；三合一 Cordis 栈 → [stack/README.md](stack/README.md)。

## 安装

```bash
pip install pypinyin          # 必需（拼音转换）
pip install -e .              # 开发安装；或 pip install . 正常安装
pip install -e ".[textgen]"   # 想用随机文案生成器时（多一个 PyYAML）
```

需要 Python ≥ 3.9。装好后有 `paixu` 命令（以及可选的 `paixu-textgen`）；
不装也能用 `python -m paixu` / `python -m paixu.textgen`。

### Python 3.13 上的两个坑（2026-12-09 实测）

跑 `pytest tests -q` 时踩到两个**环境**问题（不是代码问题，但会让测试全挂）：

| 症状 | 根因 | 修法 |
|---|---|---|
| `ModuleNotFoundError: No module named 'typing.io'` | 测试间接引入 `omegaconf` → `antlr4-python3-runtime 4.7.2`，而 4.7.2 的 `Lexer.py` 有 `from typing.io import TextIO`；Python 3.13 移除了 `typing.io` | 升到 **4.9.3**（`omegaconf 2.3.1` 要求 `==4.9.*`，4.7.2 本来就是装错了）。注意 `latex2sympy2` 声明要 4.7.2，实测在 4.9.3 下仍可用，只多一条版本警告 |
| `test_cli` 断言失败：期望 `['2. 李四', '1. 张三']`，实得 `['1. 张三', '2. 李四']` | 缺 `pypinyin` → 排序降级为 Unicode 码位序（张 U+5F20 < 李 U+674E） | `pip install "pypinyin>=0.50"`（它在 `dependencies` 里，是**必装**） |

补齐后：**118 passed**（Python 3.13 + antlr4 4.9.3 + pypinyin 0.55 + PyYAML 6.0.3）。

> 同一台机器上还有 `hydra-core` / `modelscope` 依赖 omegaconf，所以 antlr4 的版本不能随手降回 4.7.2。

## 一、排序（`paixu`）

```bash
paixu examples/names.txt                 # 打到标准输出
paixu names.txt -o sorted.txt            # 写文件
paixu names.txt --format json            # 机器可读（也支持 csv / ndjson）
cat names.txt | paixu                    # 管道
cd 某个目录 && paixu                     # 交互式：读 ./input/*.txt，写 ./output/同名文件
```

| `--format` | 说明 |
|---|---|
| `text`（默认） | 每行一条排序后的原文 |
| `json` | `{"ok":true,"items":[{"text","source","source_line","key"}...]}` |
| `ndjson` | 每行一个 JSON 对象，适合流式处理 |
| `csv` | 含表头的 CSV（`text,source,source_line,key`） |

常用开关：`-r` 逆序 ｜ `--first-letter` 按拼音首字母 ｜ `--no-pinyin` 按原字符 ｜
`--keep-numbers` / `--keep-punctuation` 保留编号与标点 ｜ `--dedupe` 按排序键去重 ｜
`-e/--encoding` 指定编码 ｜ `-q` 只输出结果。

### 排序的已知边界

- **没装 pypinyin 时不报错，而是按 Unicode 码位排序**（中文会变成乱序）。要强制失败用
  `--require-pinyin`。这条是刻意设计：让「只是排英文」的用户不必装中文依赖。
- 排序是**稳定**的：键相同时保持输入顺序。
- 行首编号识别覆盖 `1.` `2、` `(3)` `4：` `[5]` `一、` `（二）` `A)` `b.`；
  分隔符后紧跟数字（如 `1.5 倍`）不编号。
- **保留编号时前导标点剥不动**：`--keep-numbers` 下 `1. 《张三》` 的排序键仍是
  `1. 《张三》`（`lstrip` 只吃行首，标点在被保留的编号后面）。要两者都剥就别加这个开关。
- `input/`、`output/` 是运行期工作区，已在 `.gitignore` 里 —— 那是用户文本，不是仓库资产。
- `import paixu` 不会连带导入 `paixu.textgen`：没装 PyYAML 时排序一切照旧。

## 二、生成（`paixu-textgen`）

### 最小示例

```bash
mkdir -p input && printf '3. 打工人\n1. 鸽鸽\n' > input/主角.txt
paixu                              # input/*.txt -> output/*.txt（剥编号、拼音序、去重）
paixu-textgen -n 5                 # output/ 自动并入词库，出 5 条
paixu-textgen --list               # 认到了哪些槽位/模板/tag
```

一个 `.txt` = 一个槽位，一行 = 一个词条，**行首编号就是权重**。

### 内容包结构

```
content/base/
├── pack.yaml              # id / version / locale / schema / priority
├── templates/*.yaml       # 句式骨架
├── lexicons/*.yaml        # 词库（一个文件 = 一个槽位）
├── modifiers/*.yaml       # 修饰器（如给「动作」加「照例」前缀）
└── prompts/*.yaml         # 润色提示词（--polish 用，也是内容）
```

多包按 `priority` 合并：词条追加、同 ID 模板覆盖。`content/user/` 是默认的用户覆盖层。

### 模板语法

| 写法 | 含义 |
|---|---|
| `{主角}` | 槽位占位符 |
| `$主角` / `${主角}` | 词条级引用：复用同句已抽到的值（同句主体一致） |
| `[甲\|乙\|丙]` | 内联可选段：随机选一项；**空项** `[{收尾}\|]` 表示可以没有 |
| `requires: {场景: place}` | 搭配约束：只允许带该标签的词条（挡住「坐在需求变更群」） |
| `excludes: [pigeon]` | 词条级互斥：抽中后本句不再出带该标签的词条 |

模板设计的三条依据（详见 docs）：**1–3 句、第二句开始反转**；**铺垫七成、反转三成**；
**长度要分档**（短句给冲击、长句铺陈）。现有 14 条骨架分短/中/长三档。

### 命令速查

| 命令 | 作用 |
|---|---|
| `paixu-textgen -n 20 --seed 7` | 生成 20 条（可复现） |
| `--tag meme` / `--with place` | 模板级 / 词条级标签过滤 |
| `--unique` | 去重（组合空间不足会说明少给了几条） |
| `--preview` | 每个模板出一条样句，肉眼查配平 |
| `--format json` | 带 `template` / `skeleton` / `slots`，可查「这句怎么来的」 |
| `--stats` | 观测 vs 期望、骨架种类、长度 σ、耗时、组合空间上界 |
| `--ban FILE` | 禁词双闸（内容里命中即失败 / 生成时丢弃） |
| `--watch` | 改内容即时重渲染（轮询，不引入 watchdog） |
| `--snapshot FILE` / `--diff FILE` | 内容快照与对比（报组合空间升降） |
| `--ab A=dir --ab B=dir -n 100` | A/B 对照（去重率 / distinct-2 / 模板熵） |
| `--review FILE` / `--apply FILE` | 评审闭环：标 `+`/`-`，折算权重写覆盖表 |
| `--archive [DIR]` | 成品库：一行一条 jsonl，可被 `--grind` 当原料 |
| `--grind PATH` | 粉碎机：把正文切碎成词条写入 `--feed` 库存 |
| `--seed-from PATH` | 种子导入：把整句写进 `{种子}` 槽位（6–40 字，保留语序） |
| `--watch --grind SRC` | 素材变了先增量粉碎、再重渲染（只处理改过的文件） |
| `--rebuild-grind` | 忽略增量状态表全量重切一次（配合上一条） |
| `--archive-maintain [DIR] --older-than 30` | 成品库月归档：日档压成 `.jsonl.gz`，校验通过才删；不加 `--force` 只演练 |
| `--export-dataset DIR` | 导出训练集：`dataset.jsonl` + `train/dev/test.txt` + `class.txt`（按标签分层） |
| `--export-dataset DIR --human-from PATH` | 人机对比集：human/machine 1:1 配长，按文件/模板分组切分 |
| `--eval-contrast DIR` | 对比集自检：5 折分组交叉验证 + 长度分层 + 「靠哪些 2-gram 认出来的」 |
| `--style-check DIR [--style-calibrate]` | 按 write 文风卡逐条算约束满足率（句长/逗号/破折号） |
| `--write-scan ROOT [--write-out DIR]` | 扫 write 三类资产：零件库→parts.jsonl、润色包→style-profile.yaml |
| `--rerank markov --rerank-corpus PATH` | 本地语言模型重排候选（peasy-ai，零 token） |
| `--train DIR --model-out PATH` | 训练判别器（peasy-ai MLP），存模型 + 模型卡（含 5 折 CV） |
| `--predict PATH` / `--select PATH` | 推理打分 / 按边际不确定性挑人审样本 |
| `--absorb DIR --labels FILE` | 人审标签并回数据集（只写 train） |
| `--fingerprint-build NAME --fingerprint-from PATH` | 建风格指纹（只存统计量，不存原文） |
| `--fingerprint-compare PATH --fingerprint ID` | 一段语料与指纹的加权距离 + 最大偏差 |
| `--review-status DIR --ledger FILE` | 成品 vs 评审台账对账：已评审 / 未评审 |
| `--select-style PATH --fingerprint ID -n N` | 按指纹句长直方图选子集，令整组分布靠近目标 |
| `--pipeline DIR --model PATH` | 对账 → 挑未评审里最不确定的 N 条 → 评审队列 |
| `--cycle N --feed DIR` | 自动循环：生成 → 切碎 → 回灌 → 再生成 |
| `--target N` / `--saturation-*` | 压力开关：库存够了停 / 新增枯竭停 |
| `--polish` | 本地模型润色（AI 不可用自动退回脚本输出，退出码仍 0） |

### 三条设计纪律

1. **脚本第一，AI 只做降级**：不带 `--polish` 时连 `paixu.textgen.llm` 都不导入；
   AI 不可用就退回脚本结果并提示，退出码照旧 0。只有 `--polish-strict` 才允许失败。
2. **内容即数据**：词库、模板、修饰器、提示词全是 YAML；改文案不用改代码。
   `--validate` 在启动时拦下占位符缺失、引用成环、可选段不配对、excludes 标签不存在。
3. **可观测优先于自动**：分布、骨架、组合空间、耗时都能看；循环有两个停止条件
   （库存够了 / 新增枯竭），**不注入外部素材的循环就是彭罗斯阶梯** —— 看着在爬，高度没变。

### 种子导入（`--seed-from`）

write → paixu 的句子级接缝。和 `--grind` 是两档粒度：

| | `--grind` | `--seed-from` |
|---|---|---|
| 切法 | 句内再切，3–16 字碎片 | 只按句末断，6–40 字整句 |
| 产物 | 可填任何槽位的词 | 保留语序与语气的句子 |
| 用途 | 提高熵、制造意外 | 保留人的「声音」，让模板在句外做转折 |

```bash
paixu-textgen --seed-from ../write/廓者未名夜 --feed output/auto
paixu-textgen --content packs/seed --no-builtin -n 10 --output-dir output/auto
```

`packs/seed` 的模板 `{种子}[——|，]{转折}`：前半句是人写的，后半句是机器的 ——
这就是「种子放大器」的最小形态。编号（`3.`）、模板残留、过短过长会自动挡掉，
重复导入同一批素材只新增 0 条。

### 训练集导出（`--export-dataset`）

给 peasy-ai 的分类器 / TextCNN 用的接缝。一条样本长这样：

```json
{"id":"px-9526d0137394","text":"…","label":"rhetoric","tags":["rhetoric","short"],
 "source":"paixu-textgen 1.4.0","template":"tpl.rhetoric.003","skeleton":"…",
 "seed":7,"fingerprint":"af9210f56779","chars":27}
```

- **label 默认取模板 ID 中段**（`tpl.workplace.001` → `workplace`）：模板 tags 是 `set`，
  顺序不稳定，用「第一个标签」当类别，换个解释器就可能换类别。
- **`id` 是正文 sha1 前 12 位**：同一句话跨批次同 id，评审与 JOIN 都能对账。
- **按标签分层切分**（默认 0.8/0.1/0.1）：≥3 条的类保证 dev/test 各有一条，
  否则验证集里没有这个类，等于没测。
- 同时产出 `text<TAB>label_id` 三件套 + `class.txt`，
  `Chinese-Text-Classification-Pytorch` 可以直接训，不用再写转换脚本。

> 诚实边界：按模板分组得到的是**结构标签**，模型很可能学到模板指纹。
> 它验证的是「管线通不通」，不是「模型懂不懂文案」；质量标签要等 write 的审校结果接进来。

### 人机对比集（`--human-from`）

给「AI 味」一个可复现的数：这句话是人写的，还是模板拼的。

```bash
paixu-textgen -n 1500 --seed 7 --unique --export-dataset data/contrast \
  --human-from ../write/廓者未名夜
paixu-textgen --eval-contrast data/contrast
```

- 人写按**文件**、机器按**模板**分组，同组不跨集、不跨折 —— 否则是背答案；
- 按长度桶**严格配长**，配不上就丢，不退到最近桶 —— 退桶就等于让模型靠长度作弊；
- 用 `--eval-contrast` 自检（5 折**分组**交叉验证，纯标准库）：

```
线性基线 96.9%（每折 94–100%）｜ MLP 95.0%（每折 91–98%）
长度分层：短句 92–93%，40 字以上 100%
最像机器的 2-gram：结果、不拼、鸽鸽、吗？、了。
```

单次切分曾给出 98.1%——换一条模板落进 dev 就跳到 100%。
**所以指标必须用分组交叉验证**：十几个模板组，单次切分的方差大到不能当回归基线。

这个数不是「模型很准」的喜报，是**模板指纹有多好认**的体检报告。
以后改内容、改模板，就看它降不降。边界：短文本检测本身不稳（调研：200 字以下噪声大），
只比同长度档内的相对变化，不拿单条结论说事。

### 文风规范自检（`--style-check`）

write 不只是素材库：它的《文风卡》把「合格中文」写成了数 —— 平均句长 14–20、
短句占比 ≥50%、单句逗号 ≤1、破折号 ≤1 次/千字。`--style-check` 按这份规范逐条算：

```bash
paixu-textgen --style-check data/contrast                    # 套文风卡原始区间
paixu-textgen --style-check data/contrast --style-calibrate  # 按本书 human 样本校准
```

实测（`廓者未名夜` vs 生成，各 800+ 句）：

| 指标 | human | machine | 文风卡 |
|---|---|---|---|
| 平均句长 | 38.3 | 18.8 | 14–20 |
| 短句占比(≤15) | 9% | 58% | ≥50% |
| 破折号/百字 | 0.08 | 0.39 | ≤0.10 |
| 约束满足率 | 17% | 50% | — |

两个结论：

1. **文风卡的区间是样本值，不是通用标准** —— 套到这本书，human 自己也只过 1/6。
   所以必须按本书校准（文风卡 §1.6.1 原话就是「用本书试稿实测覆盖」）。
2. **校准后 machine 只过 4/6**：句子比本书碎得多、破折号密度是 human 的约 5 倍。
   这比「98% 可判别」具体：下一刀该砍破折号与碎片化节奏，而不是继续加词。

口径：这是**规范判定**，不是模型判定；它回答「合不合这本书的规矩」，
不回答「写得好不好」——后者仍然只能靠人审。

### write 资产扫描（`--write-scan`）

write 有三类可复用资产，不止正文：

| 资产 | 形态 | 机器用法 |
|---|---|---|
| **模板包** | 24 份立项/大纲/文风卡/节拍表/润色工程 | 阈值与流程（文风卡已接进 `--style-check`） |
| **零件库** | 29 张世界机制卡（Markdown 两列表） | **故事块**：压力 + 触发条件 + 世界状态影响 |
| **润色包** | `config.base.json` + profiles + 工具 | 书级 style / quality / deslop 阈值 |

```bash
paixu-textgen --write-scan ../write --write-out output/write-assets
# → parts.jsonl（29 条结构化零件）/ style-profile.yaml / manifest.json
```

实测（2026-12-04）：29 张卡，硬门（压力机制 / 行程激活差异）**0 缺失**；
类型分布 制度 5 / 机制 7 / 地理 3 / 历史 3 / 经济 4 / 信息 2 / 接口 2 / 技艺 3；
模板包 24 份；润色包 1 个 profile，可映射 5 条约束。

零件卡为什么值得解析：它正好是 Emily Short 说的**故事块**——
一段内容（卡片）、一组决定它何时触发的先决条件（压力机制）、
播放后对世界状态的影响（`rule` 的 REQ/EFF/Δ/ELSE），外加 `可咬合零件` 当接口。
这不是「设定摘抄」，是能组装的叙事单元。

一个提醒：润色包的阈值是**书级**的（来自《凡人登天路漫漫》）。
拿去评《廓者未名夜》，human 与 machine 都是 80%，且同时卡在
「短句 ≤8 占比 ≥8%」——这不是文本问题，是 profile 与语料不匹配。
跨书先 `--style-calibrate`，别拿别人的及格线量自己的稿。

### 本地重排（`--rerank`）：peasy-ai 能替代 LLM 吗

分三条路，只有一条成立：

| 用法 | 结论 | 依据 |
|---|---|---|
| 让 peasy-ai 改写（替代 `--polish`） | **不行** | 它没有指令跟随；AICore 走匹配器，润色 prompt 只会得到规则回复 |
| 让 peasy-ai 当打分器 / 筛选器 | **可以** | 3-gram 在 419 句人写上训练：留出人写 **-4.29** vs 机器 **-7.10** 分/字，**AUC 0.973** |
| 用打分直接挑「更像人」 | **不够** | 重排后长度 39.8→46.8、破折号 0.39→0.68；可判别率 96.9→95.9，CSR 仍 67% |

```bash
paixu-textgen -n 1500 --unique --rerank markov --rerank-corpus ../write/廓者未名夜
# 重排: 4500 候选 → 1500 条，均分 -7.05 → -6.43
```

结论：peasy-ai 能替掉「判断」那一段，替不掉「改写」那一段。而且**似然不是好目标**——
它偏好语料里见过的长句与破折号，恰好加重了机器的毛病。下一步把目标从「像语料」
改成「守规范」：先按 style 约束过滤，再按似然排序。

### 训练闭环（`--train / --predict / --select / --absorb`）

write → paixu → peasy-ai → write，四段各有命令：

```text
write 正文/设定 ──┐
                  ├─→ --export-dataset ──→ data/contrast
paixu 生成 ───────┘                          │
                                             ├─→ --train → models/*.json + 模型卡
                                             │        │
write 审校 ←── review-queue.jsonl ←── --select ←───────┘
     │                                                 │
     └──── --absorb（text/label）──→ 数据集 ──→ 重训 ───┘
```

```bash
paixu-textgen --train data/contrast --model-out models/contrast.json
paixu-textgen --predict out.txt --model models/contrast.json > scores.jsonl
paixu-textgen --select data/contrast --model models/contrast.json \
  --select-n 30 --predict-out review-queue.jsonl
paixu-textgen --absorb data/contrast --labels reviewed.jsonl   # 人审后回填
```

实测（1290 训练 / 158 验证，2 类，含 5 折）：

| 指标 | 值 |
|---|---|
| 单次 dev | 0.994（不可信：十几个模板组，方差大） |
| **5 折分组 CV** | **0.958** |
| 相对多数类 | +0.475 |
| 训练耗时 | 5.4 s（含 5 折） |

三个后端（同一套数据、模型卡、predict/select/absorb）：

| 后端 | 依赖 | CV | 特点 |
|---|---|---|---|
| `linear` | 无 | 0.969 | 字符 2-gram 词袋，零依赖 |
| `mlp` | numpy + peasy-ai | 0.958 | 哈希 n-gram + 三层感知机 |
| **`textcnn`** | numpy | **0.98** | 字符 embedding + 卷积(h=2,3) + max-pool，纯 numpy 前向/反传 |

三条纪律（来自数据飞轮 / 主动学习调研）：

- **不拿全部生产数据训练**：只收人审过的样本；`--absorb` 只写 train，不碰 dev/test。
- **主动学习挑边界**：`--select` 按 top1−top2 边际排序，人只看最不确定的 N 条。
- **模型卡必带 CV**：单次 dev 会被「哪条模板落进 dev」骗。

可选依赖：`peasy-ai` + `numpy`。缺失时 `--train` 明确报错，其它命令不受影响。

### 风格指纹库（`--fingerprint-*`）

把「像谁写的」变成一组可比较的统计量：句长均值/中位/CV、短句与长句占比、
标点密度、字种多样性、虚词频率、对话占比。**只存数字，不存原文。**

```bash
paixu-textgen --fingerprint-build kuozhe --fingerprint-from ../write/廓者未名夜
paixu-textgen --fingerprint-list
paixu-textgen --fingerprint-compare out.txt --fingerprint kuozhe
```

实测（两本书，同一套口径）：

| 指纹 | 句数 | 平均句长 | CV | 短句 | 长句 | 逗号/千字 | 破折号/千字 |
|---|---|---|---|---|---|---|---|
| 廓者未名夜 | 9,248 | 38.2 | 0.93 | 26% | 40% | 22.9 | 2.54 |
| 创造主们的战争 | 26,631 | 19.3 | 0.93 | 54% | 13% | 38.3 | 3.53 |

对比（加权相对距离，0 = 同分布）：

| 对象 | 距离 | 最大偏差 |
|---|---|---|
| 生成文本 vs 廓者 | **0.484** | 短句 56% vs 26%；破折号 5.25 vs 2.54/千字；虚词 133 vs 78 |
| 另一本人写 vs 廓者 | 0.405 | 短句 54% vs 26%；逗号 38.3 vs 22.9；长句 13% vs 40% |

机器比另一本人写离目标更远 —— 说明指纹确实抓到了「分布差异」，不是随机数。

**版权**：指纹只存统计量，YAML 里没有可还原的文本；名家语料需自备并确认版权
（中国：作者去世满 50 年进入公有领域）。仓库不附带任何受版权保护的正文。

**指纹库**：`fingerprints/` 已有 **8 个**公有领域指纹 —— 古籍 5 个（论语/孟子/周易/红楼梦/唐文续拾，来自 `guji` 的 `kanseki` 库）+ 现代作家 3 个（鲁迅/老舍/朱自清，经 `guji` 的 manifest→pull→library 正规管线拉取）。只存统计量。
见 [fingerprints/README.md](fingerprints/README.md)。

**用法边界**：指纹适合比较**完整语料**；不要拿「按长度配对过的子集」去比 ——
配对本身把分布改平了，human 也会显得不像自己。约束可直接喂
`--style-check --style-profile <指纹>.yaml`，但要拿全集验证。

### 评审对账（`--review-status`）

成品、评审、台账用同一个 id 对齐（正文 sha1 前 12 位，`px-…`）：

```bash
paixu-textgen -n 50 --review review.md
paixu-textgen --apply review.md --ledger output/reviews/ledger.jsonl
paixu-textgen --review-status output/archive --ledger output/reviews/ledger.jsonl
```

```
评审台账: output/reviews/ledger.jsonl
  成品 5 条（按 id 去重）/ 已评审 2（40.0%）/ 未评审 3
```

- 评审文件每句带 `id=px-…`，`--apply` 只追加台账、不改历史；
- 台账里同 id 多次评审都留痕，方便追「这句话被改过几次」；
- 覆盖率 <20% 会提示先攒评审 —— 权重自动调整要样本，不靠感觉。

### 指纹选样（`--select-style`）

逐句打分噪声太大（单句的字种/虚词率几乎不可用），所以按**组级分布**选：
读目标指纹的句长直方图，用最大余数法分配名额，再在每个桶里随机取。

```bash
paixu-textgen --select-style out.txt --fingerprint kuozhe -n 300 --select-out sel.jsonl
# 指纹选样: 1679 → 300 条，分布距离 0.435 → 0.380
```

同一套逻辑接进了 `--rerank fingerprint`：生成 K 倍候选后按指纹选 N 条，
不再用「似然」当唯一目标。

### 闭环编排（`--pipeline`）

```bash
paixu-textgen --pipeline output/archive --model models/latest.json \
  --ledger output/reviews/ledger.jsonl --review-out output/reviews/queue.jsonl
```

```
评审台账: ... 成品 5 条 / 已评审 2（40.0%）/ 未评审 3
评审队列: ...（3 条，按不确定性降序）
下一步: 标完 +/- 跑 --apply，再 --absorb 与 --train --promote
```

只做「对账 + 挑样 + 队列」；训练与覆盖模型仍由人拍板 —— 数据飞轮的手动 promotion 不能省。

## 架构与扩展点（为将来留的口子）

| 契约 | 内容 | 换实现时不动什么 |
|---|---|---|
| 模型后端 | `fit / predict / save / load` 四件套 | 数据格式、模型卡、晋级、predict/select/absorb |
| 标签层 | `tags`（规则，永远有）→ `model_tags[{label, confidence, accepted}]` → `tag_status` | 业务只读 `tags`；模型可整层替换/降级 |
| 指纹 | YAML 只存统计量，新增作者 = 新增文件 | 选样/比较/重排代码 |
| 评审 | `px-…` id + 只追加台账 | 成品库、评审文件格式 |
| 训练闭环 | 导出 → 训练 → 推理 → 挑样 → 人审回填 | 各段可单独跑，也可 `--pipeline` 串 |

延期项集中在 [docs/TODO.md](docs/TODO.md)「v2」：似然加权、模型标签启用门槛、无人值守调度。

## 冒烟测试

```bash
python tools/smoke.py
```

10 步全走 CLI：生成 → 导出 → 训练(textcnn) → 推理 → 挑样 → 回填 → 指纹 → 选样 →
评审台账 → 闭环队列。约 5 s，退出码非 0 即失败。

浸泡（每 5 分钟一轮，跑满 N 小时，结束时出通过率/耗时汇总）：

```bash
python tools/soak.py --hours 3 --interval 300
```

## 现状（v1.24.0）

| 项 | 数字 |
|---|---|
| 模板 | 14 条（可选段展开后骨架池 82 种） |
| 槽位 | 5 个（主角 10 / 场景 16 / 动作 15 / 转折 15 / 收尾 10） |
| 组合空间上界 | 约 3,694 万 |
| 300 条实测 | 骨架 66 种 ｜ 长度 15–97 ｜ σ 16.1 ｜ distinct-2 0.079 ｜ 去重率 1.0 |
| 加载耗时 | 46 ms（词条 58 条，100 ms 以下不做缓存） |
| 测试 | 406 |
| 文档能力对应 | 《脚本自动机》§八 十项能力全部落地 |

## 待完成

按「会不会先咬人」排序，不按工作量。每项的实测数据与调研依据见
[docs/plans/2026-12-03-todo-feasibility.md](docs/plans/2026-12-03-todo-feasibility.md)。

### 已完成（v1.3 – v1.23）

| 事项 | 做法 | 验收 |
|---|---|---|
| **成品库清理** | 日档按**月**合并成 `.jsonl.gz`：临时文件 → 解压重读 → 行数 + sha256 双校验 → 原子替换 → 才删原件。删除流水写 `maintenance-log.jsonl` | 默认演练不改文件；校验失败原件全留；重跑幂等 |
| **素材注入自动化** | `--watch --grind SRC`：状态表按 `(size, mtime_ns, sha256)` 判断，只读变了的文件；碎片库存从监听范围排除，避免自激 | 第二次运行读 0 字、新增 0 条；touch 不触发；删源不删词 |
| **种子导入** | `--seed-from PATH`：6–40 字整句进 `{种子}` 槽位；剥编号、挡网页残渣/未配对括号、排除词库自身、只增不减 | 重复导入新增 0 条；`packs/seed --no-builtin` 可直接生成 |
| **人机对比集** | `--export-dataset --human-from`：human/machine 1:1 严格配长；按文件/模板分组切分 | 5 折分组 CV：线性 96.9% / MLP 95.0%；短句 92–93%，长句 100% |
| **词条扩充** | 主角/收尾各 6→10（均匀分布下限 16.7%，光调权重压不下去） | 组合空间 1,707 万 → 3,694 万 |
| **模板病句修正** | 拆 `tpl.workplace.001`（「还在」单列并 `requires: place`），`rhetoric.001/006/007` 同步加约束 | 3000 条实测「时间场景 + 地点动词」从 7.8% → **0** |
| **风格指纹库** | `--fingerprint-build/list/compare`：句长/标点/字种/虚词/对话的分布指纹，只存统计量 | 生成 vs 廓者 0.484，另一本人写 vs 廓者 0.405；最大偏差短句与破折号 |
| **指纹库** | `fingerprints/`：8 个公有领域指纹（古籍 5 + 现代 3） | 鲁迅 2,201 句 / 23.8；老舍 5,990 / 22.1；朱自清 1,916 / 19.9 |
| **指纹选样** | `--select-style`：句长直方图配额 + 最大余数；`--rerank fingerprint` 同源 | 1679→300，距离 0.435→0.380 |
| **闭环编排** | `--pipeline`：对账 → 未评审挑样 → 队列；训练人工 | 5 成品/2 已评审 → 队列 3 条 |
| **无人值守** | `tools/unattended.py`：索引→生成→自动评审→ledger/park | 20 条：0 收/20 拒/0 挂，零人工、exit 0 |
| **自动评审** | `tools/auto_review.py`：规则硬门 + 置信度 + park | 机器稿 10/10 自动拒；人写 4 收 /1 拒 /1 挂 |
| **L4/L5 流水线** | 生活卡/接口卡套版 + 拉料/拆解双后台（2h） | 首轮 133 张：pass 10 / review 123 |
| **五层覆盖** | `tools/world_map.py`：按底层/空间/社会/生活/接口量缺口 | write 29 卡：L4=0、L5=0；子字段缺时间尺度/信息传播 |
| **筛子链** | 套版→筛子→硬门→分流：`tools/sieve.py` | 915 张：pass 879 / review 35 / reject 1 |
| **大循环** | `tools/loop.py`：write 索引 → 资产 → 生成 → 文风自检 → 评审队列 | 40 ms 读索引；1.2 s 跑完前半段 |
| **批量车卡** | `tools/open5e_cards.py`：SRD 5.1（CC-BY-4.0）→ 915 张 TagItem | 35 s / 4 类 CV 0.985 / 0 空文本 |
| **库存层** | TagItem 升 schema 2：SKU/储位/批次/状态/引用热度/ABC | 29 卡：A 类 10、孤儿 1；`WB-INST-0001` 被引 19 次 |
| **write 标签系统** | `tools/write_tags.py`：模板/零件/润色统一索引 115 条；规则→模型→门控三层 | 规则标签可用；模型 CV 0.276 → 29 张 `degraded`（预测留档，不采信） |
| **评审对账** | 成品/评审/台账共用 `px-…` id；`--review-status` 统计覆盖率 | 实测 5 条成品 / 2 条已评审（40%）；台账只追加 |
| **训练后端抽象** | `--train-backend {mlp,linear,textcnn}`：数据/模型卡/predict/select/absorb 全不变 | linear 0.969 / MLP 0.958 / TextCNN **0.98** |
| **模型卡与晋级** | 逐类 P/R/F1 + 混淆矩阵 + macro F1 + 数据指纹；`--promote` 按 CV 决定是否覆盖 latest | 0.916 晋级、0.808 被拒；差模型只留候选 |
| **训练闭环** | `--train / --predict / --select / --absorb`：训练（含 5 折 CV）→ 推理 → 挑不确定样本 → 人审回填 | 2 类实测 CV 0.958；吸收去重；只写 train 不污染验证集 |
| **本地重排** | `--rerank markov`：生成 K 倍候选，peasy-ai 3-gram 打分留 N 条，零 token | 打分 AUC 0.973；但直接按似然挑，可判别率只从 96.9→95.9，破折号反而 0.39→0.68 |
| **write 资产扫描** | `--write-scan`：零件卡解析成 storylet 记录，润色包阈值映射成 style profile | 29 张卡硬门 0 缺失；24 份模板包；1 个润色 profile→5 条约束 |
| **文风规范自检** | `--style-check`：读 write 文风卡（6 条单句可判约束），可按本书 human 校准 | 原始区间 human 只过 17%；校准后 machine 67%，破折号密度 4.9× |
| **对比集自检** | `--eval-contrast DIR`：字符 2-gram 逻辑回归，5 折分组 CV，纯标准库 | 同 seed 逐位可复现；打出「最像机器/最像人」的 2-gram |
| **训练集导出** | `--export-dataset DIR`：`dataset.jsonl`（text/label/tags/source + id/模板/seed）+ `text<TAB>label_id` 三件套与 `class.txt`；标签按模板 ID 分组，切分按标签分层 | 200 条实测：三标签 106/71/23，train/dev/test 162/19/19；类别 4.6× 不平衡会被点名 |

### 还没做

| # | 事项 | 为什么还没做 | 触发条件 / 优先级 |
|---|---|---|---|
| 3 | **评审闭环自动触发** | 缺的不是定时器，是「评审记录 ↔ 成品」的对账 ID：同 seed 会重复出同一句，按文本对账会悄悄失真 | 先给成品库加 `id`、评审文件带 id 回写；成品库每周 ≥200 条再谈提醒。**P2** |
| 4 | **无人值守循环** | 不写常驻进程：Windows 上守护进程会被安全软件静默杀掉，计划任务有错过补跑/失败重试/结果码 | 用 `schtasks` 注册 `--cycle 3 --target 300`，日志按月清。示例见可行性文档 §4。**P2** |
| 6 | **语义级查重** | 300 条 4.4 万对里，2-gram 相似度 ≥0.8 只有 2 对（0.004%），且都是「同骨架换主角」的正常变体；按 0.8 去重会杀掉它们 | 成品库 > 2000 条再做字符 2-gram（0.85）；上万条换 MinHash + LSH，阈值必须在本语料上标定。**P2** |
| 8 | **覆盖率持久统计** | 「没出现」≠「不可达」：300 条只覆盖 65/196 种骨架，低频骨架本来就不该出现；口径没定就补内容会补错方向 | 与槽位覆盖率一起做，记录累计样本量，样本 < 1000 不下结论。**P3** |
| 9 | **多语言内容包** | `locale` 只是按语言过滤包，不是多语言模板语法：英文要处理冠词/单复数/时态，中文可选段直译过去是错的 | 有真实外语读者再做，且做「独立包 + 独立模板」，不做一套模板多语言。**P3** |
| 10 | **加载缓存** | 实测 46 ms，离 100 ms 触发线还差一半；加载慢是因为渲染太快，缓存收益小于维护成本 | 加载 > 100 ms 或词条 > 5000 时，缓存 YAML 解析后的纯 dict（别 pickle 整个 Pack）。**P3** |

## 退出码

| 码 | 含义 |
|---|---|
| `0` | 成功（含 AI 降级、饱和提前停） |
| `1` | 运行时错误（文件读不了、编码不匹配、内容校验失败；JSON 格式下仍输出 `ok:false`） |
| `2` | 用法错误（参数非法、`--require-pinyin` 但没装 pypinyin） |

## 开发

```bash
python -m venv .venv && .venv/Scripts/python -m pip install -e ".[dev]"   # Windows
.venv/bin/python -m pip install -e ".[dev]"                              # POSIX
python -m pytest -q
```

## 许可

MIT-0（MIT No Attribution），全文见 [LICENSE](LICENSE)。可自由使用、修改、再分发，无需署名。

借鉴来源与许可均已在文档内记账：Tracery（语法思路，未引代码）、数英网与文案怪谈（句式统计口径）、
Nature 2024 模型坍塌与 saturating-gating（循环纪律）。详见 `docs/`。
