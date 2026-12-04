# 自动评审：把人审从「必经」改成「弃权才看」

> 人审没人 = 流程空转。改用选择性分类（selective classification）：
> 规则硬门 + 模型置信度 + 弃权（park）。能自动判的自动判，判不了的挂起，不阻塞。

## 三路

| 决策 | 条件 | 去向 |
|---|---|---|
| `-` reject | 硬门失败（空/长度/重复/禁用词）；或模型判 machine 且置信 ≥0.75 | ledger，进负样本 |
| `+` accept | 硬门全过；模型判 human 且置信 ≥0.75、margin ≥0.10 | ledger，进正样本 |
| `?` park | 其余（不确定） | parked.jsonl，**不阻塞**、不进训练 |

阈值不是拍的：按「误收成本 vs 弃权成本」定；当前先用 0.75/0.10，等有 50 条人工金标再校准。

## 实测

| 场景 | 样本 | 结果 |
|---|---|---|
| 模型 | 600 条（human 300 / machine 300，write 全仓） | textcnn CV **0.945** / macro F1 0.945 |
| 机器稿 | 10 条生成 | **reject 10，coverage 100%** |
| 人写稿 | 6 条《格物录》正文 | **accept 4 / reject 1 / park 1**，coverage 83% |

说明：机器稿被全判 AI-like，是模型真在区分，不是规则拍死；人写稿有 1 条误拒，
这就是「无金标校准」的代价，阈值后续要按误拒率调。

## 为什么不是「全自动真值」

- 自动评审只能给**相对判断**（像人/像机器），不是文学质量真值；
- LLM/分类器都有偏置（长度、位置、自偏好），不能当裁判；
- 所以保留 `park`：不确定的样本不参与训练，也不阻塞生产，等有金标再回填。

## 用法

```bash
python tools/auto_review.py \
  --archive output/archive \
  --model output/model.json \
  --ledger output/auto-ledger.jsonl \
  --parked output/parked.jsonl \
  --min-confidence 0.75 --min-margin 0.10
```

`ledger` 的 `+/-` 可直接被 `--apply` 消费；`parked` 单独留档，定期程序抽样复核（不需要专人）。

## 下一步

1. 把 `auto_review` 接进 `tools/loop.py`：生成后直接自动判，不再产出待人工填的 review.md；
2. 用 50 条人工金标校准阈值，报误收率/误拒率/覆盖率，再决定是否放宽；
3. parked 每周抽 20 条（程序随机 + 规则分层），只做审计，不阻塞主线。
