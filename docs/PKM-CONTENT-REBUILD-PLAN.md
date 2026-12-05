# 项目书：PKM 重建为纯内容知识库 · write 对齐可抛重资产

> 状态：⏳ 待评审，未执行结构变更。本文只做梳理与方案，不动任何资产。
> 日期：2026-12-05。〔本机 @SIWPAN〕全部条数/体量/哈希/引用行号为时点实测，
> 换机 / 增删文件后须复跑 `tools/tool_registry_check.py` 与 PKM 构建门禁。

## 0. 口径约定

- **跨机通用结论（调研所得）**：知识库按「PARA 骨架 + Zettel 原子笔记」混合最稳；
  纯 Zettelkasten 不适合技术/工具材料；仓库大文件按**角色**而非大小分流；
  拆仓只在 ownership / 发布周期 / 权限 / 工具链边界真正分离时才做。
- **〔本机 @SIWPAN〕时点事实**：下文所有路径、条数、MB、提交 hash、门禁输出。
- **三态标记**：✅ 已核实 / ⏳ 待评审 / ❌ 明确不做。

## 1. 目标态（一句话）

**PKM 只放内容（原子笔记 / MOC / 登记表 / 内容索引）；write 收缩为「可抛重资产」
（作品正文、设定、素材——删了本地也能从 bundle/远端再取）；工具全部上提到仓根
`ai-dacao/tools/`，与内容生命周期解耦。**

三个词的定义必须先钉死，否则后面全是空话：

| 词 | 本文定义 | 判据 |
|---|---|---|
| 纯内容知识库 | PKM 内只剩**人写的结构化知识**，不含派生物、不含工具 | 目录里没有 `.py/.mjs/.json` 派生产物（除内容型登记 JSON） |
| 可抛重资产 | 体积大、可再生或从 bundle 恢复、不承载唯一知识的文件 | 删除后 `npm run pkm:build` 或 bundle 可复原；唯一性不在文件本身 |
| 工具上提 | A 类通用工具从 `write/tools/` 移到仓根 `tools/`，B/C 与 C/D 混合原地不动 | 以 `TOOLS_MAP.md` 分类为准（含未拆的 C/D 段） |

## 2. 盘点：write 现在有什么

〔本机 @SIWPAN〕`packages/write/` 共 **2933 文件**，顶层如下（按角色归类）：

### 2.1 内容资产（保留在 write）

| 类别 | 目录/文件 | 体量 | 判定 |
|---|---|---|---|
| 作品正文与设定 | `蜀山/`(21M)、`小说/`(14M)、`点子库/`(9.3M)、`霜语/`(7.4M)、`综网废柴逆命/`、`格物录/` 等 20+ 作品目录 | ≈170 MB | ✅ 保留，可抛重资产主体 |
| 知识体系 | `通用模板包/`(50)、`通用润色包/`(94)、`零件库/`(38)、`参考资料/`(31)、`Tserena/`(22)、`dse-content/`(8) | ≈3 MB | ✅ 保留，方法论/参考内容 |
| 归档内容 | `其他项目归档/`(29M)、`horror-motif-lab/`(1.1M) | ≈30 MB | ✅ 保留（annotated，含 B 类随包工具） |
| 运行输出 | `审校报告/`(2.4M) | ≈2.4 MB | ⏳ 可抛，标注生成来源（见 §4.3） |
| 项目文档 | `README.md`(35KB)、`CHANGELOG.md`(56KB)、`工作区规范.md`、`ABSORPTION.md`、4 份审计报告、`资产梳理报告`、`全仓作品分类表` | ≈200 KB | ✅ 保留，其中审计报告标注日期 |
| 包管理 | `package.json`、`package-lock.json`、`requirements.txt`、`.gitattributes`、`.gitignore` | ≈12 KB | ⏳ 视工具上提结果收缩（见 §4） |

### 2.2 PKM 现状（要重建）

〔本机 @SIWPAN〕`PKM/` 共 **83 文件 / 30 MB**：

| 路径 | 内容 | 入库 | 新判定 |
|---|---|---|---|
| `00-原子笔记/` | 27 篇（26 原子 + 1 指南） | ✅ | ✅ 纯内容，保留 |
| `01-MOC/` | 39 篇内容地图 | ✅ | ✅ 纯内容，保留 |
| `02-索引/` | 5 张登记表（含标签摘要） | ✅ | ✅ 保留（人工登记部分） |
| `03-使用指南/` | 4 篇使用说明 | ✅ | ⏳ 上提为工具文档（见 §4） |
| `MOC-全库.md` | 41KB 内容地图 | ✅ | ✅ 保留 |
| `README.md` | PKM 说明 | ✅ | ✅ 保留并改写 |
| `孤立文档清单.md` / `断链清单.md` | 施工单/体检结果 | ✅ | ⏳ 派生物判定见 §4 |
| `换机部署.md` | 部署操作 | ✅ | ⏳ 上提为工具文档 |
| `诊断与选型报告-20261113.md` | 选型依据 | ✅ | ✅ 保留（标注日期） |
| `index.json` | **28,693,784 字节**全文倒排索引 | ❌ 已忽略 | ❌ 可抛重资产典型：10 秒可重建 |
| `graph.json` | **1,076,112 字节**知识图谱 | ✅ | ⏳ 派生物：由脚本生成，建议入 cache 而非内容库 |

