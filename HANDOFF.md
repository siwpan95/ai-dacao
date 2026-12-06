# 交接清单（2026-12-06 阶段收尾）

## 一、结论

**方法论已独立成库，内容已拆为独立仓，训练主线在本机跑到「流程验证」这一层。**

| 结论 | 依据 |
|---|---|
| 训练 AI 是主线，写书是种子生产 | `docs/AI-DACAO-NORTH-STAR.md` |
| 方法论不再随内容走 | `packages/methods/`（219 文件）+ PKM 双根 |
| 正文不再拖累代码仓 | write → submodule，归档 **149MB → 9.7MB** |
| 数据质量比训练量更值钱 | 清理 291 条脏样本 → 质量模型 **+9.6pp** |
| 本机只适合验证流程 | `docs/TRAINING-CAPACITY.md`（CPU 3.5min/epoch，P0 差 0.7 点，**不再追**） |

**状态：可运行、可复现、可交接。仍未产出可用模型。**

## 二、资产位置（2026-12-06 现状）

> **路径口径**（遵循 allin 事实源，**不自建第二套**）：
> - **本机盘位、工作区 / 归档区落点、运行时版本，一律查
>   [`allin/docs/事实源/机器/SIWPAN/SIWPAN.md`](../allin/docs/事实源/机器/SIWPAN/SIWPAN.md)（`@SIWPAN`）。**
>   本文**不复述这些值**——机器事实的单一真相源在 `allin/docs/事实源/机器/`，
>   按 `机器分区索引.md` §0「同一条事实只写一份」执行。
> - 文档与脚本一律不写死盘符：`<REPO_ROOT>`（工作副本父目录）、`<ARCHIVE_ROOT>`（归档区，
>   **与工作副本不同目录**）。脚本靠 `ROOT.parent` 推导；`peasy-ai` 用 `PEASY_SRC` 覆盖。
> - 历史记录（`docs/SMOKE-*.md`、审校报告）里的绝对路径**保留原样**——那是当时的证据，改了失真。

| 项 | 位置 |
|---|---|
| 主仓 | `<REPO_ROOT>/ai-dacao` · Gitee `siwpan98/ai-dacao` · tag `v1.2.0` |
| 内容仓 | `<REPO_ROOT>/ai-dacao-write`（主仓 submodule）· Gitee `siwpan98/ai-dacao-write` |
| 知识库仓 | `<REPO_ROOT>/allin-PKM` · Gitee `siwpan98/allin-PKM`（公开） |
| 旧仓历史 | `<ARCHIVE_ROOT>/ai-dacao/bundles/`（46MB，**不进 git**；本机已按机器分区规范从工作区迁出） |
| 剥离的古籍语料 | `<ARCHIVE_ROOT>/guji_puller/{library,output}`（27MB + 56MB，**不公开**）；同目录下五册语料与 `allin-PKM` 重复，可清 |
| Cordis 运行时 | `<REPO_ROOT>/allin/vendor/cordis/src`（`CORDIS_SRC` 可覆盖） |

## 三、验收命令（当前全部可用）

```bash
cd <REPO_ROOT>/ai-dacao
export PYTHONPATH="<REPO_ROOT>/peasy-ai/src"

# 1 主链路
.venv/Scripts/python.exe main.py status
# 期望：write docs 1910 / links 3125 · paixu 来源 methods · peasy model_ready=True · cards_total 29

# 2 契约与方法论
python tools/contract_smoke.py                          # 六个方法字段齐、两种 transport 一致
python packages/write/tools/check_methods_registry.py   # 30 个引用路径，缺失 0

# 3 内容侧（在 submodule 里）
cd packages/write && npm run check                       # 放行判定 PASS（错误 0）
```

## 四、本轮（2026-12-05 → 12-06）完成的事

| # | 事项 | 结果 |
|---|---|---|
| T4-4 | 方法论上提 `packages/methods/` | PKM 双根，174 处链接零改写，断链 0 |
| D4 | 润色技能品类化 | SKILL 不绑书，参数从 profile 读，`use` 强制校验 `min_han` |
| T5 | 品类矩阵 / 好莱坞对照 / Coverage 模板 | 15 工位对照：9 ✅ / 4 ⚠️ / 2 ❌ |
| T6 | 数据审计 + 清理 | **发现 24.4% JSON 残渣脏样本**，清理后 **+9.6pp** |
| T6-5 | 数据清单 | `real_ratio 48.1%`、合成新颖度 100% → **揭示同源偏差风险** |
| T7 | 物理拆仓 | write → submodule，归档 **149→9.7MB**，v1.2.0 发布 |
| T7-2 | allin-PKM | 胡适日记五册 30.3MB + 合规分层（受限语料只登记元数据） |
| T7-3 | guji_puller 瘦身 | 归档 **76.5→5.7MB** |
| T8 | 跨仓联邦索引 | 64 仓 / **仅 6 仓有枢纽** / 35 仓文档清单 |
| T5-5/5-6 | 模板补课 | 四轮修订（改大纲不改对白）+ 多套节拍（一套为主） |
| T1-5 | P1 CPU 训练 | 2.7M token，3.5min/epoch，ln(V) 54.4%→50.7% |

## 五、待办（按「谁能做」分）

### 只有用户能做

| # | 事项 | 为什么卡住 |
|---|---|---|
| T1-2/T1-3 | **非同源金标 40 条人工标注** | `eval/gold.nonshared.jsonl` 没有 label。没有它，v3 的 0.9398 有几分真说不清——训练集与金标同源，可能高估 |

### 机器能做但本轮未做（按收益排序）

