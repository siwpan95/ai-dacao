# 数据台账（2026-12-04）

生成命令：`python main.py ledger` → `data/ledger.json`

## 当前来源

| 类型 | 路径 | 数量 | sha256 前缀 |
|---|---|---|---|
| 人工反馈 | `output/labels/quality.jsonl` | 1 | `b3b16a54…` |
| 机器生成 | `output/dacao-gen.txt` | 300 | `d01423e5…` |
| 人写正文 | `packages/write/**/正文` | 272 文件 | `f2e70d3f…` |
| 金标 | `eval/gold.jsonl` | 32 | `9b…`（见 data/ledger.json） |

## 金标集

- 32 条手写：16 good（生活化叙述）、16 bad（模板腔、无标点、重复、平句、黑话、清单腔、连接词堆砌）；
- 评测对象是「规则 + 模型」系统，不单看分类器；
- 当前：system_accuracy **0.844**，ECE **0.278**，rule_reject 5/5 命中 bad；
- 阈值：accuracy ≥0.75、ECE ≤0.35，`python main.py eval` 不过即退出 1。

## 边界

- 32 条仍是小样本回归，不是领域金标集；下一步扩到 100+ 并分组；
- bad 样本是手工构造，分布与真实生成稿有差；
- 台账只记来源与指纹，不记每条训练样本全文；需要逐条溯源时再展开。