### 2.3 工具资产（要上提的只有 A 类）

〔本机 @SIWPAN〕`tools/TOOLS_MAP.md` 机械登记 **195 个脚本**，磁盘实存 **194 个**，
门禁当前 **FAIL**（`horror-motif-lab/tools/build/build.py` 已删但台账未同步）。分布：

| 类 | 数量 | 位置 | 处理 |
|---|---:|---|---|
| **A 通用工具** | **48** | `write/tools/` 47 + 根 `cli.py` 1 | ✅ **上提到仓根 `ai-dacao/tools/`** |
| B 自包含包随包工具 | 58 | 通用润色包 27 / 通用模板包 16 / 其他归档 8 / horror-motif-lab 4 / 零件库 3 | ❌ 原地不动（README/SOP 写死相对路径） |
| C 作品生产脚本 | 56 | 蜀山 21 / 点子库 18 / 证伪实验 14 / 创造主们的战争 2 / 综网废柴逆命 1 | ❌ 原地不动（硬编码书名/章号） |
| C/D 混合（台账未拆） | 33 | 全在 `小说/`：wasteland-panel 软件源码 + 杂项/历史一次性 QC 脚本 | ❌ 原地不动，上提前须先逐行拆 C/D |

> 计数来自 `TOOLS_MAP.md` 各段表格逐行统计〔本机 @SIWPAN 2026-12-05〕：
> A=48 / B=58 / C=56 / C/D=33，合计 195（磁盘实存 194，差额即 P0 要修的已删脚本）。
> **台账把小说段标成 `C/D` 合并类、没有逐行拆分** —— 这是上提前必须先补的账，
> 别拿「D 类不算工具」一句话糊过去。

> A 类上提后 `write/tools/` 应只剩「包内编排壳」或整体消失；具体看 §4 的分阶段。

## 3. 调研结论（跨机通用）

| 来源 | 结论 | 对本项目的作用 |
|---|---|---|
| 2026 technical vault 实践（laoujin/Atlas） | 技术 vault 主流是 PARA+Zettel 混合；**纯 Zettelkasten 不适合技术材料**，应按内容类型拆分 snippets/tools/runbooks；「structure must be earned」 | 支持 PKM 只留内容、工具另立；反对把工具笔记硬塞进 Zettel |
| PARA / Zettelkasten 方法论（JavaGuidePro / SkillMD） | PARA 按用途分 Projects/Areas/Resources/Archives；Zettel 做原子笔记 + 唯一 ID + 双向链接 | PKM 现有 `00-原子笔记/01-MOC/02-索引` 已接近混合态，不必推倒重来 |
| 大仓 Git 策略（monorepo 指南 / Managing Huge Repositories） | **拆仓仅在 ownership、发布周期、权限、工具链边界真正分离时做**；先试 sparse checkout + partial clone；历史重写（filter-repo）代价高 | 本仓 README 已有 sparse 路径（238MB→8MB），**不重写历史**；工具上提属边界分离，成立 |
| LFS vs Artifact vs Cache（sekin.in / techbloat） | **按角色而非大小**：versioned source→LFS；build output→artifact；regenerable→cache；distribution→object storage。历史里的大 blob 不会因新增 LFS 规则消失 | 定义「可抛重资产」：`index.json`/`graph.json`/`findings.json` 是 cache，不该占内容库与 git 历史 |

## 4. 保留 / 上提 / 归档三清单

### 4.1 保留在 write（内容）

- 全部作品目录与设定（`蜀山/`、`小说/`、`点子库/`…）
- `通用模板包/`、`通用润色包/`、`零件库/`、`参考资料/`、`Tserena/`、`dse-content/`
- `PKM/00-原子笔记/`、`01-MOC/`、`02-索引/`（人工登记部分）、`MOC-全库.md`、`README.md`
- 项目文档与带日期审计报告

### 4.2 上提到仓根 `ai-dacao/tools/`（A 类 48 个）

- `write/tools/` 下 47 个 A 类脚本（checkers / plugins / pkm / procedural / skills / host.mjs 等）
- 根 `cli.py`
- 随行上提：`TOOLS_MAP.md`、`tool_registry_check.py`、`cordis.yml`、`package.json` 的工具段
- `PKM/03-使用指南/` 与 `换机部署.md` 改为工具文档，随工具走

### 4.3 归档 / 转为可抛（不再占 PKM 与 git 历史）

