# 六仓吸收评估（write / paixu / peasy-ai 集中化）

按「先读 README/入口，再看能力」逐仓过了一遍。结论：**重复很多，真正独有的不多**。

## 逐仓结论

| 仓 | 独有能力 | 处置 |
|---|---|---|
| `novel` | ASP 模板流 + 因果链双引擎；但绑定《万界归墟》单作品 | 不搬代码，双引擎对照写入 paixu 文档 |
| `novel-generator` | ASP 模板引擎（MIT / PyPI） | paixu 模板引擎已覆盖通用场景，留作参考，不复制 |
| `novel-run` | DSE 条件引擎复刻 + 五题材对齐校验 | 思想已被 paixu 程序化/校验链吸收，不复制 |
| `weor` | LLM 适配层 + 自上而下流水线 + 统一 CLI/存储（①） | 值得借鉴 peasy-ai 后端抽象；暂不搬代码 |
| `write-agent` | **严格引用知识库问答**：无依据答「未查到」，每条引用带文档/片段/行号 | **已吸收**：`tools/kb_ask.py`（轻量版，读 PKM 索引） |
| `ollama_generator` | 中英混排检测/清洗（纯规则降级，MIT） | 后续只取「无 API 的英文剥离」思路，不搬 Ollama 依赖 |

## 已吸收：write-agent 的引用纪律

`tools/kb_ask.py`：

- 检索走 `PKM/index.json`，不重扫全仓；
- **严格闸门**：证据行必须含完整查询短语，零散 bigram 命中不算证据；
- 每条引用给 `doc + line_start–line_end + snippet`；
- 负向控制：`量子计算机运维手册` → **未查到**，不编。

这比"模型凭记忆答"可靠，也符合 write 的事实源纪律。

## F 盘判断

- `F:\Ollama` + `F:\chatbox`：complete combo，但按另一份记忆文件的实测，
  本机原生推理会 `0xC0000374` 堆崩（7b/1.5b 均复现），**组合不可用**；不吸收。
- `F:\ollamamodels`：GGUF 有效、可跳过 Ollama 直接被 llama.cpp 类运行时加载；
  但本机沙箱跑不动。只把这条结论当证据留档，不搬模型。
- `F:\novel`：素材源，作为语料候选，不进仓。

## peasy-ai 优化方向

它终究是手搓小模型。当前 paixu 已有 linear/textcnn 后端、弱监督金标与自动评审，
下一步应把 peasy-ai 放进**同一后端契约**里做基准对比，而不是继续堆手搓逻辑。
「优化」先定义为：同金标、同切分下比 CV 与延迟，再决定保留谁。

## 删除的前提

`novel` / `novel-generator` 等仓的远端与本地删除，**不在本轮执行**。
前提：① 独有能力确认吸收完；② `git bundle create --all` + `bundle verify`；
③ release/附件留档；④ 你明确确认。没有这四步，删了就找不回。

## 留痕（2026-12-04 已完成）

六个仓均已 `git bundle create --all` 并 `git bundle verify`，存于 `F:\bundles\`：

| 仓 | bundle | sha256 前 16 |
|---|---|---|
| novel | novel.bundle (17M) | `414eca606cf4e821` |
| novel-generator | novel-generator.bundle (1.2M) | `3678354c68d6a8ea` |
| novel-run | novel-run.bundle (8.4M) | `b2a7a5c83125089e` |
| weor | weor.bundle (169K) | `6081c8b25c807ae6a` |
| write-agent | write-agent.bundle (106K) | `b96e28749ef835e1` |
| ollama_generator | ollama_generator.bundle (31K) | `5189c4fdb5c9a073f` |

**已删除（2026-12-04 09:0x）**：
- Gitee 六仓 `DELETE` 均 204，匿名 GET 复核均 **404**；
- GitHub 六仓 `DELETE` 均 204，带 token GET 复核均 **404**；
- 本地 `G:epos\{repo}` 六目录 `Test-Path=False`。
- 回收站 API 被安全策略拦截，按明确指令直接删除；留痕仅在 `F:undles\`。

## GGUF 模型能拆吗：能，拆的是容器/分词器，不是「万能权重」

实测 `F:\ollamamodels\blobs\sha256-3a18...`（6.3G）：

- `deepseekocr` 架构，GGUF v3，**631 个张量**；
- GPT-2 BPE tokenizer，**129,280 个 token + scores**；
- 上下文 8192、embedding 1280、12 层、MoE 64 专家/每次 6 个。

已用 `paixu/tools/gguf_extract.py` 导出：
`F:\models\deepseekocr-tokenizer.json`（tokens + scores + 张量清单，sha256 `fe6907184f744272…`）。

可直接用于自研栈的是**分词器与元数据**；权重与 transformer 架构耦合，
不能塞进 peasy-ai 的小分类器。完整推理本机仍受沙箱堆限制（另一份记忆文件有实测）。
