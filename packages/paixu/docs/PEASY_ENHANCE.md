# 自研 AI 增强实验：GGUF → embedding（结论：暂不采纳）

## 调研依据

- 小样本文本分类常用预训练 embedding 初始化；领域匹配时收益明显，领域偏移可能**负收益**。
- DeepSeek tokenizer 是 GPT-2 字节级 BPE，无中文字面 token；直接取「字向量」需要绕道。

## 已落地工具

| 工具 | 作用 |
|---|---|
| `tools/gguf_extract.py` | 解析 GGUF v3，导出 tokenizer / 元数据 / 张量清单 |
| `tools/gguf_embed.py` | 取 `token_embd.weight`，用字节 BPE 合成汉字向量（531 字 × 1280） |
| `tools/bpe_bench.py` | 用真实 BPE 分词 + token embedding 做小分类器实验 |

产物：
- `F:/models/deepseekocr-tokenizer.json`（129,280 token，631 张量）
- `F:/models/deepseek-r1-1.5b-tokenizer.json`（151,936 token，339 张量）
- `output/pretrain/char-emb.npy` + `char2id.json`

## 实验（同一平衡金标 600 条，人写/机器各 300）

| 方法 | 5 折 CV |
|---|---|
| paixu char n-gram linear（现有基线） | **0.978** |
| byte-BPE 汉字均值向量（deepseekocr） | 0.715 |
| BPE token 均值向量（r1 1.5B，秩用索引近似） | 0.625 |

**结论：本地 LLM 的 embedding 没有增强当前自研分类器，反而明显变差。**

原因（可解释）：

1. 两个 GGUF 都无中文字面 token，中文被拆成 3 个字节，语义被均摊；
2. r1 的 GGUF 没有 scores，BPE 合并顺序只能拿索引近似，不是真 BPE；
3. 当前任务是「格式/来源判别」，char n-gram 已经几乎线性可分，通用 embedding 反而是噪声；
4. 领域不匹配：OCR / 通用对话模型 vs 网文风格判别。

## 该不该继续

- **不采纳** mean-pool 方案进生产；
- 可试的后继：把向量作为 textcnn embedding 层的**初始化**而非特征（需要改训练代码）；
- 更现实：找中文领域词向量（word2vec/BERT embedding）或直接用 peasy-ai 后端契约做同台基准；
- 本机完整推理仍受沙箱堆限制，别把「能导出权重」误当「能跑模型」。

## 对 peasy-ai 的判断

「优化」先定义成：同金标、同切分、同指标下与 linear/textcnn 比 CV 与延迟。
手搓小模型不该继续凭感觉改；先跑出可比数字，再决定保留哪一套。

## 追加：embedding 初始化 + 四后端同台基准（2026-12-04 09:1x）

`token.txt` 讲的编译链条是「token → IR → 逐层变换」；对应到本次改造：
1280 维 GGUF 向量不是直接当特征，而是**确定性随机投影到 16 维 IR**，
再作为 textcnn embedding 层的初始化（`textcnn.fit(..., pretrained=...)`）。

新增 `tools/benchmark_backends.py`：同金标 600 条、同 5 折切分，比 CV 与耗时。

| 后端 | 5 折 CV | 训练 5 折总耗时 | 推理 ms/条 |
|---|---|---|---|
| linear (char 2-gram) | **1.000** | 0.59 s | 0.482 |
| textcnn (random init) | 0.997 | 1.43 s | 0.939 |
| textcnn (GGUF pretrained init) | 0.990 | 1.32 s | 0.930 |
| **peasy-ai / MLP（手搓）** | **0.677** | 0.83 s | 0.098 |

结论：

1. **预训练初始化略降点（0.997 → 0.990）**：OCR 模型向量与网文来源判别不同域，
   只投影不微调，反而干扰；不进生产。
2. **peasy-ai 手搓 MLP 明显落后**：CV 0.677，比线性基线差 0.32；
   唯一优势是推理最快（0.098 ms/条），但在这个任务上不值得。
3. **优化方向明确**：peasy-ai 不再继续手搓，改为在 `fit/predict/save/load` 契约下
   直接复用 linear/textcnn；peasy-ai 只保留为 legacy 后端与推理路径参考。
4. 注意：这批金标是来源分离任务（鲁迅 vs 模板句），本身接近线性可分，
   1.000 不代表泛化能力；这里只取**相对排序**。

## 追加：token 级 textcnn（2026-12-04 09:3x）

`paixu/textgen/tokenizer.py` 接入 GGUF 词表（151,936 token），`textcnn.fit(..., tokenizer=...)`
支持 token 级输入。同金标 600 条 / 同 5 折：

| 后端 | CV | 推理 ms/条 |
|---|---|---|
| linear (char 2-gram) | **1.000** | 0.411 |
| textcnn (random char) | 0.997 | 0.856 |
| textcnn (pretrained init) | 0.990 | 1.620 |
| **textcnn (bpe-token)** | **0.997** | 0.975 |
| peasy-ai / MLP | 0.715 | 0.097 |

token 级没涨点；默认仍是 char 级。tokenizer 的价值在 token 预算与跨模型接口，
不在当前分类精度。详见 `docs/TOKENIZER_ABSORPTION.md`。
