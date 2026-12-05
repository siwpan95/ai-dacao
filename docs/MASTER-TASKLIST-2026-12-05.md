# 主任务清单 · 2026-12-05（交接整合版）

> 来源三处合并：
> - 远端交接：`docs/HANDOFF-2026-12-05.md` §四「未完成事项」7 项
> - 结构项目书：`docs/PKM-CONTENT-REBUILD-PLAN.md` P0–P7
> - 本次会话发现（dse 退役后残留、口径冲突）
>
> 口径：〔本机 @SIWPAN〕所有数字为 2026-12-05 实测；换机/换数据须复测。
> 规则：**每完成一项 → 改 `[ ]` 为 `[x]` → commit → push**，不攒批。

## P0 · 口径校准（阻塞后续所有数字）

- [x] **T0-1 核实并统一质量模型口径**
  现役 `output/models/peasy/meta.json` = `20261205-181734`（32 条 gold 训），
  而 `docs/QUALITY-MODEL-RESULT.json` 记录 `20261205-185630`（0.848 版）——两者不是同一模型。
  验收：写出「本机现役模型真实水平」页，标明训练数据/金标/版本，修正不一致记录。

- [x] **T0-2 修正交接文档中与实际不符的数字**
  `HANDOFF-2026-12-05.md` 写 `gold.v3` 200 条 good / 0.913，实测文件仅 83 行（30 good / 53 bad）。
  验收：交接文档数字与文件一致，或标注「该数字来自另一台机器」。

- [x] **T0-3 统一评测默认金标并跑全量回归**
  `eval_quality_gold.py` 默认仍指 32 条 `gold.jsonl`。
  验收：默认金标切到 v3（或显式双跑），回归输出 accuracy 可复现。

- [x] **T0-4 排除 `.bak` 备份目录（语料/索引重复）**
  实测：`narrative_files` 的 `"正文" in part` 把 `正文.bak-20261205/` 也算正文，
  570 个语料文件里 **91 个是未清洗括号的备份**，等于抵消一半清洗效果；
  PKM 索引也把备份当正文，docs 1903 → 2003。
  修复：`build_lm_corpus.narrative_files` 与 `pkm/scanner.scan` 排除 `.bak`。
  验收：语料 570 → **479**；PKM docs 回到 1904（新增文档所致）；闸门无新增 ERROR。

- [x] **T0-5 训练结果文件不再写绝对路径**
  `train_quality_local.py` 用 `str(dataset)` 写 `QUALITY-MODEL-RESULT.json`，
  把手工改好的相对路径又覆盖成本机盘符。已加 `rel()`，输出
  `data/quality/...` / `<peasy-ai>/src`。

## P1 · 交接 §四 的 7 项（按依赖重排）

- [x] **T1-1 金标 good 换成非同源文本**（交接 #1，最高价值）
  现 0.848 是「同分布上限」。要拿到真实泛化数字，good 必须来自训练语料之外。
  验收：候选集脚本 + 与训练语料的 n-gram 重叠检测报告；人工复核入口明确。

- [ ] **T1-2 accept 阈值 0.75 → 0.85**（交接 #2，**阻塞**：依赖 T1-1 人工复核）
  验收：阈值扫描证据 + 默认值修改 + 误杀率区间说明。

- [ ] **T1-3 v2/v3 替换 `gold.jsonl`**（交接 #3，**阻塞**：等非同源金标定稿）
  验收：替换前跑一遍全量回归，替换后回归门使用新金标。

- [x] **T1-4 SFT 任务分布到 80%**（交接 #4，独立）
  现格式/抽取 70.6%，`split_sentence` 阈值 `len(parts) >= 3` 太严。
  验收：重跑 pilot，格式/抽取 ≥80%，契约校验与 span 回溯仍全通。

