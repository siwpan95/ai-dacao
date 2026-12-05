# methods · 创作方法论库

> **这是什么**：可复用的**生产能力**，与具体书稿物理分离。
> 内容库（`packages/write/`）是它的消费者，不是它的宿主。
>
> **为什么独立**：方法论的寿命比任何一本书长。放在内容库里，换书要重找、
> 重构会误伤、体积会随书稿膨胀。独立后：新书只需挂上这个库就能开工。

## 一、四个包（各自管一段链路）

| 包 | 角色 | 入口 | 自检命令 |
|---|---|---|---|
| `通用模板包/` | **骨架**：立项 → 大纲 → 世界观 → 人物 → 文风 → 节拍 → 章纲 → 连载 → 合规 | `通用模板包/00-总档与SOP.md` | `python 通用模板包/tools/check_package.py` |
| `零件库/` | **填充**：制度/机制/地理/历史四类零件 + 装配体 + 咬合索引 | `零件库/01-零件总台账.md` | `python 零件库/check_parts.py` · `check_assembly.py` |
| `horror-motif-lab/` | **创意**：母题生成 + 盲评排序 | `horror-motif-lab/README.md` | `python horror-motif-lab/tools/lint/check_docs.py` |
| `通用润色包/` | **兜底**：硬门槛 + 耳校 + 去 AI 指纹 | `通用润色包/README.md` · `SKILL.md` | `bash 通用润色包/tools/selftest.sh` |

**唯一入口**：`METHODS.md`（注册表 + 三条路径 + 校验命令一览）。

## 二、与内容库（write）的关系

- **物理分离**：本库在 `packages/methods/`，内容在 `packages/write/`；
- **逻辑一库**：write 的 PKM 扫描器会**自动把本库挂为第二根**
  （`tools/pkm/scanner.py::extra_root`），文档路径带 `methods/` 前缀进同一索引；
- **链接无需改写**：内容里的 `[[通用模板包/01-立项定位模板.md]]` 仍能解析到
  `methods/通用模板包/01-立项定位模板.md`（`resolve_links` 跨根回退）；
- **搬走/搬回都不炸**：`packages/methods` 目录存在则自动启用第二根，不存在则自动失效。

这意味着：**内容库可以随时被清空、重建、换另一本书，方法论不受影响；
方法论可以单独版本化、单独分发，不用带上任何正文。**

## 三、工具归属

- 四个包内的 49 个脚本都是 **B 类（随包工具）**：被包内 README/SOP 的相对路径写死，
  **不搬出包**，也不由 write 的 `TOOLS_MAP.md` 登记；
- write 的工具台账只覆盖 `packages/write/` 内的 146 个脚本；
- 跨包的通用工具仍在仓根 `ai-dacao/tools/`。

## 四、维护规则

1. 新增方法论资产 → 先在本库落地，再在 `METHODS.md` 登记一行；
2. 包内工具改路径 → 同步包内 README/SOP 与 `METHODS.md`；
3. 本库不装正文、不装产物、不装索引缓存；
4. 改 `count.py` 这类共用口径时，注意模板包 `tools/polish/` 与润色包 `tools/`
   是**同源两套实现**，须同步（边界见 `通用模板包/22-逐章润色工程模板.md`）。
