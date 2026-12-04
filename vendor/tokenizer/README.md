# vendor/tokenizer

评测与 span 计数共用的 tokenizer 词表。**只放词表，不放权重。**

## 文件

| 文件 | 大小 | sha256 |
|---|---|---|
| `deepseek-r1-1.5b.json` | 2,015,040 B | `dc637cbf6a673f4135fd541e4f0a69305872401e07d0d59ffca9fec87a98ab44` |

FFI 无关，纯 JSON：GGUF v3 的头部导出物，
`{"version":3,"tensor_count":339,"meta":{...},"tokenizer":{...},"tensors":[...]}`。

**实测构成（2026-12-05 复核，纠正此前描述）**

| 部分 | 实际内容 | 此前说法 |
|---|---|---|
| `tokenizer.tokens` | 151,936 个 token 字符串 | 说对了 |
| `tokenizer.merges` | **不存在**（`tokenizer` 键只有 `model` / `tokens` / `scores`） | **错**，此前写「含 BPE 合并规则」 |
| `tensors` | 339 个张量的名称 / 类型 / 偏移索引 | 说对了「不含权重」 |
| 权重数据 | **不存在**（`blk.27.ffn_up.weight` 偏移 1,103,628,800 ≈ 1.1 GB，而文件只有 2 MB） | 说对了 |

**当前不可用（同次复核）**

- `peasy` 的 `FileTokenizer.encode` 是**逐字符查表**（`vocab.get(char, 0)`），不是 BPE，
  所以 151,936 个多字符 token 全部用不上；
- 151,936 个 token 里**单字符 token 只有 256 个，单字中文 0 个**；
- 用一篇正文实测，字符命中率 **39.5%**（命中的是 ASCII 与标点），其余全部落到 id 0；
- 且现役模型 `meta.tokenizer` 是 `{"kind": "char"}` —— **本文件从未被加载**。

所以「收回 tokenizer 让 ECE 回到 0.192」这个因果是错的：那次评测用的是
`kind=file` 指向本 JSON，而 `FileTokenizer` 按行读 JSON（单行 → 词表只有 1 个键），
编码结果**全是 0**，等于给模型喂了常量特征。0.192 是「全零 token 特征」下的数字，
不是「用上 DeepSeek 词表」的结果。当前有效口径是 `char`，v2 金标 `accuracy 0.672`。

要真正用上这份词表，需要：`merges`（本文件没有）+ 一个 BPE 实现（本仓没有），
或改依赖 `tokenizers` / `transformers`。见 `docs/CONSTRUCTION-LOG.md` 复盘一节。

## 来源与许可（借鉴必记账）

| 项 | 内容 |
|---|---|
| 上游模型 | DeepSeek-R1-Distill-Qwen-1.5B（`general.name` 字段自述） |
| 取得方式 | 本机 Ollama blob 导出：`sha256-aabd4debf0c8f08881923f2c25fc0fdeed24435271c2b3e92c4af36704040dbc` |
| 借用范围 | **仅 token 字符串表与张量索引**，不含模型权重、不含推理代码；`merges` 不在文件内（原记载有误） |
| 许可 | DeepSeek-R1 系列由 DeepSeek 以 MIT 声明；底座 Qwen2 为 Apache-2.0。GGUF 的 `meta` 里没有 license 字段，故此处按上游声明记录，未逐字核对发布页 |
| 若许可变化 | 删除本文件，改用 `AI_DACAO_TOKENIZER` 指向外部路径；代码会自动退回 char 特征并在评测输出里标 `tokenizer: none` |

## 结论（2026-12-05）

**保留文件，但不再声称它能提升评测。** 它对中文文本既缺 `merges`、又缺 BPE 实现，
按字符查表命中率 39.5%。当前评测口径是 `char`，与此文件无关；真正需要它的时候
（训练自己的语言模型）应该重新取一份带 merges 的词表，而不是改造这个 GGUF 头部。

为什么值得进仓：**评测的 ECE 依赖它**。实测同一模型同一金标，有/无 tokenizer 的 ECE
分别是 0.192 / 0.224，其余指标完全相同。不收进仓，换机就会静默得到另一个数字。

## 重新导出

```bash
# 从 GGUF 取词表（python 标准库即可，不需要 gguf 包）
python - <<'PY'
import json, struct
# 具体实现见 packages/paixu/paixu/textgen/tokenizer.py 的注释；
# 或用 gguf 库：gguf.GGUFReader(path).get_tensor("tokenizer.ggml.tokens")
PY
```

导出后核对 sha256，不一致就不要替换——评测基线会跟着变。

## 缓存

`tokenizer.py` 会在同目录写 `<name>.json.pkl`（首载 13 s → 0.44 s）。
该缓存**不入库**（`.gitignore` 已排除），删掉会自动重建。
