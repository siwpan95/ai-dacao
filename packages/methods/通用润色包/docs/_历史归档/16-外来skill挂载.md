# 16 · 外来 skill 怎么挂上、挂上之后怎么提炼（v5.8）

## 一、先纠正上一轮的错误

上一轮我把截图里的**显示名**（"知识库炼金炉（高级整理、去重、溯源、总结、识别低质量等）"）当成注册名传给了 `use_skill`。这是错的：显示名是给人看的标题，注册名是 frontmatter 里的 `name`（英文 slug）。你的批评成立。

但把名字改对之后，问题没有消失：

```
use_skill(name="knowledge-alchemy")   → Error: unknown skill
find / -iname "*knowledge-alchemy*"   → 0 条
```

所以是**两个独立的问题叠在一起**：

| 问题 | 现象 | 责任 |
|---|---|---|
| 名字不对 | 传显示名 → unknown | 我的错，已改 |
| 文件没下发 | 传 slug → 仍 unknown，全盘搜不到文件 | 平台侧未同步到沙箱 |

沙箱 `/root/.skills` 里始终只有 9 个条目：8 个官方 + 信息收集 v3.0。你列的这 9 个 slug，一个都不在其中。

## 二、三条挂载路径

### A. 一键挂载（推荐）

```bash
bash tools/skillmount.sh <你的skill包.zip>
```

脚本做四件事：解包 → 拷进 `/sandbox/workspace/skills/` → 逐个 `ima_skill_create` 注册 → 跑触发体检。注册成功后 `use_skill` 就能叫到。

### B. 目录直放

```bash
cp -r <解开的技能目录> /sandbox/workspace/skills/
ima_skill_create -d /sandbox/workspace/skills/<目录名>
```

### C. 等平台注入

平台在会话启动时把 available_skills 注入上下文。新装技能若要有 L1 描述常驻，通常需要重开会话。这条不可控，不如 A、B 稳。

## 三、挂上之后怎么提炼

`tools/skillintake.py` 只问两件事，不问"它好不好"：

1. **它把哪件事的纪律写死了**（内核）——从 description、正文骨架、脚本清单里读；
2. **本包哪一环缺这个**（对接点）——对照本包已有工具，判断"已有不接／空档可接"。

```bash
python3 tools/skillintake.py --zip skills.zip --out docs/intake.md
```

输出是一张表，每个 skill 一段：描述、触发、正文骨架、脚本、能力命中、本包现状、接不接。

判断标准只有一条：**本包已经有等价物就不接**。接进来的是纪律，不是功能——功能重叠只是让包变胖。

## 四、对你列的 9 个的预判

名字已经很说明问题，先按名字预判（拿到原文再核）：

| slug | 它大概写死了什么 | 本包对接点 | 预判 |
|---|---|---|---|
| `extract-book-skill`（榨干一本书） | 分块精读 → 结构化提炼 | brief.py 事实卡 | 同类，看它拆得是否更细 |
| `knowledge-alchemy`（炼金炉） | 语义去重四步判据、四维扫描 | semidup.py | **已提炼，值**（读过公开文档） |
| `reference-verification` | 逐条核验引用能否落到真实源 | brief 数字出处表 | 可加深：核"数字有没有串" |
| `literature-deep-reading`（SCI精读） | 11 板块固定清单 | deliver.py 六段 | 可能补"局限/创新点"两栏 |
| `opcunion-bookfree-ima`（写书出版） | 出版级 Word：版心、目录、页眉 | build.py docx | 核排版，不改 |
| `structured-academic-writing-master` | 长文结构化（论点—证据—结论） | 交付说明/长评 | 可能有用 |
| `知识库智能整理大师` | 分类、标签、归档规范 | 入库命名 | 弱相关，看规范 |
| `公众号爆文写作` | 标题、开头钩子、转化 | docs/02 技法十五（断章） | 可能补"章末钩子"写法 |
| `合同审查` | 条款风险清单 | —— | 不接（除非签授权合同） |

## 五、一句话

名字对了才谈得上触发；文件在沙箱里才谈得上加载。这两件事都解决了，`skillintake.py` 一跑就知道哪个值得接——不用我猜。