- `PKM/index.json`（28.7MB）、`graph.json`（1.1MB）→ 构建产物，ignore + 本地重建
- `PKM/孤立文档清单.md`、`断链清单.md` → 体检输出，改由门禁生成到 `output/`
- `write/findings.json`（257KB）、`审校报告/`（2.4MB）→ 运行输出，标注生成来源

### 4.4 明确不动（防断链）

- B 类 58 个随包工具：通用润色包 27 / 通用模板包 16 / 其他归档 8 / horror-motif-lab 4 / 零件库 3
- C 类 56 个作品脚本：蜀山 / 点子库 / 证伪实验 / 创造主们的战争 / 综网废柴逆命
- `小说/` 段 33 个 `C/D` 混合脚本（wasteland-panel + 杂项历史），台账未逐行拆分，先补账再判定

> **与 atom-0027 的冲突说明**：该原子笔记主张「统一登记而非物理搬迁」，理由是搬迁会断三类链
> （适配器硬编码引用、脚本间相对 import、包内相对路径）。本方案**不推翻它**，而是限定适用范围：
> B/C 类继续遵守「不搬迁」；只有 A 类（本就声明「必须放仓根 tools/」）才执行物理上提。
> 原子笔记需补一句边界：「A 类按定义就应该在仓根，上提不是搬迁、是归位」。

## 5. 实施步骤（每步可独立验收、可回滚）

| 步 | 动作 | 门禁/验收 | 回滚 |
|---|---|---|---|
| P0 | 修 `tool_registry_check.py` 当前 FAIL（删除已删脚本登记），重跑全绿 | 门禁输出 PASS | 无风险，改台账即可 |
| P1 | 更新 `atom-0027` 边界说明；`TOOLS_MAP.md` 标注 A 类「待上提」 | 文档与台账一致 | 文档回滚 |
| P2 | A 类 48 个脚本**复制**到仓根 `tools/`（先复制不删除），改引用路径 | 契约冒烟 + `main.py status` 四行 | 删除新副本即可 |
| P3 | 双跑期：新旧路径并存，`tool_registry_check.py` 同时认两处 | 门禁 PASS 且两处 hash 一致 | 保留旧路径 |
| P4 | 确认无调用方指向旧路径后，删除 `write/tools/` 下 A 类原件 | 全量 `npm run check` + 引用 grep 零命中 | 从 git 历史恢复 |
| P5 | PKM 派生物剥离：`index.json`/`graph.json` 移出并 ignore，改到 `output/pkm/` | `npm run pkm:build` 可重建 | 恢复 ignore 前文件 |
| P6 | `PKM/README.md` 改写为纯内容知识库口径；MOC 去掉工具相关条目 | 链接体检零断链 | 文档回滚 |
| P7 | write 包收缩 `package.json` 工具脚本段，指向仓根 | `npm run check` 全绿 | package.json 回滚 |

## 6. 风险与红线

| 风险 | 缓解 |
|---|---|
| B/C/C-D 类被误当 A 类搬走 → 断包内相对路径、断作品脚本 import | 以 `TOOLS_MAP.md` 分类为唯一依据；台账未拆的 C/D 段先补账；拿不准按 C 处理；P2 先复制不删 |
| PKM 断链：MOC 指向工具文档 | P6 前先跑断链体检；工具文档随工具走并留重定向说明 |
| 历史膨胀 | ❌ 不重写历史；用 sparse checkout + partial clone（README 已有） |
| 派生物误删导致无法重建 | P5 前先验证 `npm run pkm:build` 从零可重建，再 ignore |
| 旧引用硬编码 `packages/write/tools/...` | P3 双跑期 grep 全仓引用，逐处改造并登记 |

## 7. 验收清单（全部 ✅ 才算完成）

1. `python tools/tool_registry_check.py` PASS，且 A 类 48 个全在仓根 `tools/`
2. `npm run check` / `check:consistency` / `pkm:build` 全绿
3. `PKM/` 下无 `.py/.mjs`，无 `index.json`/`graph.json`
4. 全仓 grep `packages/write/tools/` 零命中（除历史文档注明日期者）
5. `atom-0027` 补边界说明，README 结构与实现一致
6. 每步有本地 commit；推送前逐项确认（结构变更属高风险动作）

## 8. 调研来源

- https://laoujin.github.io/Atlas/research/2026-04-30-upgrading-a-personal-obsidian-workflow-in-2026/knowledge-base-patterns-for-a-technical-vault
- https://javaguidepro.com/blog/ru-he-da-jian-shu-yu-zi-ji-de-zhi-shi-ku
- https://www.positioniseverything.net/managing-huge-repositories-with-git
- https://terryyaowork.cc/common/tooling/git/16-monorepo-git-strategy
- https://sekin.in/git-lfs-vs-artifact-storage-where-to-put-large-files-in-a-repository-workflow
