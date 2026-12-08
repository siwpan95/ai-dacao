# methods 方法论包 · 工具地图与可用性报告

> 实测时间：2026-12-07 ｜ 环境：Linux / Python 3.12.13 / python-docx 1.1.2
> 包位置：**`/sandbox/workspace/`（2026-12-07 已迁移为标准布局，四包与 `METHODS.md` 平铺在工作区根）**
> 规模：146 份 md｜44 个 py｜6 个 sh｜2 个 html，共 220 个文件

---

## 一、一句话结论

**四类资产全部可跑：三套静态校验 + 一套 22 项自检全通过，生成器与质量门都能真出结果。**
唯一需要注意的不是"能不能用"，而是**目录布局**——这套包假设"包目录的上一级就是工作区"，当前解压位置让这个假设偏了一层（详见第五节）。

---

## 二、资产结构（谁管哪一段）

| 资产 | 角色 | 入口 | 核心工具 |
|---|---|---|---|
| **通用模板包**（993K，26 份 md） | **骨架**：立项→大纲→世界观→人物→文风→节拍→章纲→连载→合规 | `通用模板包/00-总档与SOP.md` | `tools/check_package.py`、`tools/polish/`（6 工具）、`tools/procedural/`（5 脚本） |
| **零件库**（657K，23 份 md） | **填充**：制度/机制/地理/历史四类可复用零件 + 10 份装配体 | `零件库/01-零件总台账.md` | `check_parts.py`（29 件字段校验）、`check_assembly.py`（16 项装配 linter）、`build_edges.py`（生成咬合索引） |
| **horror-motif-lab**（970K，21 份 md） | **创意**：32 母题 × 5 温度 × 6 模式，压力生成公式 | `horror-motif-lab/README.md` | `tools/generator/gen.py`、`tools/lint/check_docs.py`、`tools/lint/blind_rank.py`、`tools/horror_lab.html`（单文件工作台，零依赖） |
| **通用润色包**（651K，70+ 份 md） | **兜底**：硬门槛 + 耳校 + 去 AI 指纹，整条逐章流水线 | `通用润色包/SKILL.md` · `README.md` | `profile.py`→`brief.py`→`gate.py`→`earcheck.py`→`deliver.py`，另有 `count / style / deslop / voice / semidup / metrics / stats / materials / firstpass / pack` |

**唯一入口**：`METHODS.md`（注册表 + 三条路径 + 校验命令一览，200 行，先读这页）。

---

## 三、三条路径的落地命令

### 路径 1 · 开新书（骨架 → 填充 → 成稿 → 兜底）
```
01 立项定位 → 09 立项书 → 02 大纲 L1/L2/L3 → 10 节拍表+黄金三章
→ 03 世界观圣经 → 04 人物卡 → 05 文风卡+500字试写 → 02 大纲 L4 章纲
→ 取零件（01 台账 → 02/03/04/05 四类）→ python 零件库/check_assembly.py
→ 06 连载护航 → 11 合规体检 → 润色兜底
```
最小交付集：一句话故事 + L2 三幕 + L3 第一卷表 + 圣经核心设定 + 主角卡 + 文风卡 + 前三章。
需要压力张力时并行：`gen.py gen` 出候选 → `blind_rank.py` 盲评排序。

### 路径 2 · 已有原稿逐章润色（最常用，六步）
```bash
cd 通用润色包
python3 tools/profile.py list && python3 tools/profile.py use <分类>   # 0 确认品类
python3 tools/brief.py <章号> --write        # 1 情报卡（动笔前必须）
                                             # 2 按情报卡骨架写，不照原稿句读扩写
python3 tools/gate.py --start A --end B      # 3 硬门槛（HARD 失败不许交）
python3 tools/earcheck.py <章号>             # 4 耳校
python3 tools/deliver.py A B                 # 5 出件
```

### 路径 3 · 写崩求诊
先定位崩在哪层，只回退那一层：节奏→`02`；设定矛盾→`03`；配角工具人→`04`；AI 味→`05`+`deslop.py`；卡文→`06`；伏笔收不回→`06` 伏笔账本。

---

## 四、可用性实测（本次真跑）

| 项 | 命令 | 结果 |
|---|---|---|
| 模板包完整性 | `python3 通用模板包/tools/check_package.py` | **PASS**（0 ERROR / 0 WARN，39 条防回归断言、1409 处文件引用、734 条路径） |
| 零件合法性 | `python3 零件库/check_parts.py` | **PASS**（29 件，0 ERROR / 0 WARN / 45 INFO） |
| 装配咬合 | `python3 零件库/check_assembly.py` | **PASS**（10 装配体，0 ERROR / 2 WARN / 37 INFO，2-way 覆盖 17/128=13.3%） |
| 母题库文档 | `python3 horror-motif-lab/tools/lint/check_docs.py` | **1 WARN**（`17_跨品类分布与缺口.md` 未在 00 号登记为孤儿件）；0 FAIL |
| 母题生成器 | `python3 gen.py gen -m 在册 -t 系统型 --seed 202` | **正常出卡**（R 规程 3 条 / e₁ 一错 / I 三级阶梯 / 同 seed 同卡） |
| 润色包自检 | `bash 通用润色包/tools/selftest.sh` | **22 项全 PASS，exit 0**（含 count/style/gate/deslop/voice/brief/deliver/earcheck/semidup/stats/materials/pack 能力自测） |
| 质量门 | `python3 tools/gate.py --start 910 --end 910` | **正常判红**：`✗ 汉字476<3000`、`✗ 段长29.8<45`，并给 ◈ 目标带差距与 ◇ 章末钩子判型 |