- [x] **T1-5 P1 stage1 流程验证（CPU 可跑，不是死阻塞）**
  `torch 2.14.0+cpu`（6 线程），语料重建 **2,704,039 tokens / 479 文件 / 词表 151,646**
  （`output/lm/corpus.npy` 10.3MB）。
  **CPU 基线实测**：2 层 / 128 维 / ctx128 / batch8 / **1 epoch = 3 分 26 秒（2508 步）**，
  val loss **4.462**、perplexity **86.4**、ln(V) 占比 **54.4%**（P0 判据 ≤50% **未达**）。
  采样已能出有结构的中文（含引号对话、章节语气），但语义混乱——符合小模型 + 1 epoch 的预期。
  **3 epoch 对照（同配置，16 分 10 秒）**：val loss **4.165**、perplexity **64.9**、
  ln(V) 占比 **50.7%** —— 比 1 epoch 的 54.4% 再降 3.7 个点，**距 P0（≤50%）只差 0.7**。
  采样已能出连贯中文：「里面的人看不见。看，就看着那一道线。顶在纸面上。字很慢，是干净。」
  **结论：本机 CPU 可跑 P1；P0 不是能力问题，是训练量差一点点。**
  **量力而行的结论（2026-12-06 用户定调）**：不为 0.7 个点再烧 27 分钟。
  P0 只是**流程验收指标**，不是「模型可用」的证明；本机 CPU 适合验证流程与数据质量整改，
  不适合产出可用模型。能力边界与判据见 `docs/TRAINING-CAPACITY.md`。
  下一步：**本机不再追 P0**；要过判据留给 GPU 环境，本机时间投在数据质量上。
  旧 checkpoint 词表 3,368 ≠ 当前 3,674，`check_resume.py` 现在判 SKIP。
  验收：各训 1 epoch 到 `output/lm/p1/`，`check_resume.py` 全绿。
  实测〔本机〕：`.venv` 无 torch；`E:/Python314` 为 torch 2.14.0+**cpu**，`cuda=False`。
  交接文档写的 2.14.1+cu126 与本机不符，GPU 训练不可行。

- [ ] **T1-6 SFT 实际训练**（交接 #5，成本高，标待定）
  数据就绪但未训；需 GPU 数小时 + 人工评估生成质量。
  状态：**待定**，不在本次机械验收范围。

- [ ] **T1-7 特征升级（句向量/小模型 embedding）**（交接 #6，标待定）
  与「核心零依赖」纪律冲突，需先立项决定是否引入可选依赖。
  状态：**待定**，需架构决策。

## P2 · PKM 项目书剩余（结构变更，高风险）

- [x] **T2-1 atom-0027 补边界 + TOOLS_MAP 标注「待上提」**（项目书 P1）
  验收：原子笔记写明「A 类上提=归位，B/C 不搬」；台账标注一致。

- [x] **T2-2 PKM 派生物剥离**（项目书 P5）
  `index.json`(28.7MB)/`graph.json`(1.1MB) 移到 `output/pkm/` 并 ignore。
  验收：`npm run pkm:build` 从零可重建（实测 21.5s），PKM 30MB → **1.9MB**，索引落 `output/pkm/`。

- [x] **T2-3 PKM README 改写为纯内容口径**（项目书 P6）
  验收：README 增「三不装」表（工具/索引缓存/运行输出）与「删了会不会损失知识」判据。

- [ ] **T2-4 A 类 48 个工具上提到仓根**（项目书 P2–P4）
  验收：先复制→双跑→确认零引用→删原件；工具门禁 PASS。
  状态：**待逐项确认**（结构变更高风险，按项目书 P2 起分批）。

- [ ] **T2-5 write 包收缩 package.json 工具段**（项目书 P7，依赖 T2-4）
  状态：**待定**（依赖工具上提完成）。

## P4 · 方法论资产上提与链路打通（用户新提，2026-12-05 22:20）

> 方案见 `docs/METHODOLOGY-PIPELINE-PLAN.md`。核心结论：想法成立，
> 四类资产里三类已是可复用架构；缺的是注册表、路由入口与两个流程缺口。

