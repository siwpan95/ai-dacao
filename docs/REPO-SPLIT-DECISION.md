> ⚠️ **本文结论已于 2026-12-06 被取代**，见 `docs/REPO-SPLIT-EXECUTION.md`。
> 原因：本文写于方法论仍嵌在 `packages/write/` 之时，拆仓会把方法论一起带走，故判「暂不拆」。
> 2026-12-05 晚方法论已上提到 `packages/methods/`，**前提反转**——现在拆，方法论留在主仓。
> 本文的实测数据（体积、clone 方式）仍然有效，可直接沿用。

# 物理拆仓决策（2026-12-05）

> 问题：179 MB 内容与 5 MB 代码在一个仓，要不要拆开。
> 方法：先按外部判据对齐，再用本仓实测数据代入，最后给可执行方案与触发条件。
> 结论先行：**暂不物理拆仓**；用 partial clone + sparse-checkout 解决代码侧体积，
> 拆仓方案写全但设触发条件。

## 一、实测账（先看数字，不谈感觉）

| 组成 | 体积 | 占比 |
|---|---|---|
| `packages/write`（内容 + 工具） | 170.9 MB | 35.5% |
| `.git` | 90.3 MB | 18.7% |
| `bundles/`（旧三仓历史包） | 45.1 MB | 9.3% |
| `vendor/`（cordis 运行时 + 词表） | 5.2 MB | 1.1% |
| `output/`（不入库） | 4.9 MB | 1.0% |
| 合计 | 482.1 MB | |

`packages/write` 里 2349 个 md、491 篇正文、449 万字；Python 代码 261 个文件、约 2.4 万行。

两种 clone 的实测（本机 file:// 协议）：

| 方式 | 工作区 | `.git` | 耗时 | 备注 |
|---|---|---|---|---|
| 完整 clone | 238 MB | 89 MB | 3.6 s | 本地快，远程取决于带宽 |
| `--depth=1` | 149 MB | 89 MB | 3.8 s | **浅克隆不减体积**，只减历史 |
| `--filter=blob:none --no-checkout` | 0 | **222 KB** | — | Gitee 支持 filter，实测通过 |
| `--filter=blob:none --sparse` + 代码目录 | **8.0 MB** | 含在内 | — | 见下方能力边界 |

`--depth=1` 是常见误解：它只截断历史，当前版本的全部 blob 仍要拉。真正省体积的是
`--filter=blob:none`。

## 二、外部判据（四条，带来源）

| # | 判据 | 来源 |
|---|---|---|
| 1 | monorepo 适合 2–15 人、强协作、跨项目需要原子提交、部署 5–20 次/周；polyrepo 适合 15+ 人、团队自治、50+ 次/天 | Cloud Kiln 的 Terraform 决策表 |
| 2 | **规模问题在 50+ 工程师、数百个包时才出现**；小团队遇不到 | DevTools.day 2025 指南 |
| 3 | 真正的问题不是「monorepo 还是 polyrepo」，是**你更愿意承担哪种协调成本**；中间地带先选 monorepo，「拆比合容易」 | Oamari 的决策树 |
| 4 | submodule 是**链接**（父仓小、版本锁定清晰、需 init）；subtree 是**拷贝**（clone 一把梭、父仓变大）。大而稳定 → submodule；小而常改 → subtree | Medium / OpenIllumi 对比；GitLab CI 原生支持 submodule 的 `GIT_SUBMODULE_STRATEGY`，subtree 无内建支持 |

三条能直接用的推论：

1. **按「模块」拆是错的动机**。本仓的模块边界已经用 `ports/` 与 `contracts/` 做完了，
   物理拆仓不会让边界更清楚，只会让改动跨仓。
2. **按「生命周期」拆才对**：内容天天改、代码很少改，这是唯一有物理意义的切面。
3. 拆仓省下的不是总字节，是**某一侧的 clone 成本**。要问的是「谁在 clone 哪一侧、多频繁」。

## 三、代入判据

| 判据 | 本仓实测 | 指向 |
|---|---|---|
| 团队规模 | 1 人 + AI | monorepo |
| 部署节奏 | 无服务部署，只有版本发布（peasy 独立、ai-dacao 1.0.0） | monorepo |
| 跨项目原子改动 | 改契约要同时动 `contracts/` 与 `stack/`，一次提交最省 | monorepo |
| 模块边界 | 已由 ports + contracts 定义 | 不需要物理拆 |
| 内容 vs 代码的变更频率 | 内容日均改动多次；代码按批次改 | **这是唯一值得拆的切面** |
| 谁在 clone | 1 人本机（3.6 s）；未来协作者/CI（远程，取决于带宽） | 收益方目前不存在 |

第四条与第六条合起来说明：**拆仓的收益方是「未来的协作者与 CI」，而这批人现在不存在**；
而成本（跨仓提交、CI 初始化、路径约定）今天就发生。

## 四、三个方案

### 方案 A　不拆，用 partial clone（推荐，现在就能用）

```bash
# 代码侧工作（改 stack / contracts / ports，跑契约与冒烟）
git clone --filter=blob:none --sparse --depth=1 https://gitee.com/siwpan98/ai-dacao
cd ai-dacao
git sparse-checkout set --skip-checks \
  stack tools contracts ports adapters app main.py pyproject.toml README.md CHANGELOG.md \
  vendor eval data packages/paixu packages/write/tools packages/write/package.json
# → 8.0 MB（完整 clone 是 238 MB）
```

能力边界（实测）：

