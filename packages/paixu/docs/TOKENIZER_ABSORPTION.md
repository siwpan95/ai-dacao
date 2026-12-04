# Tokenizer 吸收与修正（agent / allin / govrule）

## 先纠错

我之前把 `agent` / `allin` 当成治理杂物，判错了。它们是 **AI 实现**：

| 仓 | AI 实现 | 可吸收点 |
|---|---|---|
| `agent` | `agent/brief.py`：事实 → 知识 → 链条 → 契约四段上下文；`agent/kb.py` 跨仓知识库 | **先给事实再行动**；知识只给指针（id/摘要/路径），不复制原文；只读、不缓存判定 |
| `allin` | `kernel/tree.py`：Cordis 配置树挂载，服务短名白名单，fail-closed | 配置树单一事实源；外部路径不可任意接管服务图 |
| `govrule` | `docs/记录/2026-11-29-面向agent的知识库调研.md` | 明确「中文 1 字≈1 token」是粗估，**没有实测**；本轮补上实测 |

## token 文件给的判据

Token 是模型输入的最小单位。分词器靠统计高频组合建词表；不同模型切法不同；
中文往往比英文更费 token。判据：**先有 tokenizer，再有 token 预算**。

## 本轮实现

`paixu/textgen/tokenizer.py`：

- 词表来自 `F:/models/deepseek-r1-1.5b-tokenizer.json`（GGUF 导出，151,936 token）；
- r1 的 GGUF 无 `scores`，用「长 token 优先 + 中文整字节串直取」近似 BPE；
- `encode / decode / count` 三个接口；中英往返均通过：
  - `今天天气不错`：6 字 → **6 token**
  - `Artificial Intelligence`：23 字符 → **11 token**
  - `规则二：否证优先…`：18 字 → 25 token（标点按字节合并）
- 实测修正 govrule 粗估：中文 ≈1 字/token 基本成立；英文 ≈2 字符/token，不是 4。

`textcnn.fit(..., tokenizer=...)`：token 级输入；按语料实际 token 建词表，
推理端从模型卡里的 `tokenizer_path` 复用同一 tokenizer（模块级缓存）。

## 同金标基准（600 条 / 同 5 折）

| 后端 | CV | 推理 ms/条 |
|---|---|---|
| linear (char 2-gram) | **1.000** | 0.411 |
| textcnn (random char) | 0.997 | 0.856 |
| textcnn (pretrained init) | 0.990 | 1.620 |
| textcnn (bpe-token) | 0.997 | 0.975 |
| peasy-ai / MLP | 0.715 | 0.097 |

结论：token 级**没有涨点**，但代价可控（缓存后接近 char 级）。
默认仍用 char；tokenizer 主要用于跨模型 token 预算、未来的 LLM 兼容管线。

## 接入纪律（从 agent 借的）

1. 事实先行：先给 token 实测数，再谈模型选择；
2. 指针不复制：模型只存 `tokenizer_path`，不把 15 万 token 塞进每条记录；
3. 单一源：token 词表只有一个来源（GGUF 导出），别在别处再造一份。
