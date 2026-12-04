# AI大操练（ai-dacao）技术尽调报告（v1.1 修订版）

> 修订：2026-12-04 二次取证。v1.0 锚点 `a8d69a6`（21 提交），本版锚点 **`456523c`（22 提交）**，最新提交「docs: 归档三份外部尽调并交叉分析；修退出码/mount就绪/rollback」。下方保留 v1.0 全文，凡与本章冲突处以本章为准。
> 证据分级新增〔⑤〕＝仓库维护者本轮口头确认（未经本次源码复现）；其余〔①自述〕〔②源码〕〔③外部〕〔④推断/未核实〕不变。

## 零、v1.1 勘误与状态变更

### 0.1 二次取证结果

本次重新读取仓库主页、`main.py`、`stack/main.py`、`backend.py`、`model_store.py`、`cordis.yml`、`docs/` 与 `vendor/cordis/src` 树页。git clone / raw / zip / commit 页依旧 403 或跳登录；`vendor/cordis/src` 目录路径可见，但文件清单被登录拦截，`context.py` 是否存在未独立确认〔⑤〕。docs/ 下为 5 个 md，未见「三份外部尽调」独立文件名（可能位于 docs/references/ 子目录或页面缓存未刷新）〔④〕。

### 0.2 逐条状态表

| 项 | v1.0 判断 | v1.1 状态 |
|---|---|---|
| A1 / 换机需同级 allin | 启动失败风险 | **已缓解**：仓内 `vendor/cordis` 已修〔⑤〕；CORDIS_SRC 探测逻辑未变〔②〕，显式覆盖仍建议保留 |
| B2 / `sleep(0)×32` | 无超时让步 | **已修主症、未除根**：改为 3s deadline + 属性存在性轮询 + 失败抛 `RuntimeError("服务未就绪: ...")`〔②〕；判据仍是 `getattr(ctx,name) is not None`，不是 Cordis ACTIVE 状态或 `inject` 依赖声明〔④〕 |
| B3 / 全命令 return 0 | CI 必假绿 | **CLI 层已修**：`0` 成功 / `1` 判据失败 / `2` 工具或环境错误；`pipeline` 按 `state.ok` 返回 1，`bench` 透传 returncode，`status` 校验服务数 + peasy.available + span.ok〔②〕。**未复核**：`write_service.kb/check_world` 的 subprocess returncode 是否同步检查〔④〕 |
| B1 / `AI_DCAAO` 拼写 | 兜底永不生效 | **已修**：报错文案现为 `AI_DACAO_NATIVE_ENDPOINT`〔②〕。残留：`NativeBackend.__init__` 仍只收构造参数，CLI/环境无从注入 endpoint〔②④〕 |
| B5 / `pickle.load` | 任意代码执行 | **仍有效**：`load_current()` 直接 `pickle.load`，加载时无比对 meta.sha256、无签名〔②〕。用户确认仍有效〔⑤〕 |
| B6 / rollback 按文件名排序 | 同秒多版本错回滚 | **主路径已修、兜底残留**：现优先按 `meta.parent` 回溯 `versions/peasy-{parent}.pkl`，仅当 parent 缺失或文件不存在才退回 `versions[-2]` 排序〔②〕。故「仍有效」成立，但形态变为**兜底分支 + 加载不校验 sha256**；同秒多版本且 parent 链断裂时仍会错回滚〔②④〕 |
| A8 / B9 / `F:/models/...` | token 校验静默关闭 | **仍有效**：`cordis.yml` 的 `span.tokens` 仍为 `F:/models/deepseek-r1-1.5b-tokenizer.json`〔②〕 |
| 4.4 / route 分支 | v1.0 代码块写反 | **勘误**：实证为 `confidence < escalate → escalate`，`else → review`；v1.0 第 185 行代码块误写为 `action = "review"`，以本版为准〔②〕 |
| 锚点 | a8d69a6 | **已前进**：HEAD=`456523c`，22 提交〔②〕。所有 v1.0 结论按「a8d69a6 时点快照」使用 |
| 4 章 / 质量标签 | P1 未实现 | **需复核**：`docs/PEASY_REVIEW.md` 末次提交为「feat: 质量标签第一轮（600 样本/四模式/hybrid best）+ top 选样」〔②〕，但正文未读到，A5「provenance → accept 恒为 0」是否已缓解不能断言〔④〕 |

### 0.3 关于「2k–5k 样本 + TextCNN」这条建议的归属澄清

这条建议**不在 v1.0 报告里**。v1.0 第四章写的是「534 参数线性分类器或约 19k MiniMLP、训练 601 条」〔①〕，P1-2 的建议是「人写语料补到 ≥1000 条 + 分组 CV（GroupKFold）」，全文未提 TextCNN、未提 2k–5k。仓库最新提交归档了「三份外部尽调」〔②〕，该建议应来自其中另一份〔④〕。

以你给的实测「601 条 + linear 强于 MLP」为准，修正后的判断是：

- 601 条量级下，线性 + 哈希特征的低方差本来就该赢过 MLP/TextCNN；换更深模型当前**没有收益**，只会放大过拟合与 CV 抖动。
- 「先扩样本再换模型」的顺序不算错，但 **2k–5k 不是当下动作**。当前瓶颈是标签信号（A5 的 provenance 死结）与切分口径（无分组随机 5 折），不是容量。
- 修正后的路径：先做硬门 pass/reject 标签 + 分组 CV → 在固定留出集上复测 linear 是否仍够用 → 只有当样本按来源分组扩张后 linear 出现明确欠拟合，才评估 TextCNN，且必须与 linear 同折对比，不预设它更强。

### 0.4 「本轮已修复部分」的边界

提交标题与源码共同确认修了：退出码、mount 就绪等待、rollback parent 链、native 变量名、vendor/cordis〔②⑤〕。**未修或未确认**：F:/models 默认路径、pickle 加载校验、rollback 兜底分支、服务层 returncode、resume 无指纹/无锁/无原子写、provenance 标签、native 实体、CI、npm 门禁接入〔②④〕。用户未指明「部分」具体范围，以上按实证列出，不代填。

## 摘要

结论一：这是一个**可运行骨架，不是生产系统**。HANDOFF.md 原文即写「状态：可运行骨架，不是生产完成品」〔①〕；源码实证支持这一判断——mount() 用 32 次 `asyncio.sleep(0)` 代替真正的依赖等待，服务之间靠 `ctx.write` / `ctx.paixu` 属性直接互取，没有声明 inject 依赖〔②〕。

结论二：架构是「薄编排层 + 厚子包」。stack/ 只有 6 个服务类加一份 id 白名单，真正的逻辑在 packages/write（资产与 PKM 索引，事实源）、packages/paixu（生成/训练/评审）、packages/peasy-ai（easy_ai 自研分类器）〔②〕。数据流向是单向的：write → paixu → peasy → pipeline/evolve，span 与 check 作末端硬门。

结论三：自研 AI 的定位是「大模型前的小过滤器」，不是模型。STATUS_REPORT 自评通用多模态 0.3/10、垂直文本分类 2.5/10；模型为 534 参数线性分类器或约 19k 参数 MiniMLP，训练数据 601 条〔①〕。最新提交 a8d69a6 的 5 折 CV + 级联路由（peasy 快筛 / native 兜底）已落到源码：`route()` 按 accept=0.75 / escalate=0.55 输出 fast_accept / review / escalate 三动作，而 NativeBackend 仍是「未配置即不可用」的占位实现〔②〕。

结论四（v1.1 修订）：接手第一风险已从「Cordis 找不到」降级为「静默降级」。仓内 `vendor/cordis` 已修〔⑤〕、同级 allin 不再是硬前提；但 cordis.yml 的 span tokenizer 仍指向 `F:/models/...`、HANDOFF 验收命令仍跑在归档 venv `G:/_archive-ai-dacao/paixu/.venv` 上〔②〕。换机第一步改为：确认 vendor 就位 + 显式 `AI_DACAO_TOKENIZER` + 重写 HANDOFF 验收段。

结论五：闭环目前是「记录型进化」。evolve 只把 select 的角色计数写成 action 存进 `output/pipeline/evolution.json`（保留最近 50 条），不改权重也不改配置；SELF_EVOLUTION.md 自承这一点〔①②〕。P1 清单（质量标签、≥1000 条语料、校准、双 provider 契约）才是真正决定这个项目能否继续演进的部分。

取证时间：v1.0 为 2026-12-04 17:30–17:33，v1.1 二次取证为同日稍后（Asia/Shanghai）。版本锚点：v1.0 = `a8d69a6`（21 提交）；**v1.1 = `456523c`（22 提交）**「docs: 归档三份外部尽调并交叉分析；修退出码/mount就绪/rollback」；`3394e4f`、`4ddffe2` 仍只由页面提交列表旁证，commit 页跳登录未打开。提交密集，任何快照都可能已前移；接手先 `git log --oneline -30` 对齐 HEAD。

## 一、取证说明与证据分级

