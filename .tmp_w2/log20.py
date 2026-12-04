import pathlib

p = pathlib.Path('G:/repos/ai-dacao/docs/CONSTRUCTION-LOG.md')
t = p.read_text(encoding='utf-8')
t = t.rstrip() + """

| T20（提前） | 2026-12-05 | 训练后无条件改现役 → **金标门否决** | 本轮 | 提前实施：这是 P0 级污染源 |

## T20 为什么必须提前（施工中发现的第三个真缺陷）

跑 strict 全链时，一次训练把现役模型从 `20261204-192436` 换成了 `20261205-005838`。
两个模型在金标上的表现：

| 模型 | 训练 val | 训练 test | 金标 accuracy | precision_good | ECE |
|---|---|---|---|---|---|
| 20261204-192436（旧，已回滚恢复） | 0.854 | 0.843 | **0.781** | 0.696 | 0.224 |
| 20261205-005838（新，被晋升） | 0.874 | 0.888 | **0.750** | 0.667 | 0.253 |

训练指标更好、金标更差。原因是晋升用 `val_accuracy` 择优，而 val 来自同一份构造数据集
（人写 + 退化 + 机器），与金标的分布不同源。

后果不是「模型差一点」，而是：**每跑一次 pipeline 都可能悄悄换掉现役模型，且没有任何提示**。
这条不修，后面所有基线对比（T18）都建立在流沙上。

修法（在 `peasy_service.train_reviewer`）：

1. 训练前先量一次金标（事后无法再测「旧模型」）；
2. 训练后若 `promoted`，再量一次新模型的金标；
3. 新金标低于旧金标（容差 0.005）→ 调 `model_store.rollback()`，`promoted` 改 False，
   返回 `rejected_by_gold` 记录前后数字与版本。

实测证据（连跑三次 pipeline）：

```
run 1  promoted False  rejected False  val 0.874
run 2  promoted False  rejected True   val 0.864   ← 晋级后被金标门回滚
run 3  promoted False  rejected True   val 0.864   ← 同上
eval   0.781 / 0.696 / 0.224  version 20261204-192436   ← 基线未被污染
```

遗留：`train` 返回的 `version` 仍是「训练产物版本」，回滚后与现役版本不同。
T14 改 state 结构时把两者分开（`trained_version` / `active_version`）。
"""
p.write_text(t + "\n", encoding='utf-8', newline='\n')
print('log updated')