| 能做 | 不能做 |
|---|---|
| 改代码、读契约与端口 | `main.py status`（缺 `packages/write/PKM/index.json`，那是派生缓存，需 `npm run pkm:build`） |
| `tools/contract_selftest.py`、`contract_smoke.py` | 内容门 `check`（要读正文与设定，那些没检出） |
| `migrate_data --check` | `pipeline`（依赖 status 与内容门） |

所以 A 的定位是**代码侧轻量工作**，不是「替代完整 clone」。日常写作与全链验证仍用完整检出。

零迁移成本：不移动任何文件，不改任何路径。缺点是每人要记两条命令，写进 README 即可。

### 方案 B　内容仓独立（写全，但设触发条件）

如果将来要做，这是唯一值得做的拆法。

**边界**

| 去处 | 内容 |
|---|---|
| 新仓 `dacao-content` | `packages/write/{书名}/正文/`、`设定/`、`零件库/`、`通用模板包/`、`点子库/`、`格物录/` |
| 代码仓保留 | `packages/write/tools/`、`cli.py`、`package.json`、`node_modules` 声明、`PKM/`（派生物，不入库） |
| 挂载点 | `packages/write/content/`（submodule） |

**为什么选 submodule 而不是 subtree**：内容 170 MB、变更频繁但**版本边界清晰**（每次写作是一个
commit）。submodule 是链接，父仓仍 10 MB 级；subtree 会把 170 MB 历史复制进代码仓，
正是当前问题。代价是 clone 需要 `--recurse-submodules`，CI 需要 `GIT_SUBMODULE_STRATEGY`。

**迁移步骤（每步可回滚）**

1. `git bundle create --all dacao-pre-split.bundle` + `verify`（历史保全，铁律）；
2. 新仓用 `git filter-repo --path 'packages/write/*/正文' --path 'packages/write/*/设定' ...`
   抽出内容历史（保留提交历史，不是简单复制）；
3. 代码仓 `git rm -r` 内容目录，`git submodule add` 挂到 `packages/write/content/`；
4. 检查器路径改造：`grep -rn "正文\|零件库\|格物录" packages/write/tools`，
   把相对路径改到 `content/` 下；
5. CI 两个 job 都加 `submodules: recursive`；
6. 验收：`status` / `check --level fast` / `eval` / `pipeline -n 1` / 契约自检，五项全过；
7. 观察两周，再把旧仓设为只读归档。

**风险**

| 风险 | 缓解 |
|---|---|
| `filter-repo` 重写历史，不可逆 | 先 bundle + verify，且旧仓保留一周只读 |
| submodule 指针漂移（本地 vs CI 不同 commit） | CI 显式 check 指针与分支一致性 |
| 检查器硬编码路径漏改 | 迁移前先 `grep` 出全部引用点，做成清单逐条勾 |
| 写作时忘记进内容仓提交 | 在 `write/tools` 加 pre-commit 提示（只提示不阻断） |

**代价（这才是决策关键）**

拆完之后，代码仓从 238 MB 降到约 12 MB——但**天天在写的是内容仓，它仍是 170 MB**。
换句话说：省的是「很少 clone 的那一侧」，而「天天用的那一侧」体积不变。

### 方案 C　回到三仓（明确不做）

改造前的 `write` / `paixu` / `peasy-ai` 三仓，代价是跨仓契约漂移、CI 三套、无原子提交。
这正是 2026-12-04 用一整天合并掉的东西，不回头。

## 五、对比表

| 维度 | A 不拆 + partial | B 内容 submodule | C 三仓 |
|---|---|---|---|
| 代码侧 clone | **8 MB** | 12 MB | 5 MB |
| 内容侧 clone | 238 MB（不变） | 170 MB | 170 MB |
| 迁移成本 | 0 | 2–3 天 + 一次历史重写 | 高（已否决） |
| 日常协调成本 | 记两条命令 | 每次写作进子仓；CI 要 init | 跨仓契约漂移 |
| 原子提交 | 保留 | 丢失（内容与代码分属两仓） | 丢失 |
| 可逆性 | 随时 | 需 bundle 回滚 | 需 bundle 回滚 |

## 六、触发条件（什么时候必须拆）

写死，避免以后凭感觉反复讨论：

1. **出现第二个真人协作者，且他只改内容不改代码** → 拆（权限与 clone 成本都指向拆）；
2. **代码仓 CI 因体积超时或超配额**（GitHub 建议仓库 < 1 GB，当前 482 MB）；
3. **内容仓需要独立发布或独立授权**（例如把正文单独给编辑/出版社）；
4. **`bundles/` 与内容合计突破 800 MB** → 先清 bundle，再评估拆。

四条都不成立时，拆仓是负收益。

## 七、现在就能做的三件事（成本极低）

1. **`bundles/` 45 MB 移出 git**：它是旧三仓的完整历史包，已经在 Gitee/GitHub 有 tag 与
   release 可追溯。移到 `G:/_archive-ai-dacao/bundles/` 并在 README 写明位置，
   仓库立刻少 45 MB（`.git` 的历史仍在，需要 `filter-repo` 才能真正瘦身，但工作区先减）；
2. **把 partial clone 的两条命令写进 README**，让未来的协作者不用自己摸索；
3. **`PKM/index.json` 的生成步骤明确写进 README**，避免 sparse 检出后 `status` 直接崩。

> 第 1 条要动 git 历史体积就得上 `filter-repo`，那属于「不可逆」动作，需单独确认。
> 只把工作区文件移走、不动历史，是低成本的一半收益。