本报告的全部结论都按四类证据标注，读者可据此判断哪些能直接信、哪些要自己复现。标注含义如下：〔①〕仓库页面 / README / docs / HANDOFF 的自述陈述，未经独立运行复现；〔②〕本次实际读到的源码或文件树实证；〔③〕联网取得的外部背景资料（协议、框架、Git 文档），与本仓事实分开；〔④〕基于①②的推断，或明确无法核实的部分。

### 成功与失败的入口

表1：blob 页面是唯一稳定的源码入口，raw/clone/archive 全部被拒

| 入口 | 结果 | 拿到什么 |
|---|---|---|
| git clone https://gitee.com/siwpan98/ai-dacao.git | 403 | 无 |
| /raw/master/ 任意文件（main.py、README.md、docs） | 403 policy_default_denied | 无 |
| /repository/archive/master.zip | 403 | 无 |
| 仓库主页 | 成功 | README 结构、提交标题、LICENSE=MIT-0 |
| /blob/master/<file> | 成功 | main.py、registry.py、cordis.yml、5 个服务类、pyproject.toml、benchmark_backends.py、backend.py、model_store.py、neural.py 片段 |
| /tree/master/<dir> | 成功 | stack/、stack/services/、bundles/、peasy-ai/、easy_ai/ai/ 文件树 |
| /commit/a8d69a6 | 重定向到 Gitee 登录页 | 无 diff，提交内容只由文件末次提交标题旁证 |
| stack/main.py 整文件 | 失败 | 仅拿到 CORDIS_SRC 探测与 mount() 关键片段 |
| docs/RETROSPECTIVE.md、PEASY_REVIEW.md、docs/references/ 正文 | 未取到 | 仅知文件存在 |
| bundles/*.bundle 内容 | 未读取 | 只知文件存在、自述 verify 通过 |

直连 curl 对 raw、主页、zip 均返回 `{"status":403,"reason":"policy_default_denied"}`，属于平台侧策略拦截，不是仓库私有。blob/tree 走的是渲染后页面，因此能读到源码正文，但长文件存在截断（例如 pipeline_service.py 只拿到阶段链 docstring、state 写入片段与 resume 判断，阶段列表的完整定义未逐行取到；neural.py 只拿到类 docstring 与向量化片段）。凡涉及「未逐行读到」的地方，本文都写明，不补全。

这意味着：本文对 stack/ 层与 peasy 路由层的判断是源码级可靠的；对 paixu 内部训练/评审实现、write 的 npm 门禁、bundles 内历史，只有文件树与自述级证据，接手时需要自己打开复核。

### 版本锚点与时间敏感性

页面显示 HEAD 提交为「4分钟前」「6分钟前」（不同页面抓取时刻不同），21 次提交、master 单分支、标签 0。可见提交轨迹（〔①〕提交列表 + 文件树末次提交列）：初始整合「feat: AI大操练三合一初始整合（唯一入口 + Cordis 栈）」→「fix(env): CORDIS_SRC 改同级 allin 探测消除 G 盘硬编码；sync_check 补 git PATH 兜底」→「docs: 归档大模型资料 + 自研AI进化环 v0（evolve 阶段）」→「chore: 收束缺口（Cordis vendoring/独立 venv/tokenizer 缓存/span 提速/review 阶段）」→「feat: 模型注册/晋升/回滚（P0）+ 进化路线与升级清单」→「feat: review/select 统一判定 + temperature 校准；盘点 peasy 现有算法」→「chore: 新仓转公开；旧三仓 bundle 收入仓内 bundles/」→ HEAD a8d69a6。

这条轨迹本身是有信息量的：作者是在按 HANDOFF 的「下一阶段建议」逐条销账（vendoring → venv → review/select/evolve → 5 折 CV + 路由），说明项目仍处于高频迭代期。接手者应先 `git log --oneline -30` 确认 HEAD 是否仍是 a8d69a6，再决定本报告哪些段落需要重验。

## 二、项目定位与整合背景

这次整合的本质是「把三个已经失去远端的历史仓库，收敛成一个可审计的单入口工程」，而不是功能重构。README 与 HANDOFF 一致陈述：旧 write / paixu / peasy-ai 三仓远端已删除，Gitee 与 GitHub 均复核 404；完整历史以 `git bundle --all` 形式收进本仓 `bundles/{write,paixu,peasy-ai}.bundle`，自述 `git bundle verify` 全部通过〔①〕。文件树实证确认 bundles/ 下确有 write.bundle、paixu.bundle、peasy-ai.bundle 三个文件，末次提交为「chore: 新仓转公开；旧三仓 bundle 收入仓内 bundles/」〔②〕。

### bundle 归档对维护者的真实含义

bundle 是「历史保险」，不是「可运行备份」。按 Git 官方文档，用 `git bundle create full.bundle main` 生成的是自包含包，可克隆到空仓库；而 `old..new` 形式的增量包要求接收方已持有前置提交，`git bundle verify` 正是用来检查这一前提的〔③〕。README 写明是 `--all`，理论上自包含、可从空目录恢复〔①〕，但本次未下载 bundle 实测 verify，这一条属于自述未复现〔④〕。

实际影响有三点。第一，恢复路径只有一条：`git clone bundles/write.bundle recovered-write`（HANDOFF 原文给的正是这条命令）〔①〕；平台侧已无第二副本，bundle 文件本身若损坏或被误删且无其它备份，历史即永久丢失。第二，bundle 是二进制大文件进 Git，后续每次 clone/fetch 都要拖它；README 写「新仓稳定后可删除」，这是一个需要有人拍板的删除决策，删之前必须确认另有冷备〔①④〕。第三，bundle 里的旧仓仍可能含有旧绝对路径、旧 venv、旧 token，恢复出来只能当参考与追溯用，不能直接当运行环境〔④〕。

HANDOFF 还记录了仓外线索：旧本地目录 `G:/_archive-ai-dacao/{write,paixu,peasy-ai}` 完整未删，测试用 venv 在 `G:/_archive-ai-dacao/paixu/.venv`（未入新仓）〔①〕。对换机接手者而言，这些是「只在原作者机器上存在」的资源，等于不存在；真正要带走的只有本仓 + bundle + 一份 Cordis 源码。

### MIT-0 对维护者意味着什么

LICENSE 为 MIT-0（MIT No Attribution，Copyright 2026 siwpan）〔①〕。按 OSI 批准的 MIT-0 正文，被许可人可以不加限制地使用、复制、修改、合并、发布、再许可和出售，且**不要求**在衍生作品中保留版权声明与许可文本；唯一保留的是「AS IS」无担保条款〔③〕。

实操含义：接手者可以私有fork、改名、商用、把 write 的语料或 peasy 的分类器直接嵌进别的商业产品，不需要挂原作者署名，也不需要保留 LICENSE 文件——法律义务上极轻。但两点要注意。其一，MIT-0 不传递任何专利授权之外的额外保证，也不保证仓库内第三方资产（write 的 1,813 篇文档、docs/references/ 归档的大模型资料、vendored Cordis 的 MIT 许可）同样是 MIT-0；vendored Cordis 自带 MIT 许可，混合分发时仍应保留其许可文本〔③④〕。其二，无署名义务也意味着**无上游支持义务与无版本承诺**：没有 tag、没有 release、没有 issue，接手后你就是唯一维护者，版本与变更记录要自己建立〔①〕。

### 整合动机推断

从提交轨迹与 HANDOFF「一个工程、一个入口」的表述推断，整合动机是降低跨仓协调成本：过去 write 产资产、paixu 消费资产、peasy 评生成物，三者分仓导致每次改动要同步三个仓库、三套 venv、三份配置〔④〕。现在统一为 `main.py` 单 CLI + Cordis 配置树，代价是三个子包被塞进同一 Python 路径（`sys.path.insert` 与 `cwd=自包子目录` 的 subprocess 混用），这成为后文若干环境坑的根源〔②〕。

## 三、架构深读：配置树、白名单与服务图

本仓的架构核心是一个很薄的「配置树 → 白名单 → 动态 import → ctx.plugin」四步链路，源码已完整读到，可以逐行说明〔②〕。

### 挂载机制：cordis.yml 只写 id

`stack/cordis.yml` 全文只有 6 条 service 行，每条是 `id` + `config`，没有任何 import 路径〔②〕：

```yaml
services:
- id: write
  config:
    root: packages/write
- id: paixu
  config:
    root: packages/paixu
- id: peasy
  config: {}
- id: evolve
  config:
    out: output/pipeline
- id: pipeline
  config:
    out: output/pipeline
- id: span
  config:
    tokens: F:/models/deepseek-r1-1.5b-tokenizer.json
```

`stack/registry.py` 是唯一的 id→类映射表，白名单外 id 直接 `KeyError("未登记的服务 id: ...")`〔②〕：

```python
SERVICES = {
  "write": "stack.services.write_service:WriteService",
  "paixu": "stack.services.paixu_service:PaixuService",
  "peasy": "stack.services.peasy_service:PeasyService",
  "span": "stack.services.span_service:SpanService",
  "pipeline": "stack.services.pipeline_service:PipelineService",
  "evolve": "stack.services.evolve_service:EvolveService",
}
```

`stack/main.py` 的 mount() 读 yml、对每条走 `resolve(entry["id"]).split(":")` → `importlib.import_module` → `getattr` → `ctx.plugin(cls, config)`。v1.0 时以 `for _ in range(32): await asyncio.sleep(0)` 收尾；**v1.1 实证已改为** `deadline = time.monotonic()+3.0` 的 while 轮询（`await asyncio.sleep(0.01)`），全部 `getattr(ctx,name) is not None` 即返回，否则抛 `RuntimeError(f"服务未就绪: {missing}")`〔②〕。CORDIS_SRC 的解析是 `Path(os.environ.get("CORDIS_SRC") or (_local if _local.is_dir() else _sibling))`，其中 `_local = ROOT/"vendor"/"cordis"/"src"`，`_sibling = ROOT.parent/"allin"/"vendor"/"cordis"/"src"`〔②〕。

这套设计的好处是配置与实现解耦、新增服务只改两处（yml 一行 + registry 一条）、误配 id 立刻报错而非静默；它直接借鉴了作者另一个工程 allin 的 registry 模式（registry.py  docstring 自述「参照 allin registry」）〔②〕。

但有三个结构性弱点，接手时要有预期。第一，**没有依赖声明**：Cordis 原生支持 `inject = ['write']` 这类依赖等待与提供方消失后的自动卸载/重载〔③〕，而本仓六个服务都没用，改用「ctx 上属性 + 固定顺序 + sleep(0) 轮询」。cordis.yml 里 pipeline 写在 span 之前、evolve 在 pipeline 之前，顺序与真实数据流（pipeline 内部再调 write/paixu/peasy/evolve）并不一致，目前能跑是因为服务构造函数只做轻量初始化，重活都在方法里调用〔②④〕。一旦有人把重初始化移进 `__init__`，顺序就会咬人。第二（v1.1 降级）：3s 超时补上了「永不返回」的风险，但就绪判据仍是 **ctx 属性非空**，不是 Cordis 的 ACTIVE 状态；`ctx.peasy` 存在而内部 reviewer 为 None 这类「挂上了但没准备好」仍可能通过〔②④〕。要根治仍需 `inject` 依赖声明或服务自报 ready。第三，CORDIS_SRC 变量算出来之后如何注入 Python 的 import 路径，本次只拿到片段未逐行读到；若它只是被加进 `sys.path` 而 vendor 目录缺失，报错会表现为 `ModuleNotFoundError: cordis` 而非清晰的路径提示〔④〕。

### main.py：唯一 CLI 的命令面

`main.py` 是薄 argparse 壳：先 `await mount()` 拿到 ctx，再按子命令分派。v1.0 时所有命令返回 0；**v1.1 实证退出码语义为 `0` 成功 / `1` 判据失败 / `2` 工具或环境错误**，`pipeline` 按 `state.ok`、`bench` 透传子进程 returncode、`status` 校验服务数与 peasy/span 状态〔②〕。

表2：main.py 子命令到服务方法的映射（源码实证）

| 命令 | 参数默认值 | 实际调用 | 输出形态 |
|---|---|---|---|
| status | 无 | write.summary / paixu.scan / peasy.status / span.check_file | 4 行 print |
| check | 无 | write.check_world() | world_bible_check --human 的 stdout |
| generate | -n 10 --seed 1 | paixu.generate(n, seed) | stdout 最后一行 |
| pipeline | -n 5 --seed 1 --resume | pipeline.run(n, seed, resume) | state 字典 |
| feedback | --role good\|bad --limit 5 | peasy.add_feedback(role, limit) | {added, path} |
| route | --text 必填 | peasy.route(text) | Decision 的 `__dict_` |
| bench | --data 必填 --pretrain output/pretrain | subprocess 调 packages/paixu/tools/benchmark_backends.py | 各后端 CV 表 |

几个实操细节值得记下。`status` 里 span 检查的是硬编码样本文件 `packages/write/零件库/02-制度型零件.md`，不是全库扫描——所以 `cards: 5` 只代表这一个文件的 5 张卡〔②〕。`generate` 只取 stdout 最后一行，paixu 服务内部是 `subprocess.run([sys.executable, "-m", "paixu.textgen", ...], cwd=self.root)`，也就是说子进程的 stdout 被截断成一行，调试信息基本丢失，排错时要直接进 packages/paixu 跑〔②〕。`bench` 是唯一不走 ctx 的命令，直接起子进程且 `cwd=packages/paixu`，所以 `--data` 与 `--pretrain` 的相对路径是相对 packages/paixu 解析的，从仓库根传相对路径容易踩空〔②〕。v1.0 的「全 return 0」已修〔②〕；但 `write_service.kb/check_world` 的 subprocess 是否检查 `returncode` 本次未复核，若仍只取 stdout，check 命令仍可能「脚本失败但退出码 0」〔④〕。CI 建议同时使用退出码并断言 state.ok，双重判据。

### 三个子包的职责边界与数据流

表3：子包职责、读谁、产出给谁（〔②〕源码 +〔①〕README 交叉）

| 子包 | 拥有（事实源） | 读取 | 产出 / 被谁消费 |
|---|---|---|---|
| packages/write | 正文、设定、模板、零件库、PKM/index.json | 自身文件；npm 工具链 | index.json summary → write.summary；扫描结果 → paixu.scan；world-bible 结果 → pipeline/check |
| packages/paixu | textgen、选样、训练脚本、benchmark | write 目录（scan_write）、write 资产 | 生成稿 → review/select → selected.jsonl；模型 → output/models/peasy |
| packages/peasy-ai | easy_ai（neural / backend / model_store / features / calibration） | output/models/peasy/current.pkl、quality.jsonl | classify/route 决策 → pipeline review；Decision → CLI route |
| stack/services | 编排、状态、坐标校验 | 上述三者 | output/pipeline/{state.json, selected.jsonl, evolution.json} |

数据流可以画成一条单向主链：write 的 PKM 索引与零件库是唯一事实源 → paixu 扫描资产并按模板生成 n 条稿 → peasy 对每条稿分类并给三档评审 → select 写出 selected.jsonl → evolve 统计角色计数追加 evolution.json → write 的 world_bible_check 与 span 做末端硬门。feedback 是唯一的反向边：它从 selected.jsonl 挑 role 为 top/audit 的前 limit 条，以 `label = good|bad`、`source = human_feedback` 追加到 `output/labels/quality.jsonl`，供下一轮 train 使用〔②〕。

边界上最需要注意的一点是 **write 是事实源但被跨包硬编码引用**：paixu_service.scan 里写的是 `scan_write(self.root.parent / "write")`，依赖 `packages/paixu` 与 `packages/write` 同级这一布局；write_service 默认 root 又是 `"../write"`〔②〕。也就是说「三子包同级」是隐含契约，改目录结构会静默断链，且没有任何测试覆盖这一点〔④〕。另一处是 easy_ai 的导入：peasy_service 直接 `from easy_ai.ai.neural import NeuralIntentClassifier`，而 peasy-ai 是 `src/easy_ai` 布局〔②〕，意味着 easy_ai 必须已被安装（editable 或进 sys.path），否则 status 会返回 `available: False` 而不是崩溃——这是个「静默降级」设计，好处是 CLI 不挂，坏处是 CI 容易假绿〔②④〕。

## 四、自研 AI 能力专项

peasy-ai 的准确定位是「小样本、可解释、可回滚的文本质量路由器」，不是生成模型，也不是通用意图识别服务。STATUS_REPORT 自评：作为通用多模态大模型约 0.3/10，作为垂直文本分类器约 2.5/10；模型为 LinearTextClassifier（534 参数）或 MiniMLP（约 19k 参数），特征为 char / BPE token / AST / hybrid 哈希，训练 601 条（300 人写 + 300 退化 + 1 条反馈），无预训练、无生成、无多模态〔①〕。SELF_EVOLUTION.md 又给出另一组数字：人写语料仅 74 条、test 15 条，accuracy 在 0.833–1.0 间抖动〔①〕。两组数字口径不同（全量含退化样本 vs 人写子集），接手时应以 `output/labels/` 与训练脚本实际读取的文件为准，不要拿 0.833–1.0 当模型指标对外说〔④〕。

### NeuralIntentClassifier 与特征层

`easy_ai/ai/neural.py` 中 NeuralIntentClassifier 是基于 MiniMLP 的意图分类器，支持 TF-IDF 或 Char-NGram 向量化，`_feature_mode` 控制 char/token/ast/hybrid，`_vectorize()` 调用 `features.combine(texts, mode=..., tokenizer=...)`，向量维度为 `256 + (10 if mode in ("ast","hybrid") else 0)`；`predict_proba` 在 temperature≠1 时走 `calibration.apply_temperature`〔②〕。EVOLUTION_ROADMAP 的 P0 已落地项与之对应：四特征模式、每轮训练评估四模式取验证分最高、模型注册到 `output/models/peasy/{current.pkl, meta.json, versions/}`、候选低于 baseline 不晋升并回载旧模型、`model_store.rollback()` 切回上一版、meta.json 记录 mode/accuracy/candidates/parent/sha256〔①〕。

model_store.py v1.1 二次取证：`load_current()` **仍**从 `current.pkl` 直接 `pickle.load`，加载时不比对 meta.sha256、无签名〔②〕；`rollback()` **已改为**优先读 `meta.parent` 拼出 `versions/peasy-{parent}.pkl`，仅当 parent 缺失或文件不存在才回退到 `sorted(versions)[-2]`，成功后再写回 version/sha256/rolled_back〔②〕。

因此用户所说「pickle/rollback 风险仍有效」的精确形态是：**pickle 风险完全未动**；**rollback 的主路径已按 parent 链修好，风险收缩到兜底分支**——parent 链断裂或同秒多版本时会落回按文件名排序的旧行为；叠加「加载不校验 sha256」，被拷回的 current.pkl 也无法自证就是目标版本〔②④⑤〕。接手规范保留两条：绝不对不可信来源做 pickle.load；给 rollback 兜底分支加告警或干脆在 parent 缺失时返回 None 而非猜测。

### 5 折 CV 与级联路由（a8d69a6）

`packages/paixu/tools/benchmark_backends.py` 实证了 5 折 CV 的实现：`folds(len(rows), 5)` 生成互斥折，每折 held-out 计算准确率，对各后端使用同一划分；返回 `{backend, cv, train_s, infer_s, infer_ms_per_text}`，cv 保留 3 位小数；参与对比的后端包含 `peasy-ai/MLP`（`mlp_train` / `mlp_predict` 封装）〔②〕。脚本自述目标是「5 折 CV 准确率 + 训练/推理耗时。别再凭手感说谁好」〔②〕。

需要注意的统计口径问题：源码片段显示的是对全量 rows 做无分组的随机 5 折，而 P1 清单明确要求「分组 CV」〔①②〕。若同一段文本的变体分散在不同折里，CV 分数会系统性偏高；这与 SELF_EVOLUTION 自承的「test 15 条抖动」是同一个病根〔④〕。另外 benchmark 比较的是 peasy 与各轻量基线，并不与 native 大模型实测对比——native 在代码里还是占位〔②④〕。

`easy_ai/ai/backend.py` 是本次最有价值的源码实证，级联路由契约完整可读〔②〕：

```python
@dataclass
class Decision:
    action: str        # fast_accept / review / escalate
    label: str
    confidence: float
    backend: str

def route(backend, text, accept=0.75, escalate=0.55) -> Decision:
    if not backend.available():
        return Decision("escalate", "unknown", 0.0, backend.name)
    label, confidence = backend.classify(text)
    if label == "good" and confidence >= accept:
        action = "fast_accept"
    elif confidence < escalate:
        action = "escalate"
    else:
        action = "review"
```

**v1.1 勘误**：v1.0 此处代码块把 `confidence < escalate` 分支误写成 `action = "review"`，与同页括号注自相矛盾。二次取证实证为「低于 escalate → escalate，其余 → review」〔②〕。PeasyBackend 只是把 classifier.classify 包一层；NativeBackend 未配 endpoint 时 `available()` 为 False，classify 抛 `RuntimeError("native 后端未配置；设置 AI_DACAO_NATIVE_ENDPOINT 后再启用")`——变量名已修〔②〕。

v1.0 在此记了一个确定缺陷：报错文案曾是 `AI_DCAAO_NATIVE_ENDPOINT`（多一个 A），按文案配置永不生效。**v1.1 已修复为 `AI_DACAO_NATIVE_ENDPOINT`**〔②〕，本条作废。残留问题改为：`NativeBackend.__init__(endpoint=None)` 只接受构造参数，CLI 与环境变量均无从注入，`main.py route` 仍无法真正启用 native 兜底〔②④〕。

peasy_service.route() 的调用链是：reviewer 为 None 时 `load_current(ROOT/"output/models/peasy")`，再 `route(PeasyBackend(self.reviewer), text, accept, escalate).__dict_`〔②〕。若 current.pkl 不存在，reviewer 为 None → PeasyBackend.available() 为 False → 返回 `escalate/unknown/0.0`，CLI 看起来「正常运行」，实则什么都没判。这是第二个静默降级点，接手时 route 命令必须人工核对 backend 与 action 字段〔②④〕。

### train / review / select 闭环与三档评审

README 与 HANDOFF 自述 pipeline 已接 train/review/select（peasy-ai），review 三档为 accept / audit / negative，select 产出 selected.jsonl〔①〕。evolve_service.py 源码实证了消费端：读 selected.jsonl 逐行取 `role`，计数键为 `accept / audit / negative / top`（注意多出 `top` 一档，来自按 p_good 排序的选样）〔②〕。peasy_service.add_feedback 只挑 `role in ("top","audit")`，说明 select 阶段会给行打 top/audit/negative 等角色，而 review 阶段的三档是另一套字段——两套标签并存是接手时最容易看混的地方，建议在 selected.jsonl 里显式区分 `review_role` 与 `select_role`〔②④〕。

evolve 的动作规则源码实证为优先级链：`accept > 0 → promote_accept`，否则 `top > 0 → review_top`，否则 `audit > 0 → expand_audit`，否则 `collect_quality_labels`；记录含 `ts / roles / action / best_mode / candidates`，追加写 `output/pipeline/evolution.json` 且只保留最后 50 条；best_mode 与 candidates 从 state.json 的 `stages.train.result` 里取〔②〕。SELF_EVOLUTION.md 的 When/How 映射与之吻合：任务中 review/select/evolve 每轮执行，任务间 train 每轮重训，信号是 world-bible 硬门 + review 三档，记忆落在 state.json / selected.jsonl / evolution.json〔①〕。

SELF_EVOLUTION 自承的四个缺陷中，有一条是结构性死结：**provenance 分类器评审生成稿，accept 必为 0**〔①〕。因为 peasy 训的是「人写 vs 退化」的来源判别，生成稿天然被判为非人写，于是 evolve 永远走不到 promote_accept 分支，进化环实际只在 review_top / expand_audit / collect_quality_labels 之间打转。这正是 EVOLUTION_ROADMAP P1 第一条「用卡片硬门 pass/reject、编辑采纳记录替代 provenance」要解决的问题〔①〕。在它落地之前，任何「自研 AI 在自我进化」的说法都只在记录层面成立。

### ROADMAP 的 P0/P1/P2

表4：EVOLUTION_ROADMAP 清单与本次源码核验状态（〔①〕清单，〔②〕核验）

| 级别 | 条目 | 源码核验 |
|---|---|---|
| P0 已落地 | char/token/AST/hybrid 四模式 | neural.py 的 _feature_mode / features.combine 〔②〕 |
| P0 已落地 | 每轮四模式候选搜索取最优 | state.json stages.train.result.best_mode 被 evolve 读取 〔②〕 |
| P0 已落地 | 模型注册 current.pkl/meta.json/versions | model_store.py 〔②〕 |
| P0 已落地 | 低于 baseline 不晋升 + rollback | model_store.rollback 〔②〕 |
| P0 已落地 | meta.json 审计字段 | version/sha256/saved_at 实证；mode/accuracy/candidates/parent 未逐行读到 〔②④〕 |
| P1 最优先 | 硬门 pass/reject 替代 provenance 标签 | 未实现，evolve 仍按 role 计数 〔②〕 |
| P1 最优先 | 人写 ≥1000 条 + 分组 CV | benchmark 为无分组随机 5 折 〔②〕 |
| P1 最优先 | temperature/isotonic 校准后定 accept | temperature 已接；isotonic 与阈值重定未见 〔②④〕 |
| P1 最优先 | ModelBackend.generate/classify 双 provider | classify 契约有；generate 与 native 实体缺失 〔②〕 |
| P2 | 上下文/工作流/记忆进化 | 仅 evolution.json 记录，无搜索 〔②〕 |

P1 四项是接手后真正该投入的地方，P2 在 P1 完成前不应开工，否则只是在给一个信号失真的闭环加搜索空间〔④〕。

## 五、流水线与状态机

pipeline 是一个「显式阶段 + 检查点 + 失败即停 + resume 跳已完成」的轻量状态机，不是 Airflow 那类调度器；它的正确性完全依赖 state.json 与阶段副作用之间的一致性假设〔②〕。

### 阶段链与两种表述

README/HANDOFF 表述为 `scan → generate → train → review → select → evolve → check → span`（八阶段）〔①〕；而 pipeline_service.py 的模块 docstring 写的是「阶段：scan → generate → check → span。每阶段写 state.json；失败不重跑上游」〔②〕。二者不矛盾但需解释：docstring 是初始四阶段骨架的遗留注释，八阶段是后续提交（review/select/evolve）扩建后的实际链，注释未同步更新。HANDOFF 期望输出写「pipeline --resume 返回 ok: true，四阶段均已记录」，也是同一处陈旧表述〔①〕。接手第一件小事就是把 docstring 与 HANDOFF 同步成八阶段，避免后来人按四阶段写测试。

本次只取到 pipeline_service.py 的阶段执行片段，未逐行读到八阶段的完整定义与每阶段产物路径，以下对单阶段内部行为的描述凡超出片段者均标为推断〔④〕。

### state.json 结构（源码实证片段）

```python
state = previous or {"run_id": time.strftime("%Y%m%d-%H%M%S"), "stages": {}, "ok": False}
state["stages"][name] = {"ok": True, "result": result,
                         "ms": round((time.perf_counter()-started)*1000, 1)}
# 异常时：
state["stages"][name] = {"ok": False, "error": str(exc)[:300], "ms": ...}
if resume and state.get("stages", {}).get(name, {}).get("ok"):
    continue
self._save(state)
```

即顶层为 `{run_id, stages: {name: {ok, result, ms} | {ok:false, error, ms}}, ok}`，落在 `<out>/state.json`，out 默认 `output/pipeline`〔②〕。run_id 只在新建 state 时生成，resume 沿用旧 run_id；evolve 会从同一文件读 `stages.train.result`〔②〕。

### 幂等假设与潜在坑

resume 的语义是「某阶段 ok=True 就跳过」，它隐含三个假设，每个都有可触发的破法〔④〕：

第一，阶段副作用可重入或无需重做。generate 会往归档写稿、train 会写 current.pkl、select 会覆写 selected.jsonl、feedback 是追加写 quality.jsonl。若某阶段在「副作用已落盘、state 尚未写入」的窗口崩掉（进程被 kill、磁盘满），resume 会重跑该阶段：generate 可能产生重复稿，train 可能多出一个同秒版本（进而影响 rollback 排序），feedback 会重复追加同一批标注。state 是每阶段后写而非事务式提交，这个窗口真实存在〔②④〕。

第二，输入未变。改了 write 的语料或 peasy 的特征代码后直接 `--resume`，scan/generate/train 都会被跳过，跑出来的是旧结果但顶着新代码，极难察觉。建议接手后给 state 增加 `inputs` 指纹（write 目录 mtime 汇总 + git HEAD + 代码 hash），指纹不符即强制重跑该阶段及下游〔④〕。

第三，state.json 可信。它是明文 JSON、无校验、无锁。两个 pipeline 并发跑会互相覆盖；手工编辑或旧版本残留的 state 会让 resume 跳过本该执行的阶段。建议加文件锁与 schema 版本号〔④〕。

还有一处语义值得注意：失败阶段被记为 `ok:false` 后**后续阶段不再执行**（失败即停），但 state 顶部 `ok` 只有在全流程走完才置 True；此时再跑 `--resume` 会重跑失败阶段及其后阶段，这是符合预期的。真正的坑是「失败阶段之前的阶段全跳过」掩盖了上游数据已过期的问题，与第二条同源〔②④〕。

最后，main.py 所有命令 return 0，pipeline 失败也靠打印 state 表达；CI 若只看 exit code 会全绿。接手时应让 `pipeline` 在 state.ok 为 False 时 `return 1`，或在 CI 里解析 state.json〔②④〕。

## 六、工程落地评估

这一章决定「能不能在新机器上跑起来」，按踩坑概率从高到低排列。

### 依赖与 extras

pyproject.toml 实证：`requires-python = ">=3.11"`，核心依赖仅 `pypinyin>=0.50`；extras 为 `textgen=[PyYAML>=6.0]`、`ml=[numpy>=1.26]`、`cst=[tree-sitter>=0.23, tree-sitter-markdown>=0.3]`、`gguf=[gguf>=0.10, numpy>=1.26]`、`dev=[pytest>=8.0, PyYAML>=6.0]`〔②〕。README 给的安装命令是 `python -m pip install -e ".[textgen,ml,cst,gguf]"`〔①〕。

注意 `stack/main.py` 里 `yaml.safe_load` 是硬依赖，但 PyYAML 只在 textgen（和 dev）extra 里；只装核心依赖就跑 `status` 会 `ModuleNotFoundError: yaml`〔②④〕。同理 peasy 的 numpy 来自 ml extra，span 的 tree-sitter 来自 cst extra——**四个 extra 实际都是跑通 status 的必需品**，不是可选优化。另外 core 依赖里没有 cordis、也没有 easy_ai 自身的声明（easy_ai 在 packages/peasy-ai/src 下，靠 editable 安装或 sys.path 注入），这意味着 `pip install -e .` 装的是根包，easy_ai 是否可导入取决于 stack/main.py 有没有把 packages/peasy-ai/src 加进 sys.path（本次未逐行读到该段）〔④〕。接手时先 `python -c "import easy_ai, cordis, yaml, numpy; print('ok')"` 验证，失败就手动 `pip install -e packages/peasy-ai`。

### CORDIS_SRC 探测与换机步骤

探测优先级实证为：环境变量 CORDIS_SRC > 仓内 `vendor/cordis/src`（存在时）> 同级 `allin/vendor/cordis/src`〔②〕。HANDOFF 自述 vendor/cordis 已入仓（来源 allin 的 `d088374`，MIT），CORDIS_SRC「仅作覆盖」；但文件树层本次未确认 vendor/cordis/src 是否真的随仓提交（大概率是，因为提交信息有「Cordis vendoring」），这一条标为自述未核实〔①④〕。历史提交「fix(env): CORDIS_SRC 改同级 allin 探测消除 G 盘硬编码」说明作者已专门治理过盘符硬编码〔①〕，现状是不含盘符的相对布局，但**仍隐含「ai-dacao 与 allin 同根目录」的空间约束**，单独 clone 一个仓库、没有 allin 也没有 vendor 时会直接失败〔②④〕。

换机标准动作（建议写进新 README）：clone 到任意目录 → 确认 `vendor/cordis/src/context.py` 存在；若不存在，从 allin 拷一份到同级 `../allin/vendor/cordis/src`，或显式 `export CORDIS_SRC=/绝对路径/cordis/src` → 建 `.venv` 并装四个 extra → `python main.py status`。验证改对的标准是 status 四行都打印且 peasy.available 为 True，而不是「没报错」。

### tokenizer 路径与 span 双模

span_service.py 实证：`self.tokens = os.environ.get("AI_DACAO_TOKENIZER") or (config or {}).get("tokens")`，仅当 `Path(self.tokens).is_file()` 时才 `get_tokenizer()`，否则 tokenizer 为 None，最终 `return check(text, tokenizer)`〔②〕。cordis.yml 里的默认 tokens 是 `F:/models/deepseek-r1-1.5b-tokenizer.json`〔②〕——这是全仓最刺眼的一处机器相关硬编码，虽然在配置文件里、可用环境变量覆盖，但默认即在 Windows F 盘，Linux/macOS 换机必然落空〔②④〕。落空后不会报错，只是退化为纯 AST 模式，status 照样 `ok: True`，这是**假绿风险**：你以为 token 校验在跑，其实没跑〔④〕。

README/HANDOFF 自述 span 默认只验 AST、token 扫描按需，tokenizer 缓存后首载 13s→0.44s，span 实测 467ms〔①〕。`check()` 内部 AST 与 token 如何分工未逐行读到 paixu.textgen.span 源码，标为自述〔④〕。建议把 cordis.yml 的 tokens 改为空或相对路径 `models/tokenizer.json`，并在 status 输出里增加 `tokenizer: on|off` 字段，让模式可见。

### write 子包的 npm 门禁

write_service 的 kb() 与 check_world() 都是 subprocess：前者 `cwd=self.root` 跑 `tools/kb_ask.py <query>`，后者跑 `tools/checkers/world_bible_check.py --human`，只取 stdout，`returncode` 未检查〔②〕。README 自述 write 未带 node_modules，全量 `npm run check` 需先 `npm install`，新仓已验 0 错误 / 2 警告 / PASS〔①〕。关键在于：**主 CLI 的 check 命令走的是 Python 版 world_bible_check，不是 npm run check**，HANDOFF「下一阶段建议」第 3 条也明确写「write.check() 接 npm run check，把 gate 结果纳入 pipeline」尚未做〔①〕。所以「npm check 通过」与「pipeline 的 check 阶段通过」是两套门禁，目前只有后者在链上，且 subprocess 返回码被忽略——脚本失败时 stdout 为空，check 会打印空字符串而非报错〔②④〕。这是我认为当前最该先修的工程缺陷之一。

### venv、vendoring 与归档线索

HANDOFF 自述独立 `.venv` 已建（PyYAML/numpy/pypinyin/tree-sitter/gguf），status 通过，但「CI 仍未做」；验收命令却仍写在归档 venv `G:/_archive-ai-dacao/paixu/.venv` 上，且路径里有笔误 `G:/repos/ai-dicao`（少一个 a）〔①〕。这些是文档陈旧而非代码问题，但会直接让接手者第一条命令就失败。建议接手第一 PR 就是重写 HANDOFF 的验收段为与机器无关的命令。

`G:/_archive-ai-dacao/` 是仓外归档线索：含旧三仓目录与测试 venv，HANDOFF 称「本地旧目录仍完整，未删」〔①〕。若接手的是原作者同一台机器，先 `git bundle verify` 三个 bundle 再比对归档目录；若是新机器，这条线索只能作为「向原作者索取」的清单项。

## 七、status 快照逐项解读

status 的四个数字是「冒烟测试输出」，不是性能或质量结论。快照（2026-12-04，自述、未独立复现）〔①〕：write `{'docs': 1813, 'links': 2851}`；paixu「write 资产: ...\packages\write（来源 索引，41.7 ms）」；peasy `{'available': True, 'backend': 'NeuralIntentClassifier'}`；span `{'ok': True, 'problems': [], 'cards': 5}`。

表5：status 四行的真实含义与不可外推之处

| 字段 | 源码出处 | 能说明什么 | 不能说明什么 |
|---|---|---|---|
| docs 1813 / links 2851 | write.summary() 直接读 PKM/index.json 的 summary | index.json 存在且可解析、上次索引规模 | 不是本次实时扫描；文件新增未重建索引则数字陈旧 |
| 41.7 ms | paixu.scan() → scan_write + summarize | 走「来源 索引」快路径（读现成 index）的耗时 | 不是全库重扫耗时；冷启动、首次建索引可能是秒级 |
| available True / NeuralIntentClassifier | peasy.status() 只做 import 探测 | easy_ai 可导入、类存在 | 不代表 current.pkl 存在、不代表模型已训练或准确率可用 |
| ok True / problems [] / cards 5 | span.check_file 检查固定样本 零件库/02-制度型零件.md | 该单文件 AST 校验通过，含 5 张卡 | 不是全库 1813 篇的校验结果；tokenizer 是否启用看不出来 |

逐条展开。docs/links 来自 `WriteService.summary()` 直接 `json.loads(PKM/index.json).get("summary", {})`〔②〕，是缓存读数而非现场统计；这意味着 write 内容变更后若不重建 index，status 会一直报旧数，接手者应把「重建 index」做成显式命令并在 CI 里比对 index 与文件数。links/docs ≈ 1.57，说明双链密度不低，PKM 图谱是有效资产，但也意味着 index 重建与断链检查的成本会随链接数增长。

41.7 ms 的「来源 索引」是快路径：scan_write 优先读现成 index 而非遍历文件〔①②〕。真正的冷路径（无 index 时全量扫描 1,813 文档）耗时未公开，HANDOFF 只写「~42ms」〔①〕。所以不要拿 41.7 ms 对外承诺性能；要测就删掉 index 副本在干净 checkout 上计时。

peasy 的 `available: True` 只证明 `from easy_ai.ai.neural import NeuralIntentClassifier` 成功〔②〕。它不检查 `output/models/peasy/current.pkl`，而 route() 是在首次调用时才 load_current，缺失就静默返回 escalate/unknown〔②〕。所以「status 绿 + route 全 escalate」是完全可能的组合，排查顺序应是：先看 `output/models/peasy/` 是否有 current.pkl 与 meta.json，再看 AI_DACAO_* 环境变量，最后看阈值。

span 的 `cards: 5` 是单文件样本的结果，main.py 硬编码检查 `packages/write/零件库/02-制度型零件.md`〔②〕。它证明 AST 校验链路通，不证明全库无问题，也不证明 tokenizer 生效（tokenizer 文件不存在时静默降级为 None）〔②④〕。建议把 status 的 span 行改为「抽样 3 个代表性文件 + 显式打印 tokenizer on/off」。

总体判断：这组快照足以证明「骨架能挂载、四个服务能调通」，不足以证明「数据完整、模型有效、全库合规」。任何对外或对内验收都应补上：index 与文件数一致性、current.pkl 存在且 meta.sha256 匹配、全库 span（含 token 模式）、npm run check 四项〔④〕。

## 八、风险与缺口清单

以下按证据类型分组，每条给出影响面与触发条件，便于直接建 issue。

### A. README / HANDOFF 已声明缺口

表6：自述缺口（〔①〕），影响与触发条件为本文判断（〔④〕）

| 编号 | 自述缺口 | 影响面 | 触发条件 |
|---|---|---|---|
| A1 | 换机需保持 ai-dacao 与 allin 同根目录布局 | 启动失败 | 单独 clone、无 allin 且无 vendor/cordis |
| A2 | write 未带 node_modules，npm run check 需先 install | 门禁漏跑 | 新机直接跑 npm run check |
| A3 | pipeline 已接 train/review/select/evolve，但质量标签、权重更新未接 | 进化环只记录 | 任何一轮 evolve |
| A4 | 人写语料 74 条 / test 15 条，accuracy 抖动 | 模型结论不可靠 | 换数据切分或重训 |
| A5 | provenance 分类器评生成稿，accept 恒为 0 | 闭环卡在 review_top/audit | 每轮 review |
| A6 | 原生多模态后端未接入 | 兜底路径不存在 | 低置信度样本需升级 |
| A7 | CI 仍未做 | 回归无防线 | 任何改动合入 |
| A8 | tokenizer 默认 F:/models，可环境变量覆盖 | token 校验静默关闭 | 非原作者机器 |
| A9 | 旧远端 404，只能靠 bundle 恢复 | 灾难恢复单一路径 | bundle 损坏或丢失 |
| A10 | bundle「新仓稳定后可删除」 | 历史不可逆丢失 | 有人执行删除且无冷备 |

### B. 从源码 / 文件树可观察的缺口（本次实证）

表7：源码级事实与 v1.1 复核状态（〔②〕源码，〔⑤〕维护者确认）

| 编号 | 观察 | v1.1 状态 / 触发条件 |
|---|---|---|
| B1 | Native 环境变量拼写 | **已修**（现为 `AI_DACAO_NATIVE_ENDPOINT`）〔②〕；残留：CLI 无法注入 endpoint〔②④〕 |
| B2 | mount 用 sleep(0)×32 | **已修主症**（3s deadline + 属性轮询 + RuntimeError）〔②〕；仍非 ACTIVE/inject 判据〔④〕 |
| B3 | 全命令 return 0 | **CLI 层已修**（0/1/2）〔②〕；服务层 returncode 未复核〔④〕 |
| B4 | state.json 无锁/无指纹/非原子写 | **仍有效**（本轮未触及）〔②④〕；崩溃窗口重跑、改码后 resume、并发覆盖 |
| B5 | `pickle.load` 无签名、无 sha256 比对 | **仍有效**，用户确认〔②⑤〕；不可信来源加载即执行任意代码 |
| B6 | rollback 按文件名排序 | **主路径已修**（parent 链）〔②〕；**兜底仍 versions[-2]**，parent 断裂/同秒多版本时错回滚〔②④〕 |
| B7 | docstring/HANDOFF 仍写四阶段 | **仍有效**（未复核到改动）〔②④〕 |
| B8 | peasy.status 不查 current.pkl | **仍有效**；但 main.py status 现会用退出码 2 表达环境异常〔②④〕 |
| B9 | span 无 tokenizer 静默降级 | **仍有效**；cordis.yml tokens 仍 `F:/models/...`〔②〕 |
| B10 | `self.root.parent/"write"` 同级契约 | **仍有效**〔②〕 |
| B11 | 无分组随机 5 折 | **仍有效**〔②〕；与 601 条 + linear 实测并列为当前主要口径问题 |
| B12 | status 只打印 5 个服务 | **仍有效**（registry 含 evolve）〔②〕 |
| B13 | feedback 追加无去重 | **仍有效**〔②〕 |
| B14 | pyproject 未声明 cordis/easy_ai | **仍有效**；仓内 vendor 已修不等于依赖声明已补〔②⑤〕 |

### C. 纯推断（需接手者验证）

一是 cordis.yml 的服务顺序（evolve、pipeline 在 span 之前）在重初始化移入构造函数后会引发时序问题〔④〕。二是 CORDIS_SRC 具体如何注入 sys.path 未逐行读到，若只是路径拼接，缺 vendor 时的报错会很不可读〔④〕。三是 write 的 PKM/index.json 是否由某个命令重建、重建入口在哪，本次未读到对应脚本，需进 packages/write 确认〔④〕。四是 paixu 的 train/review/select 内部是否已有分组切分与硬门标签，片段未覆盖，可能与 ROADMAP 描述有出入〔④〕。五是 bundle 是否真为 `--all` 自包含、verify 是否仍通过，未实测〔④〕。

### D. 无法核实

commit a8d69a6 与 3394e4f / 4ddffe2 的完整 diff（commit 页跳登录）；docs/RETROSPECTIVE.md、PEASY_REVIEW.md、docs/references/ 正文；bundles 内历史内容；vendor/cordis 是否随仓提交及其 commit 是否真为 d088374；GitHub 镜像 siwpan95/ai-dacao 的现状；任何性能数字（41.7 ms、0.44 s、467 ms）的复现；旧三仓远端 404 的现场复核。这些都不影响本文主结论，但接手首日应补齐前两项与 vendor 确认。

### 风险优先级判断

v1.1 重排（B3/B1 已修、A1 已缓解、B2 降级）：前五位变为 **B4（resume 幂等，直接产出错误训练数据）→ A3+A5（闭环信号失真）→ B5+B6（pickle 任意执行 + rollback 兜底错版）→ A8/B9（tokenizer 静默关闭）→ 服务层 returncode 未复核〔④〕**。A9/A10 仍是低频高损，靠流程（冷备 + 禁止删 bundle）解决〔④〕。

## 九、接手维护可执行清单

下面按 P0/P1/P2 排期，每条写清「跑什么、期望什么、坑在哪、改哪里、怎么验」。所有命令默认在仓库根执行，Python 用新 `.venv` 而非归档 venv。

### P0：首日跑通并消除假绿（目标 1–2 天）

P0-1（v1.1 降级为「确认」）。仓内 `vendor/cordis` 已修〔⑤〕，不再需要搬同级 allin；但 tree 页文件清单被登录拦截，`context.py` 未独立确认〔④〕。命令不变：`python -V` → 建 `.venv` → `pip install -e ".[textgen,ml,cst,gguf,dev]"` → `python -c "import yaml,numpy,tree_sitter,easy_ai,cordis;print('imports ok')"`。坑仍在：easy_ai 是 src 布局、PyYAML 只在 extra、pyproject 未声明 cordis/easy_ai〔②〕。验证：临时把 `CORDIS_SRC` 指到错误路径，mount 应在 3s 内抛 `服务未就绪` 或清晰 `ModuleNotFoundError`，而不是无限等待。

P0-2 跑 status 并让输出可判定。命令：`python main.py status`。期望四行，write docs=1813/links=2851（若 index 未随仓提交则为 0 或报错，属正常，先跑 index 重建）、paixu 来源索引、peasy available True、span ok True。坑：peasy available True 不代表有模型；span ok True 不代表 token 在跑。改动：在 peasy.status() 增加 `model_loaded: bool`（检查 output/models/peasy/current.pkl 是否存在）与 `model_version`；在 span 返回里增加 `tokenizer: on|off`。验证：删掉 current.pkl 后 status 应显示 model_loaded=False，而不是仍报全绿。

P0-3（v1.1 已由上游完成，改为「补服务层 + 接 CI」）。main.py 已是 `0/1/2` 语义〔②〕，本条不再需要自己改。剩余动作：① 复核 `write_service.kb/check_world` 是否检查 `result.returncode`，未检查则补；② 把退出码接进 CI（P1-5 可提前）。验证：故意把 `world_bible_check.py` 改名，`python main.py check; echo $?` 必须非 0；若返回 0，说明服务层 returncode 仍漏，回补第①步〔②④〕。

P0-4（v1.1 前半已修，保留后半）。拼写已改为 `AI_DACAO_NATIVE_ENDPOINT`〔②〕；仍需在 `NativeBackend.__init__` 或 `main.py route` 里真正读取该环境变量并构造 backend，否则配置仍无从生效〔②④〕。验证：`AI_DACAO_NATIVE_ENDPOINT=http://127.0.0.1:1 python main.py route --text "测试"` 应返回 backend=native 或明确的连接失败，而不是静默 `escalate/unknown`。

P0-5 给 resume 加安全网。改动 pipeline_service：state 顶层加 `schema: 1` 与 `inputs` 指纹（git HEAD 短 hash + write 目录文件数/最大 mtime + peasy 代码 mtime）；resume 时若指纹不符，从第一个不匹配阶段起重跑而非全跳；_save 用「写临时文件 + os.replace」原子落盘；进程级文件锁防并发。验证三步：① 跑通一次 pipeline，手工把 state 某阶段 ok 改 true 但删掉其产物，resume 应重跑该阶段；② 改一行 write 语料后 resume，scan/generate 应重跑；③ 两个进程同时跑 pipeline，第二个应报「已有运行」而非覆盖 state。

P0-6 固化备份与文档。命令：`git bundle verify bundles/write.bundle`（paixu、peasy-ai 同）、`git clone bundles/write.bundle /tmp/recovered-write`；把三个 bundle 另拷一份到冷备（非同盘）。改写 HANDOFF.md 的验收段：去掉 G: 盘路径与 ai-dicao 笔误，改为与机器无关的命令 + 期望输出；把「四阶段」改为八阶段；把 A8 的默认 tokenizer 改为相对路径或留空。验证：新同事按 HANDOFF 从零做一遍，不问人能跑通 status 与 pipeline --resume。

### P1：让闭环信号真实（目标 1–2 周）

P1-1 换掉 provenance 标签。按 ROADMAP P1 第一条，用 write 卡片硬门（world-bible + span）的 pass/reject 与「编辑采纳/未采纳」作为质量标签，替代「人写 vs 退化」来源判别；selected.jsonl 显式区分 review_role 与 select_role 字段。验证：跑一轮 pipeline 后 evolve 的 action 不再恒为 review_top/expand_audit，至少能出现 promote_accept（用一批已知优质稿构造）。

P1-2（v1.1 口径修正）。**不预设 2k–5k 样本或 TextCNN**——601 条实测 linear 强于 MLP，说明当前瓶颈是标签信号与切分口径，不是模型容量〔⑤④〕。动作：① 先用硬门 pass/reject 标签替换 provenance；② 在现有 601 条上把 `benchmark_backends.py` 的随机 5 折改为按来源/主题分组切分，保留旧随机折作对照列；③ 固定留出集 ≥150 条，重复训练 5 次把 linear 的 accuracy 标准差写进 meta.json；④ 只有当按分组扩容后 linear 出现明确欠拟合，才与 TextCNN 同折对比，不预设更强。验证：分组 CV 与随机 CV 差值收敛，且 linear 基线未被无理由替换。

P1-3 校准后再定阈值。temperature 已接，补 isotonic；用留出集画 reliability，再定 accept=0.75 / escalate=0.55 是否仍合适，阈值移进 cordis.yml 的 peasy.config 而非硬编码在 route 默认参数里。验证：校准后 ECE 下降且 fast_accept 的精确率 ≥0.9（按你的业务定），escalate 比例可接受。

P1-4 把 write 的 npm 门禁接进 pipeline。write_service 增加 `npm_check()`（`cwd=self.root` 跑 `npm run check`，检查 returncode，解析错误/警告数），pipeline 的 check 阶段改为「Python world_bible_check + npm run check」双门，任一失败即停。验证：在 write 里故意制造一个 lint 错误，pipeline 应在 check 阶段失败且 state.stages.check.ok=false、error 非空。

P1-5 最小 CI。GitHub/Gitee CI 跑四件事：pip install extras → `python main.py status` 并断言 JSON 字段 → `python main.py pipeline --resume` 后断言 state.ok 为 true 且八阶段均在 → `pytest packages/paixu/tests`。因 CLI 返回码已在 P0-3 修好，CI 可直接用 exit code。验证：故意 break 一个服务，CI 必须红。

P1-6 索引与模型可审计。write 增加 `reindex` 入口（重建 PKM/index.json）并在 CI 比对 index.summary 与实时文件数；model_store 的 meta.json 补齐 mode/accuracy/candidates/parent（ROADMAP 称已有，实测未逐行确认），rollback 改为按 meta.parent 链回溯；禁止对外部模型做 pickle.load，迁到带校验的格式或至少先验 sha256。验证：rollback 后 meta.version 等于上一版 parent，且 current.pkl 的 sha256 与 meta 一致。

### P2：让进化真的进化

P2-1 上下文进化：把 accept/escalate、prompt 模板做成候选网格，以 gate 分数（硬门通过率 × 人工采纳率）为适应度，搜索结果写 evolution.json。P2-2 工作流进化：pipeline 阶段顺序与开关做候选搜索，前提是 P0-5 的指纹与原子 state 已就位，否则搜索结果不可复现。P2-3 记忆进化：失败案例（escalate 后人工改判的样本）结构化入 evolution.json 并在下轮 train 前召回，evolution.json 的 50 条上限改为分级归档（热 50 条 + 冷归档文件）。P2-4 补全文档：RETROSPECTIVE、PEASY_REVIEW 与现状对齐，docs/references/ 加来源与许可说明；bundle 在冷备验证后按流程退役或明确长期保留策略。

### 验收总表（接手首周应全部打勾）

表8：首周验收清单与通过判据

| 项 | 命令 / 动作 | 通过判据 |
|---|---|---|
| 环境 | import 四件套 + cordis | 无 ModuleNotFoundError，CORDIS_SRC 可覆盖 |
| status | python main.py status | peasy.model_loaded 与 span.tokenizer 字段可见 |
| 路由 | route --text 三种样本 | 分别得到 fast_accept / review / escalate |
| 流水线 | pipeline 再 --resume | 首次 ok=true 八阶段；resume 全跳过且毫秒级 |
| 失败路径 | 破坏 check 后 pipeline | 非 0 退出，state 记 error，不跑下游 |
| 回滚 | model_store.rollback() | current.pkl 回到 parent 版，meta.rolled_back=true |
| 恢复 | clone 三个 bundle | 能检出历史，verify 全通过 |
| CI | 触发一次流水线 | 上述任一破坏都能让 CI 变红 |

## 十、给接手者的判断小结

这个项目值得接，但要先接受它的定位：它是一个**个人工程的生产级骨架练习**，价值在于「配置树 + 白名单 + 检查点 + 模型注册/回滚 + 审计」这套工程化范式，而不在自研 AI 的能力。STATUS_REPORT 自己给出工程化 7 分、模型能力 2.5 分的自评，这个自评是诚实的，接手后不应为了「追平大模型」而偏离「大模型前的小过滤器」定位〔①〕。

v1.1 修订后的顺序：上游已替你做掉「退出码 / mount 超时 / rollback parent 链 / native 拼写 / vendor」〔②⑤〕，所以接手第一杠杆直接落到 **resume 幂等（B4）**；其次是 **让静默降级可见**（model_loaded、tokenizer on/off、服务层 returncode）→ **npm 门禁接进 pipeline** → **标签与分组 CV** → 最后才评估是否换掉 linear。先扩数据或先上 TextCNN，都会在 601 条 + 信号失真的闭环上空转〔④⑤〕。

v1.1 后开放问题缩到四个（vendor/cordis 已由维护者确认〔⑤〕，待新机复核 `context.py`）：PKM/index.json 的重建入口与是否入库；paixu 的 train/review/select 实参（阈值、轮数、标签来源）与「质量标签第一轮」是否已缓解 A5；服务层 subprocess returncode 是否检查；bundle 的保留策略与 `G:/_archive-ai-dacao` 是否还能提供。

结构化数据附于 [服务与状态快照表](/data/workspace/ai_dacao服务与状态快照表.csv)，逐行标注了来源类型，可直接导入 issue 跟踪表。

## 引用来源

[1] https://gitee.com/siwpan98/ai-dacao
> AI大操练（ai-dacao） 三合一整合工程：唯一入口，write / paixu / peasy-ai 作为子包，由 Cordis 配置树挂载。

[2] https://gitee.com/siwpan98/ai-dacao/blob/master/main.py
> from stack.main import mount ... elif args.command == "route": print(ctx.peasy.route(args.text))

[3] https://gitee.com/siwpan98/ai-dacao/blob/master/stack/registry.py
> """服务白名单：配置树只写 id，实现类由本表解析（参照 allin registry）。"""

[4] https://gitee.com/siwpan98/ai-dacao/blob/master/stack/cordis.yml
> - id: span
>   config:
>     tokens: F:/models/deepseek-r1-1.5b-tokenizer.json

[5] https://gitee.com/siwpan98/ai-dacao/tree/master/stack/services
> __init__.py / evolve_service.py / paixu_service.py / peasy_service.py / pipeline_service.py / span_service.py / write_service.py

[6] https://gitee.com/siwpan98/ai-dacao/blob/master/stack/services/pipeline_service.py
> pipeline 服务：显式阶段 + 检查点 + 幂等。阶段：scan → generate → check → span。每阶段写 state.json；失败不重跑上游。

[7] https://gitee.com/siwpan98/ai-dacao/blob/master/stack/services/peasy_service.py
> return route(PeasyBackend(self.reviewer), text, accept, escalate).__dict_

[8] https://gitee.com/siwpan98/ai-dacao/blob/master/stack/services/span_service.py
> self.tokens = os.environ.get("AI_DACAO_TOKENIZER") or (config or {}).get("tokens")

[9] https://gitee.com/siwpan98/ai-dacao/blob/master/stack/services/evolve_service.py
> """evolve 服务：把 review/select 结果变成进化信号（v0，只记录不改权重）。"""

[10] https://gitee.com/siwpan98/ai-dacao/blob/master/stack/services/write_service.py
> index = json.loads((self.root / "PKM" / "index.json").read_text("utf-8"))

[11] https://gitee.com/siwpan98/ai-dacao/blob/master/stack/services/paixu_service.py
> report = scan_write(self.root.parent / "write")

[12] https://gitee.com/siwpan98/ai-dacao/blob/master/docs/SELF_EVOLUTION.md
> 人写语料仅 74 条、test 15 条，accuracy 0.833–1.0 抖动；provenance 分类器 review 生成稿，accept 必为 0

[13] https://gitee.com/siwpan98/ai-dacao/blob/master/docs/EVOLUTION_ROADMAP.md
> P1（下一步，最优先）质量标签：用卡片硬门 pass/reject、编辑采纳记录替代 provenance；数据扩容：人写 ≥1000 条、分组 CV

[14] https://gitee.com/siwpan98/ai-dacao/blob/master/docs/STATUS_REPORT.md
> 结论先行：作为通用多模态大模型，自研 AI 约 0.3/10；作为垂直文本分类器，约 2.5/10。

[15] https://gitee.com/siwpan98/ai-dacao/blob/master/HANDOFF.md
> 状态：可运行骨架，不是生产完成品。

[16] https://gitee.com/siwpan98/ai-dacao/blob/master/pyproject.toml
> requires-python = ">=3.11" ... textgen = ["PyYAML>=6.0"] ml = ["numpy>=1.26"]

[17] https://gitee.com/siwpan98/ai-dacao/blob/master/packages/paixu/tools/benchmark_backends.py
> metrics: 5 折 CV 准确率 + 训练/推理耗时。别再凭手感说谁好。

[18] https://gitee.com/siwpan98/ai-dacao/blob/master/packages/peasy-ai/src/easy_ai/ai/backend.py
> v1.0 取证：raise RuntimeError("native 后端未配置；设置 AI_DCAAO_NATIVE_ENDPOINT 后再启用")。**v1.1 已修为 AI_DACAO_NATIVE_ENDPOINT，本条旧证据作废**，见 [29]。

[19] https://gitee.com/siwpan98/ai-dacao/blob/master/packages/peasy-ai/src/easy_ai/ai/model_store.py
> v1.0 取证：previous = versions[-2]（唯一路径）。**v1.1 主路径已改 meta.parent，versions[-2] 仅作兜底**，见 [30]。

[20] https://gitee.com/siwpan98/ai-dacao/blob/master/packages/peasy-ai/src/easy_ai/ai/neural.py
> if abs(self.temperature - 1.0) > 1e-6: from .calibration import apply_temperature

[21] https://gitee.com/siwpan98/ai-dacao/tree/master/bundles
> 旧仓 write / paixu / peasy-ai 的完整历史（git bundle --all），已 verify。作为「AI大操练」整合前的回退源；新仓稳定后可删除。

[22] https://gitee.com/siwpan98/ai-dacao/tree/master/packages/peasy-ai/src/easy_ai/ai
> backend.py feat: 5 折 CV + 级联路由（peasy 快筛/native 兜底契约）; model_store.py feat: 模型注册/晋升/回滚（P0）

[23] https://opensource.org/license/mit-0/
> Permission is hereby granted, free of charge, to any person obtaining a copy of this software ... to deal in the Software without restriction

[24] https://git.js.cn/docs/git-bundle
> 没有任何前提条件的自包含 bundle 可以被提取到任何地方，甚至提取到空仓库中，或者从中克隆

[25] https://mp.weixin.qq.com/s?src=11&timestamp=1796376611&ver=7128&signature=UUVbaDpaRjHY7ygmdFCSHIJiQyp0jlpOFbyAEAIfBnoZVZnL9CUjRNsdekhrYW3NMb6GW7*D7O3kJQ82Z2eM1lShwfGoefLqNco1LxWi*rIbzs-DfhFy-GJzdLpp6oOZ&new=1
> ctx.pluginctx.injectRegistryctx.getctx.setctx.provideReflect 服务的检查旁路访问

[26] https://gitee.com/siwpan98/ai-dacao （v1.1 二次取证）
> 456523c 3分钟前 · docs: 归档三份外部尽调并交叉分析；修退出码/mount就绪/rollback · 22 次提交

[27] https://gitee.com/siwpan98/ai-dacao/blob/master/main.py （v1.1）
> 退出码：0 成功 / 1 判据失败 / 2 工具或环境错误。pipeline 返回 0 if state.ok else 1；bench 返回 result.returncode

[28] https://gitee.com/siwpan98/ai-dacao/blob/master/stack/main.py （v1.1）
> deadline = time.monotonic() + 3.0；await asyncio.sleep(0.01)；raise RuntimeError(f"服务未就绪: {missing}")

[29] https://gitee.com/siwpan98/ai-dacao/blob/master/packages/peasy-ai/src/easy_ai/ai/backend.py （v1.1）
> 设置 AI_DACAO_NATIVE_ENDPOINT 后再启用；elif confidence < escalate: action = "escalate"

[30] https://gitee.com/siwpan98/ai-dacao/blob/master/packages/peasy-ai/src/easy_ai/ai/model_store.py （v1.1）
> pickle.load(handle)；parent = meta.get("parent")；previous = versions[-2]（兜底）

[31] https://gitee.com/siwpan98/ai-dacao/tree/master/docs （v1.1）
> PEASY_REVIEW.md · feat: 质量标签第一轮（600 样本/四模式/hybrid best）+ top 选样