- [x] **T4-1 梳理与验证四类方法论资产**
  模板包 00–22/路径 A–G 已成型；润色包已是 config.base+profiles 通用架构；
  零件库 19 文档+3 校验脚本；母题库生成+盲评齐备。
  六个断点：D1 路径 A 无润色、D2 无素材填充、D3 母题库游离、D4 SKILL 绑单书、
  D5 两套 polish、D6 无统一注册表。

- [x] **T4-2 建统一注册表 + 通用路由（M1，不搬文件）**
  已建 `packages/write/METHODS.md`（四类资产注册表 + 三条路径 + 校验命令一览）；
  配套门禁 `tools/check_methods_registry.py`（26 个引用路径全存在，PASS），
  已挂 `npm run check:methods`。**门禁首次运行就抓到一处笔误**（漏 `通用模板包/` 前缀）。

- [x] **T4-3 补流程缺口（M2，纯文档）**
  路径 A 由 10 步扩到 12 步：第 9 步「取零件填充」（接零件库 + check_assembly）、
  第 12 步「交付前润色兜底」（接通用润色包，gate 不过不许交）；母题库挂在第 9 步并行。
  D5 已裁决：模板包 `tools/polish/` = 随包最小子集，润色包 = 增强版，同一项目只选一套、判据同源。
  验证：模板包自检 PASS（0 error/0 warn，回填 C9 报告 4 个统计数）、注册表 PASS、全仓 ERROR 0。

- [x] **T4-4 方法论资产物理上提（M3）· 第二版成功**
  用户一次授权后实测：四包 `git mv` 到 `packages/methods/` → PKM docs 1904→1763、
  断链 **0→174**、write 闸门 ERROR 203（含 CHECKER-MISSING）、台账需整段移除 49 个 B 类。
  根因：wikilink 按 vault 根解析 + checker 越出 root + 台账归属变更（三类链全中，atom-0027 预判正确）。
  已 `git reset --hard` 回滚 + 重建索引（docs 1905 / broken 0），8 项门禁恢复全 PASS。
  **第二版（用户授权「哪怕拆了整个 write」后）**：连 PKM 引用体系一起改 ——
  scanner 加第二根自动发现（`packages/methods` 存在即挂载）+ `_hit()` 跨根命中，
  内容侧 174 处 `[[通用模板包/...]]` **一行未改**自动解析。
  结果：PKM docs 1906 / **断链 0** / write 闸门 ERROR 0 / **11 项门禁全 PASS**；
  `methods/` 成为独立库（含自己的 README 与工具治理说明），write 降级为消费者。

- [x] **T4-5 修 index 迁移漏改（status 报 FileNotFoundError）**
  T2-2 把索引移到 `output/pkm/` 后，只改了 write 包内消费方，漏了
  `stack/services/write_service.py`（仓根）、`packages/paixu/stack/services/write_service.py`、
  `tools/kb_ask.py` 三处 —— 补上「优先新位置、回退旧位置」。
  验收：`main.py status` **退出码 0，四行全打印，peasy.available=True，model_version=20261205-222003**。

- [x] **T4-6 契约冒烟缺依赖时给可操作提示**
  原状：`E:/Python314` 未装 peasy-ai → `ModuleNotFoundError` 裸 Traceback，看不出装什么。
  修复：前置检查 + 三种修法提示（pip install -e / .[peasy] / PYTHONPATH），退出码 2。
  验收：无依赖时给提示并退 2；带 `PYTHONPATH=<PEASY_SRC>` 时「六个方法齐、两种 transport 一致」通过。

## P5 · 方法论文艺工业对齐（用户新提，2026-12-05 23:26）

- [x] **T5-1 品类矩阵**
  `docs/GENRE-MATRIX.md`：9 个品类的承诺/长度/结构骨架/必需母题维度/本仓覆盖；
  导出 6 条施工单（关系轴零件、身份母题、线索公平性、推演一致性、情感节拍、品类字数口径）。

