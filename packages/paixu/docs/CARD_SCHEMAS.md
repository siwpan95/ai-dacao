# L4/L5 套版与后台流水线

## 套版（`taxonomy/cards.yaml`）

### L4 生活卡

| 字段 | 问什么 | 硬门 |
|---|---|---|
| `place` | 这事发生在哪（街/店/屋/城/村） | 必填 |
| `time` | 什么时候（早/午/夜/季节） | 必填 |
| `action` | 人在做什么（吃/买/走/住/做工） | 必填 |
| `cost` | 花了什么（钱/粮/时间/人情） | 可选 |
| `info_channel` | 消息怎么传（口信/告示/报纸/网络） | 可选 |
| `sensory` | 哪个感官细节让人信（气味/声音/温度） | 可选 |

### L5 接口卡

| 字段 | 问什么 | 硬门 |
|---|---|---|
| `conflict` | 谁跟谁、为了什么起冲突 | 必填 |
| `stake` | 失败会失去什么 | 必填，且不能与 conflict 同一句 |
| `info_gap` | 谁不知道什么 | 可选 |
| `taboo` | 越界触发什么代价 | 可选 |
| `protagonist_position` | 受益者/边缘人/bug | 可选 |

依据：SFWA 的 Daily Life 问题表、Worldbuilding Magazine 清单、Scene Card 模板。

## 后台流水线（一次启动，2 小时）

| 任务 | 脚本 | 做什么 | 日志 |
|---|---|---|---|
| 拉料 | `tools/fetch_worker.py` | 先 `guji pull --all`，再拉虚阁网沈从文/郁达夫，落 `output/raw/` | `output/pipeline/fetch.jsonl` |
| 拆解 | `tools/decompose_loop.py` | 每 5 分钟扫正文/古籍/raw，增量出 L4/L5 卡 | `output/pipeline/decompose.jsonl` |

两个都设 2 小时，到点各自退出；拆解晚 20 秒启动，避免空扫。

## 第一轮踩的坑（已修）

1. **源太杂**：设定集、文风卡、模板都被拆成「接口卡」，字段是随便一句含「但」的话。
   → 只收 `正文/`、`library/`、`raw/`，跳过模板/PKM/零件库。
2. **表格/加粗段落**混进来 → 段落含 `|`、`**`、`##`、`字段` 直接丢。
3. **conflict 与 stake 同一句** → 去重：stake 必须另找一句，否则进 review。
4. **没有叙事主语** → conflict/stake 必须含「他/她/我/你」。

收紧后一轮：133 张（interface 117 / life 16），pass 10、review 123。
pass 率低不是坏事——review 是明确缺口，不再用数量掩盖。

## 下一步

- 拆解器第二轮：对话段落单独处理（现在引号句字段很脏）；
- L4 的 `cost`/`info_channel` 用更具体的模式（银钱单位、口信/告示），别用泛词；
- review 卡人工抽 20 张，决定是补筛子还是退回收料规则。

## 两小时后台终报（2026-12-04 07:10 → 09:10）

| 任务 | 结果 |
|---|---|
| 拉料 `fetch_worker` | 2h，3 条日志：guji pull --all 成功；沈从文 / 郁达夫经 noveldown 拉取 PASS |
| 拆解 `decompose_loop` | 24 轮，每 5 分钟一次，增量去重 |
| 产物 | `output/cards/auto.jsonl` **136 张**（interface 118 / life 18） |
| 硬门 | pass **5** / review **131** |
| 来源 | write 135 / guji_puller 1；新拉的 2 份 txt **0 张卡** |

结论：流程确实无人跑满两小时且幂等；但拆出的卡 96% 停在 review，
外部新拉语料一条都没过筛。下一步不是再拉，是**给外部文本加专门套版与筛子**
（现在只认 write 的段落形态），否则拉料等于白拉。
