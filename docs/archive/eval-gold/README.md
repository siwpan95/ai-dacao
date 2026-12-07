# eval 金标快照归档（2026-12-07）

> 全哥放行：他机能用来自我校准、且重新获取成本高/结果不确定的内容入 `docs/archive`。
> `.gitignore` 是为了避免垃圾，不是让开发过程不透明——故此 README 同时交代**每个工作稿怎么再生成**。

## 归档文件

| 文件 | 条数 | 来源 | 用途 |
|---|---|---|---|
| `gold.v2.jsonl` | 125 | `tools/build_gold_candidates.py --finalize`，源为 `packages/write` 正文 + `paixu` 真实生成输出 + 旧 gold 16 条 | **过拟合校准**：32 条金标 accuracy 0.9062，换 125 条 v2 掉到 **0.672**（generated 类仅 8.1%）。见 `docs/GOLD-V2-RESULT.md` |
| `gold-candidates.jsonl` | 125 | 同上，未 finalize 的原始候选（含 `book`/`seed`/`origin` 来源字段） | 复核起点；字段比 v2 更细，v2 归一后丢了这些元数据 |

**为什么归档而不是只留脚本**：源依赖 `packages/write` submodule 的实际版本与 `paixu` 生成器状态，
抽样虽定点播种，源语料一变就得不到同一批 125 条。他机要复现「0.9062 → 0.672」这个结论，
直接用这份快照最稳。

## 本机复核结论（2026-12-07，工作稿）

- 125 条 schema 完整：id 全、唯一；source×label 合理（handwritten/good 72、generated/bad 37、constructed/bad 16）。
- **2 个同源模板簇、涉及 39 条**：其中 37 条 bad 共享尾句「…话糙理不糙，凑合能发。」
  → 53 条 bad 里 70% 来自同一模板，多样性被高估。建议留 88、剔 37。
- 复核脚本与结果（工作稿，不入档）：`tools/review_gold_candidates.py` →
  `eval/annotation/candidates_review.{json,md}` + `candidates_cluster_drop.json`。

## `eval/annotation/` 怎么再获得（全部有脚本）

该目录被 `.gitignore` 忽略，但 7 个产物全部可再生成，不需要人工索要：

| 产物 | 生成命令 |
|---|---|
| `preannotated_300.csv` / `preannotate_manifest.json` | `python tools/preannotate.py` |
| `adversarial_candidates.jsonl` / `adversarial_manifest.json` | `python tools/build_adversarial.py` |
| `candidates_review.json` / `.md` / `candidates_cluster_drop.json` | `python tools/review_gold_candidates.py` |

成品冻结集另走 `python tools/freeze_eval.py`，只读 `gold-graded.jsonl` + `gold.v3.jsonl`，
输出 `eval/eval_frozen_v1.jsonl` + `freeze_report.json`（这两个已入库）。
**`freeze_eval.py` 不生成 `annotation/` 目录。**

## 注意

- 这两份快照是**施工中间态**，不是最终金标；最终冻结集是 `eval/eval_frozen_v1.jsonl`（16 条全 good，n_neg=0）。
- `gold.v2` 的 125 条中有 42 条 good 在 v3 阶段被剔；v3 另混入 30 条无 id 的 book-only 同源构造样本，仅用于泄漏检查。