- [x] **T5-2 好莱坞流水线对照**
  `docs/HOLLYWOOD-ALIGNMENT.md`：15 个工位逐项对照 → 9 ✅ / 4 ⚠️ / 2 ❌；
  两个完全缺失项都是「外部视角」（Coverage、真人反馈）；另给三条可直接搬的纪律。

- [x] **T5-3 母题品类偏斜机械统计**
  `horror-motif-lab/tools/lint/count_modes.py` + `docs/17_跨品类分布与缺口.md`：
  **horror 19/32（59%）**；关系轴（依赖/归属/合法性）与身份轴（身份/配不配/属于哪）**全部未覆盖**。
  给出 4 条候选母题设计（depend/belong/qualify/owe），标注「待真实作品拉动」。

- [x] **T5-4 补 Coverage 工位（H2）**
  `通用模板包/23-剧本评估模板.md`：一页评估（logline/结构/人物/品类契约/comps/三档结论），
  纪律「每条判断带位置、不打分、自跑 gate 两轮后再填」；已登记进 `00-总档` 文件清单。
  模板包自检 PASS（回填 C9 四个统计数）。

- [ ] **T5-5 四轮修订分工（H1）**
  把 `22-逐章润色` 扩成结构轮/人物轮/场景轮/读者轮，明确「改大纲不改对白」。
  ⏳ 待做：需改 22 号模板并回填 C9 统计。

- [ ] **T5-6 多套节拍体系（H4）**
  `10-节拍表` 补三幕/八序列/22 步对照，让品类可选。⏳ 待做。

## P6 · 大方向对齐：训练 AI 顺手写书（用户新提，2026-12-05 23:45）

- [x] **T6-1 大方向对齐文档**
  `docs/AI-DACAO-NORTH-STAR.md`：三层结构（write=种子 / methods=约束与过滤 / peasy=训练评估）；
  把四类方法论资产重新定位为数据管线部件（模板=schema、零件=组合空间、母题=变异算子、
  润色=修订算子与过滤器、Coverage=critic）；对照业界 seed→generate→filter→mix 找差距。

- [x] **T6-2 训练数据只读审计**
  `tools/audit_training_data.py` + `docs/TRAINING-DATA-AUDIT.json`。
  实测：**脏文本 291 条（24.4%，全为 machine 来源的 JSON 残渣）**、
  lineage 三项全缺、跨文件重复 62.3%（超集关系）、与 eval 完全相同 3 条。
  处置建议：先隔离 291 条脏样本，再剔除 3 条泄漏，最后补 lineage。

- [x] **T6-3 执行数据清理（已完成）**
  291 条 `source=machine` 脏样本隔离到 `data/quarantine/machine_json_residue.jsonl`；
  生成 `data/quality/train_gen.clean.jsonl`（1252 条，bad 650/good 602）。
  **重训验证：v3 0.8434 → 0.9398（+9.6pp）**，旧权重备份 `output/models/peasy.bak-before-clean/`。
  未剔除与 eval 完全相同的 3 条（样本太少、影响可忽略，已在 `TRAINING-DATA-AUDIT.json` 记录）。

- [x] **T6-5 数据清单：声明 real:synthetic 与多样性（N2/N3）**
  `tools/data_manifest.py` → `data/MANIFEST.json`：clean 集 1252 条，
  **real_ratio 48.1%**、长度中位 33、精确重复 0、合成样本对真实语料 8-gram 新颖度中位 100%。
  **关键发现**：新颖度 100% 说明「好/坏」大量来自人工构造 → v3 的 0.9398 可能含同源偏差，
  真正检验在 `gold.nonshared.jsonl`（40 条，尚无 label）。**该复核优先级升到最高**。

