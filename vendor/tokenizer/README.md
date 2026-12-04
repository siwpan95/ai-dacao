# vendor/tokenizer

评测与 span 计数共用的 tokenizer 词表。**只放词表，不放权重。**

## 文件

| 文件 | 大小 | sha256 |
|---|---|---|
| `deepseek-r1-1.5b.json` | 2,015,040 B | `dc637cbf6a673f4135fd541e4f0a69305872401e07d0d59ffca9fec87a98ab44` |

FFI 无关，纯 JSON：GGUF v3 的 `tokenizer.ggml.tokens` / `merges` 导出物，
`{"version":3,"tensor_count":339,"meta":{"general.architecture":"qwen2",...}}`。

## 来源与许可（借鉴必记账）

| 项 | 内容 |
|---|---|
| 上游模型 | DeepSeek-R1-Distill-Qwen-1.5B（`general.name` 字段自述） |
| 取得方式 | 本机 Ollama blob 导出：`sha256-aabd4debf0c8f08881923f2c25fc0fdeed24435271c2b3e92c4af36704040dbc` |
| 借用范围 | **仅 token 词表与 BPE 合并规则**，不含模型权重、不含推理代码 |
| 许可 | DeepSeek-R1 系列由 DeepSeek 以 MIT 声明；底座 Qwen2 为 Apache-2.0。GGUF 的 `meta` 里没有 license 字段，故此处按上游声明记录，未逐字核对发布页 |
| 若许可变化 | 删除本文件，改用 `AI_DACAO_TOKENIZER` 指向外部路径；代码会自动退回 char 特征并在评测输出里标 `tokenizer: none` |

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
