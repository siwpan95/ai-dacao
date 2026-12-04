# 统一口径：token 与 AST 共用一套 span

## 补漏

- `allin-governance`：不是纯治理。它有 `ml` 子命令（TextCNN 打底 + 规则降级），
  是现成的文本分类基线；后续应与 paixu 的 linear/textcnn 同台比，而不是另起炉灶。
- `govrule/docs/记录` + `docs/历史/research`：AST/CST 调研已给出坐标契约的硬口径，
  本轮直接采用，不再自造。

## 契约（唯一口径）

| 单位 | 规则 |
|---|---|
| byte | **0-based**，`end` 为 exclusive |
| line | **1-based** |
| column | **1-based，按 UTF-8 字节计**（不是字符数） |
| token | tokenizer 不暴露子 token 偏移时，**按片段（piece）给 span**；一个片段内的多个 token 共享该 span |
| AST | 每个节点 `span` 必须包含其子节点 span；不得越界、不得与相邻片段重叠 |

这条口径来自 govrule `2026-11-26-M1调研笔记`：CST 保留每个 token 的字节，
AST 只保留语义节点；对外 evidence 统一「1-based 行/列 + 0-based byte offset」。

## 实现

`paixu/textgen/span.py`：

- `span_at(text, start, end)`：字符索引 → 字节 span；
- `token_spans(text, tokenizer)`：按片段输出 `ids / piece / span`；
- `card_ast(text)`：解析 `## WB-...` 卡头与字段行，字段是卡的子节点；
- `check(text, tokenizer)`：校验越界与片段重叠。

实测 `../write/零件库/02-制度型零件.md`：

```json
{"ok": true, "problems": [], "cards": 5}
```

## 为什么这是「统一口径」

- tokenizer 给 token 边界，AST 给语义边界；两者若不共用字节坐标，
  「第 3 段第 2 个 token」在检索、审校、引用三处会指向不同位置。
- 现在卡片、token、引用（`kb_ask` 的 line）都能落到同一坐标系；
  下一步把 `kb_ask` 的引用从「行号」升级为「行 + 字节 span」即可闭环。

## 不做

- 不把 token 级 span 假装成子 token 精确偏移（tokenizer 没暴露就不编）；
- 不引入 tree-sitter 依赖，先把契约跑通；要 CST 时再按 govrule 笔记接。