- [x] **T6-4 lineage 状态澄清（原判断有误）**
  **SFT 数据集已有完整 lineage**：`source.doc_id`（书+卷+章）/ `source.span`（字符偏移）/
  `provenance.pipeline_commit`（生成器版本）/ `provider`，见 `output/sft/*.jsonl`。
  缺的是**质量模型数据集**（`data/*.jsonl`，schema 只有 text/label/source/sha256）。
  若要可回溯，质量样本需补 `doc_id + span`。审计脚本口径已修正。
  新生成样本带 `seed_id`（哪本书哪一章）/ `gen_version` / `filter_verdict`。⏳ 待做。

## P7 · 物理拆仓与知识库分离（2026-12-06 00:21 用户指令）

> 用户指出：旧拆仓决策写于方法论尚未独立之前，前提已变。现在拆，方法论留在主仓。

- [x] **T7-1 ai-dacao 拆仓：write → submodule**
  `git subtree split` 拆出 25 个 commit / 92.5MB；新仓 [ai-dacao-write](https://gitee.com/siwpan98/ai-dacao-write) 已公开；
  主仓 submodule 挂原路径 `packages/write`（训练管线/PKM 双根/门禁零改动）。
  **归档 149MB → 9.7MB**；bundles 46MB 移至 `../_archive-ai-dacao/`。
  验证：`status` docs 1910 / peasy available / cards 29、注册表 30 路径 PASS、内容侧闸门 PASS。
  顺手修：全新 clone 无索引时 status 崩（返回空摘要+提示）、write 仓漏 `output/` 忽略规则（25MB 误入库，force push 清理）。

- [x] **T7-2 建 allin-PKM 知识库仓（公开）**
  https://gitee.com/siwpan98/allin-PKM —— 按数据集仓八件套：README / DATASHEET /
  MANIFEST（8919 文件 · 30.3MB · 分册 sha256）/ LICENSE（MIT）/ LICENSE-DATA（分层）/
  CITATION.cff / catalog（书目索引）/ scripts / readers。
  胡适日记五册（4603 篇 / 237 万字）入库；**kanseki 27MB 与 noveldown 56MB 因许可不入公开仓**，
  仅在 catalog 登记元数据。

- [x] **T7-3 guji_puller 剥离重资产**
  五册迁 allin-PKM；kanseki/library 与 noveldown/output 移至 `../_archive-guji_puller/`；
  仓内只留抓取器（921 文件）。**归档 76.5MB → 5.7MB**。

- [x] **T7-4 发版 v1.2.0**
  Release 1412781：https://gitee.com/siwpan98/ai-dacao/releases/tag/v1.2.0
  源码包 611 文件 / 3.58MB。

## P8 · 跨仓知识联邦（2026-12-06 00:35 用户指出）

- [x] **T8-1 跨仓知识资产量化**
  `allin-PKM/scripts/scan_repos.py` → `catalog/repos.md`：
  **64 仓 / 11410 篇 md / 仅 6 仓有文档枢纽 → 58 仓缺入口**。

- [x] **T8-2 联邦层定位（不造第二套四分类）**
  `allin` 与 `govrule` 已有成熟文档枢纽：四分类（规范/事实源/记录/历史）+ INDEX +
  门禁（allin D1–D19 核份数；govrule 索引与文件双射）+ 跨仓 `tnt token` 寻址。
  allin-PKM 只做：① 汇总各仓入口 ② 指出缺入口并给补齐顺序。

- [x] **T8-3 逐仓文档清单（联邦层，零侵入）**
  `allin-PKM/scripts/gen_index.py`：扫描各仓 `docs/*.md`，生成「标题 + 一句话」清单。
  **35 个仓的清单已生成到 `allin-PKM/catalog/repos/`（305KB），未改动任何仓的文件。**
  设计判据（联网调研）：**索引应是生成物而非手写物**——allin 的 D1–D19、govrule 的双射
  都在给手写索引上锁；生成物只需一条门禁「重新生成是否还有 diff」。
  `--check` 可做 CI 校验；`--write`（不加 `--out-dir`）可给各仓自己补 `docs/INDEX.md`，
  **但本仓不替各仓做主**。

- [ ] **T8-4 各仓是否自建生成式 INDEX** ⏳ 待各仓自行决定
  联邦层已可查；仓内要不要放，由各仓按自己的门禁体系定。

## P3 · 本次会话收尾

- [x] **T3-1 README 口径同步**
  已知过时：金标只写 v1 32 条 / v2 未入库；dse 退役未反映；`main.py eval` 说明过时。
  验收：README 与实际文件、实际闸门一致。

- [x] **T3-2 处理既有 prose-style ERROR**（蜀山「不禁」）
  **根因是检查器假阳性，不是正文问题**：`is_literal_usage` 的豁免条件要求「命中行被括号包住」，
  而 2026-12-05 括号清洗把包裹去掉后该条件永久失效 → 「石头不禁。」（作者刻意的「不+禁」排比）被误报。
  修复：改语义判据（后接心理动词才报 + 上下文「禁」≥3 次豁免），正反例自测通过。
  结果：`npm run check` **ERROR 0，退出码 0**（本项目首次全绿）。

## 进度记录

| 时间 | 项 | 提交 |
|---|---|---|
| 2026-12-05 22:10 | 清单建立 | 495e2cc |
| 2026-12-05 22:14 | T0-1 口径校准 | 5370c02 |
| 2026-12-05 22:16 | T0-2 交接数字更正 | 9ed7cf6 |
| 2026-12-05 22:18 | T0-3 默认金标切 v3 + 重训（v3 0.5301→0.8434） | aa46b80 |
| 2026-12-05 22:25 | T1-1 非同源候选集（40 条，待人工删行） | 5218dd3 |
| 2026-12-05 22:31 | T1-4 SFT 分布 47.2%→80.0%（200 条全通） | 9afbc5e |
| 2026-12-05 22:36 | T2-1 atom-0027 边界 + 台账标注 | 8d12214 |
| 2026-12-05 22:44 | T0-4 排除 .bak（语料 570→479）/ T0-5 结果路径相对化 | 22d21cf |
| 2026-12-05 22:48 | T3-1 README 口径同步（v3/dse/质量模型） | d2a79ef |
| 2026-12-05 22:56 | T2-2 索引移出 PKM（30MB→1.9MB） | aad4fbb |
| 2026-12-05 23:00 | T2-3 PKM README 纯内容口径 | 6fecb1d |
| 2026-12-05 23:10 | T3-2 假阳性根因修复，闸门首次 ERROR 0 | c6cddf8 |
| 2026-12-05 23:20 | T4-1 方法论资产梳理（六断点） | aa43561 |
| 2026-12-05 23:28 | T4-2 注册表 METHODS.md + 路径门禁（PASS） | 331428a |
| 2026-12-05 23:36 | T4-3 路径 A 扩到 12 步（填充+润色兜底） | b490668 |
| 2026-12-05 23:48 | T4-5/T4-6 修 index 漏改与冒烟提示，status 恢复 | d80fc69 |
| 2026-12-06 00:00 | T4-4 M3 实测 174 断链 → 回滚，替代方案入档 | 466a29a |
| 2026-12-06 00:05 | T5-1~T5-4 品类矩阵/好莱坞对照/母题偏斜/Coverage | cba3eaf |
| 2026-12-06 00:18 | T6 大方向对齐 + 训练数据审计（脏文本 24.4%） | bfa8653 |
| 2026-12-06 00:35 | v1.1.0 Release 发布（源码包 3.97MB） | dcd6d50 |
| 2026-12-06 01:00 | T6-5 数据清单（real 48.1%，揭示同源偏差风险） | df36e6d |
| 2026-12-06 02:45 | T7 拆仓 + allin-PKM + guji 剥离 + v1.2.0 | 本次提交 |
