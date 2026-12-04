# 施工日志

格式：`T编号 | 日期 | 改前 → 改后 | commit | 备注`
没有日志的项不算完成。

| 编号 | 日期 | 改前 → 改后 | commit | 备注 |
|---|---|---|---|---|
| T01 | 2026-12-04 | CI 锁 `peasy-ai==1.1.0`（无 quality 模块）→ `>=1.8,<2` | `6723106` | 干净 venv（1.12.0）实测 `status` rc=0 |
| T02 | 2026-12-05 | gate 21.8 s → **2.8 s**；pipeline 25.4 s → **6.2 s** | 本轮 | 三档（fast/deep/hygiene）+ fast 档检查器并发（4 路）；结果一致：错误 0 / 警告 2 / 提示 271 |
| T03 | 2026-12-05 | 残留 3.0 MB（`packages/peasy-ai` 1.4 + `output/peasy-test` 1.6）→ 0 | 本轮 | 冗余三查：代码零引用、`bundles/peasy-ai.bundle` verify 通过；`PEASY_RELEASE.md` 标注过期 |
| T04 | 2026-12-05 | `F:/models` 7 处 → **0** | 本轮 | 6 处代码/配置 + README 一行；`span --tokens` 默认改 None |

## T04 的一个副作用（必须记账）

去掉硬编码后，评测不再自动挂载 `F:/models/.../tokenizer.json`。实测两种口径：

| 口径 | accuracy | precision_good | recall_good | ECE | 报告字段 |
|---|---|---|---|---|---|
| 无 tokenizer（char 退回） | 0.781 | 0.696 | 1.000 | **0.224** | `tokenizer: "none"` |
| 有 tokenizer（sha256:dc637cbf6a67） | 0.781 | 0.696 | 1.000 | **0.192** | `tokenizer: "sha256:dc637cbf6a67"` |

判定结果完全相同，**只有 ECE 变了 0.032**。

这说明两件事：

1. 历史报告里的 ECE 0.192 是**依赖仓外文件**得出的；换机（无该文件）会静默得到 0.224。
   这正是 R5「对象注入绕过 tokenizer spec」的真实代价，此前只被记成「可能导致抖动」。
2. 基线对比（T18）必须把 `tokenizer` 口径写进报告并参与比较：
   口径不同时拒绝比较（退出码 2），而不是给出一个「看起来正常」的差值。

已在 `tools/eval_gold.py` 的输出里增加 `tokenizer` 字段（`none` 或 `sha256:<12位>`）。