| # | 事项 | 说明 |
|---|---|---|
| T6-5 | 质量模型数据补 `doc_id/span` | 现在只有 `source` 大类，无法回溯到「哪一章哪一句」 |
| T2-4/T2-5 | write 工具上提 48 个到仓根 | 跨 submodule 移动，风险中等，收益待评估 |
| T8-4 | 各仓自建生成式 INDEX | 脚本已就绪（`allin-PKM/scripts/gen_index.py --write`），各仓自行决定 |
| T1-6/T1-7 | SFT 实际训练 / 特征升级 | **本机不建议**：见 `TRAINING-CAPACITY.md`，>1h 的活留给 GPU |

### 需要环境

| 事项 | 缺什么 |
|---|---|
| 过 P0（ln(V) ≤50%） | 差 0.7 点。本机可以跑但要 27 分钟，**判定为不值得**；有 GPU 时优先做 |
| 训出可用语言模型 | 本机只有 CPU（torch 2.14.0+cpu），0.5M 参数只能「像中文」 |

## 六、已知的坑（省下一次踩）

1. **`cmd &` 会丢训练**：shell 退出回收进程，重定向到文件时块缓冲会吞掉全部输出（实测 0 字节）。用 `python -u` + 任务工具。
2. **Gitee 空仓不能设为公开**：必须先 push，再 `PATCH private=false`。
3. **全新 clone 没有索引缓存**：`main.py status` 会因缺 `output/pkm/index.json` 崩——已修为返回空摘要 + 提示。
4. **submodule 仓的 `.gitignore` 是独立的**：父仓有 `output/` 规则不代表子仓有，25MB 索引曾误入库。
5. **`git archive` 在 `core.autocrlf=true` 下转 CRLF**：解压后自检必失败，发布包要 `-c core.autocrlf=false`。
6. **Gitee 自动给每个 tag 挂整仓归档**：拆 submodule 后新 tag 是 9.7MB，但**旧 tag（v1.0.0/v1.1.0）仍是 149MB，删不掉**。

## 七、下一步建议（交接给下一手）

1. **先做 T1-2**：人工标完那 40 条，拿到诚实分数，再谈任何模型改进。否则一切提升都可能是自欺。
2. 若没有 GPU：本机继续做**数据质量**（ROI 最高，已验证 +9.6pp），别碰长训练。
3. 若有 GPU：按 `TRAINING-CAPACITY.md` 的外推表选配置，P0 优先于「更大模型」。
4. 方法论侧：`packages/methods/` 已有统一注册表（`METHODS.md`），新增资产先登记再落地。

## 八、ModelScope 纳入 AI 开发进度（2026-12-06）

**ModelScope（魔搭社区，`modelscope.cn`）纳入模型/数据来源清单**——阿里系 AI 开源社区，
模型 / 数据集 / 创空间资源丰富，国内下载比 HF 稳。

对本仓的接入口径（口径不变的三条）：

- **来源标注**：训练链路的数据与权重来源记录时写「HF / ModelScope」二选一，不混写；
- **Qwen 等大模型仍是资源**（词表 / 参照 / 语料源，见 `docs/TRAINING-GUIDE.md` §4）——
  优先从 ModelScope 取快照目录，本仓不被训练的对象只有质量判定模型；
- **可复现**：快照目录进 `DATA_LEDGER` 时带来源与版本（revision / 快照日期），换机按
  `TRAINING-GUIDE` §5 复现清单执行。

## 九、本地缓存接入（1.3.0，2026-12-06）

| 工具 | 作用 | 〔本机 @SIWPAN 时点实测〕 |
|---|---|---|
| `tools/model_cache.py --json` | HF/ModelScope 缓存台账（复用 peasy 探测，不重写） | HTDemucs 80MB 就绪 / Qwen 953MB 就绪 / PDF-Kit 17G **43 个 `.incomplete` 不就绪** |
| `tools/extract_pdf_corpus.py` | PDF→语料 jsonl；残缺缓存降级 pymupdf，显式 pdfkit 被拒（exit 3） | 样本 32 页全部提取；来源标 `local_pdf`，不冒充模型产出 |
| `tools/separate_audio.py` | HTDemucs 缓存探测 + 四轨分离 | 离线加载 1.7s / 1s 音频分离 9s，wav 落 `output/` |

口径：来源只写 HF / ModelScope 二选一；权重 / 语料 / 分轨都不进 git；工具不写盘符
（探测根走 `HF_HOME` / `MODELSCOPE_CACHE`，`--peasy-src` / `PEASY_SRC` 覆盖）。
Qwen 缓存 tokenizer 经 `AI_DACAO_TOKENIZER` 在 paixu 链路加载并计数通过。

## 十、外部调用已训练模型（1.4.0，2026-12-06）

`tools/model_cli.py` 是仓内模型的外部入口（子进程直调、只读、单行 JSON）：

| 子命令 | 模型 | 外部用法 | 口径 |
|---|---|---|---|
| `manifest` / `classify` / `route` | quality 质量判定（判别式，金标门晋级） | `--text` / stdin 逐行 / `--jsonl`（保留 id） | 真实可用；manifest 读磁盘完整清单（metrics 不丢） |
| `generate` | `output/lm/` 0.5M smoke | `--prompt` / `--tokens`；委托 `tools/sample_lm.py` | **强制 `status=smoke` / `production_ready=false`**；禁当对外服务 |

模型目录：`AI_DACAO_QUALITY_MODEL_DIR`（默认 `output/models/peasy`）；peasy 实现：
`--peasy-src` / `PEASY_SRC` / 同级仓；都不写盘符。契约测试
`tools/test_model_cli.py` 6 项全过〔本机 @SIWPAN 2026-12-06〕。
**别把两个模型混成一个"AI"**——一个是判别器，一个是 0.5M 流程验证底座。