---

## 五、四个必须知道的坑（已实测确认）

1. **目录布局（已修复）**
   ~~`tools/paths.py` 规定 `WORKSPACE = 包目录的上一级`，原解压位置让 WORKSPACE 偏到 `methods/methods`。~~
   **2026-12-07 已把四个包移到 `/sandbox/workspace/` 下，现在 `WORKSPACE = /sandbox/workspace`**，`profile.py use` 展开结果为：
   - `src_dir = /sandbox/workspace/uploads`（正好是上传目录）
   - `draft_dir = /sandbox/workspace/draft`
   - `report_dir = /sandbox/workspace/reports`（已创建）
   - `out_dir = /sandbox/workspace`（**成品仍落在工作区根**，见下方待定项）
   - `upload_script = /sandbox/workspace/skills/ima-knowledge/scripts/upload_file.py`（**该文件真实存在，上传链路已通**）

2. **`upload_script`（已修复）**
   迁移后该路径正好落在 `/sandbox/workspace/skills/ima-knowledge/scripts/upload_file.py`，实物存在，`build.py --upload` 可直接用；若换环境仍可改 `config.base.json` 的 `upload_script`（支持 `${WORKSPACE}` 占位）后重跑 `use`。

3. **horror 的 lint 必须在包内跑**
   `check_docs.py` 用相对路径 `docs`，在仓根跑会报"目录不存在"。正确姿势：`cd horror-motif-lab && python3 tools/lint/check_docs.py`。

4. **润色包首次跑 selftest 可能假报警**
   第一次跑曾出现"有红项"但 22 项全 PASS；再跑即 `exit 0`、提示"全部通过，可以开工"。**以退出码与逐项 PASS 为准，不以末行文案为准。**

---

## 六、风险纪律（从包内文档提炼，写作用得上）

- **HARD 失败不许出件、不许 `--force`**；SOFT 告警先判"是不是本品类特征"。
- 铁律三条：只润语言不动剧情；不补实设定；不回改旧章（问题只记 `docs/06-实战教训`）。
- 指标只报、由人判：放宽基线 / 调 `target` 必须**使用者点头**，AI 不得自调。
- 校准必须用"平台规则 + 本品类 30+ 章实测"，**不要抄 `profiles/shushan/`**（那是一本书的基线）。

---

## 七、待定项与下一步

### 两个待你点头的小事

| 项 | 现状 | 建议 |
|---|---|---|
| `out_dir` | `${WORKSPACE}`，成品（docx/交付说明）会落在工作区根 | 改成 `${WORKSPACE}/out`，成品集中；只动 `profiles/shushan/profile.json` 一行 + 重跑 `use`。包默认如此，故未擅自改 |
| `uploads/methods.zip.txt` | 1.4 MB 压缩包留在原稿目录，`extract.py` 会扫到（认不出章节但占位） | 移到 `output/` 或删除（**删除需你确认**） |

### 下一步

| 选项 | 说明 |
|---|---|
| B. 走路径 2（推荐） | 给我原稿（哪本书、哪几章）→ `use <分类>` → 出情报卡 → 改写 → gate |
| C. 走路径 1 | 从立项开始开新书，按 01→09→02→10 逐个填并过门 |
| D. 只做校验体检 | 全链路校验已跑完，见第四节 |

---

## 八、迁移记录（2026-12-07）

| 动作 | 结果 |
|---|---|
| `methods/methods/{四包, METHODS.md, README.md, .gitattributes}` → `/sandbox/workspace/` | 226 个文件全部就位，`methods/` 空壳已删 |
| `profile.py use shushan` 重新生成 `config.json` | 五个路径全部指向 `/sandbox/workspace/*` |
| 四包校验复跑 | 模板包 PASS ｜ 零件库 0E/0W ｜ 装配 0E/2W ｜ 母题文档 0 FAIL/1 WARN |
| 润色包 `selftest.sh` | 22 项全 PASS，`exit 0`，"全部通过，可以开工" |
| `brief.py 910` + `gate.py --start 910 --end 910` 冒烟 | 情报卡正常出（原稿 273 汉字），gate 正确判红并给目标带差距 |
| `reports/` | 已补建（原包未带） |

**已知无害缺口**：`METHODS.md` 三处指向包外 `../../docs/GENRE-MATRIX.md` 等，这些文件打包时未包含，属文档引用缺失，不影响任何工具运行。
