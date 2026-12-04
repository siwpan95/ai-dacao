# 第二实现：默认不引入，但装得上

> 全哥的批评成立：「需要的时候再接」= 把风险留到未来。正确做法是
> **依赖先声明、代码路径先存在、默认不 import**。需要时只装 extra，不改代码。

## 依赖分层（`pyproject.toml`）

| extra | 内容 | 默认 | 用途 |
|---|---|---|---|
| 核心 | `pypinyin` | 是 | 基础功能 |
| `textgen` | `PyYAML` | 否 | 内容包 |
| **`cst`** | `tree-sitter` + `tree-sitter-markdown` | 否 | CST 第二实现 |
| **`gguf`** | `gguf` + `numpy` | 否 | GGUF 拆解/向量 |
| **`ml`** | `numpy` | 否 | textcnn/linear 后端 |
| `dev` | `pytest` + `PyYAML` | 否 | 测试 |

安装示例：`pip install 'paixu[cst]'`、`pip install 'paixu[gguf]'`。

## 两条解析路径

| 路径 | 实现 | 依赖 | 保留什么 |
|---|---|---|---|
| 默认 AST | `paixu/textgen/span.py` | 零依赖 | 卡片头 + 字段语义节点 |
| 第二 CST | `paixu/textgen/cst.py` | `paixu[cst]` | 每个 token/标记的字节与行列 |

实测 `零件库/02-制度型零件.md`：

```json
{"ok": true, "problems": [], "nodes": 1843}
```

CST 根节点 `[0:22211]` 与文件字节数一致；`atx_heading` 等标记都有精确 span。

## 从 policy-dsl 笔记吸收的判据

1. **L1/L2/L3 分级**：能给出可读位置（行号/字节）才是 L1；归纳是 L2；动机归因是 L3，不写成事实。
   → 本仓所有 evidence 统一给 `byte + line/column`，就是 L1 化。
2. **三值结论**：`pass / fail / unknown` 必须是三个不同结果，不能把「没跑/跳过」混成 pass。
3. **静态与求值分离**：编译期能算的算掉，运行期只做便宜求值（CEL/OPA 的成本模型）。
4. **默认路径零依赖，第二路径可插拔**：不是「以后再说」，而是依赖文件里已经写好。

## 边界

- CST 只做解析，不做判据；判据仍走 `span.check` / 卡片硬门。
- tree-sitter 的列按字节，和 `span.py` 的契约一致；两套路径可对账。
