---
name: 品类润色
description: 当用户要对某本长篇稿子做逐章润色时使用——说「继续推进」「润色第X章」「推两章」「这一批」「复核」「出件」，或只给一个章号（如 343、344），即使没出现"润色"二字也算。本技能**不绑定任何一本书**：字数下限、括号规则、文风红线、AI 指纹词库、知识库 ID 全部从当前 profile 读取，用 `profile.py use <品类>` 切换；技能内只有三条对所有品类都成立的铁律（不动剧情、不补设定、不回改旧章）与一套四步流程。不适用于：从零创作新章节、改编剧情、写大纲或人物小传。
trigger: 用户要求继续推进/润色/复核某本长篇的章节，或只给出章号；当前项目已有 profiles/<品类>/profile.json
---

# 品类润色

> 这是一个**与书无关**的技能：它只写「怎么润」，不写「这本书是什么规格」。
> 包的入口在 `packages/methods/通用润色包/`；品类差异在 `profiles/<品类>/profile.json`。

## 通用铁律（三条，所有品类都成立）

1. **只润语言，不动剧情**：事件、人物、因果、数字口径、专名一律不改。
   原稿自相矛盾只报备，不擅自统一。
2. **不补实设定**：不许新增制度、统计、专名、伏笔、姓氏、地名、工价。
   已有章节越多，撞车风险越大——具体章数看 profile，不要猜。
3. **不回改旧章**：发现问题只记入 `docs/06-实战教训60条.md`（或本品类的 lessons），
   用于避免再犯，不改已交付的章节。

> 第四条「不按章号/标题推断卷的规模与收束」也通用：**只报具体章号**。
> 这条不是品类参数，是防漂移纪律。

## 品类参数（**不在本页写死**）

下表全部从 `config.json`（由 `profile.py use <品类>` 生成）读取。
本页不写任何具体数值——**写了就等于把一本书的规矩安到所有书上**。

| 参数 | 来源字段 | 影响 |
|---|---|---|
| 每章汉字下限 / 目标带 | `min_han` / `target_han` | `count.py` 判定、`brief.py` 算扩写量 |
| 是否禁全角括号 | `forbid_fullwidth_paren` | `count.py` / `gate.py` 的 HARD |
| 文风红线（句长/长句比/段长/短段连用） | `style` | `style.py` / `gate.py` |
| 健康度阈值（CV/短句/单调） | `quality` | `gate.py` SOFT |
| AI 指纹参数与本书腔 | `deslop` | `deslop.py` |
| 声纹下限 | `voice` | `voice.py` |
| 章末钩子规则 | `endhook` | `gate.py` INFO |
| 知识库 ID | `kb_id` | `build.py --upload` |
| 工作目录 | `src_dir` / `draft_dir` / `out_dir` / `report_dir` | 全部工具 |

**先确认当前品类**：

```bash
python tools/profile.py list          # 有哪些品类
python tools/profile.py use <品类>    # 切过去（会重生成 config.json）
```

没切就动手 = 用上一个品类的规矩润这本书。

## 加载机制

- description 就是触发条件：会话启动只加载 name+description，判断相关才读本页。
- 加载是**会话级**的，上下文一压缩就丢；每开一批先 `use_skill("品类润色")`。
- `python tools/skills.py` 可体检 description 能不能被触发。

## 四步流程（每批走一遍）

```bash
cd packages/methods/通用润色包

# 0 确认品类（新项目先接入，见下节）
python tools/profile.py list && python tools/profile.py use <品类>

# 1 动笔前：出情报卡（必须）
python tools/brief.py <章号> --write
#    看 brief/ch<章号>.md：事实清单、数字清单、缺口、与前文重复
#    人工补：缺口栏、矛盾栏、本章要补的实内容

# 2 写：按情报卡的长句重组，不照原稿句读扩写
#    写进 config.json 的 draft_dir

# 3 验收
python tools/gate.py --start <起> --end <止>     # 硬门槛 + 软告警 + 文风卡 diff
python tools/earcheck.py <章号>                   # 耳校：念得顺不顺
python tools/deliver.py <起> <止>                  # 生成交付说明骨架
```

## 质量门读法

- `HARD` 失败 → 不许出件，不许 `--force`。
- `SOFT` 告警 → 判断是不是**本品类特征**（阈值来自 profile），是就记一笔，不是就改。
- 文风卡 diff 偏离 >30% → 检查是不是又照原稿句读扩写了。

## 接一个新品类（三步）

```bash
cp -r profiles/_template profiles/<品类>     # 1 复制模板
# 2 填 min_han 等（必填项缺失会被 use 拒绝）
python tools/profile.py use <品类>            # 3 切换并自检
bash tools/selftest.sh
```

参数怎么定见 `profiles/_template/README.md`：**平台规则 + 本品类 30+ 章实测**，
不要抄 `profiles/shushan/`（那是《凡人登天路漫漫》一本书的基线）。

## 参考资料

| 文件 | 用途 |
|---|---|
| `docs/02-技法库.md` | 十六种补法（补声纹、补断章、五感配比等） |
| `docs/06-实战教训60条.md` | 60 条踩过的坑 |
| `docs/09-去AI味与指纹词表.md` | 六级指纹、平台背景 |
| `docs/12-先出情报卡再动笔.md` | 本轮核心方法 |
| `docs/20-多项目配置分层.md` | 品类参数分层机制 |
| `profiles/<品类>/stylebook.json` | 该品类的文风基线 |
