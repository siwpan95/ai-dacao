# 三仓架构与最小批次试点结论（v1.35.0）

## 链路

```
write（事实源：正文/设定/模板/零件）
  ├─ PKM 标签索引（115 条，schema 3）
  └─ 校验器（package/doc/pkm/rules/world-bible…）
        ↓ 索引优先，40 ms
paixu（生成/选样/训练/闭环）
  ├─ 生成 → 评审队列 → dataset → 训练 → 模型卡
  └─ 指纹/TRPG/L4-L5 卡（派生，不入 write）
        ↓ fit/predict 契约
peasy-ai（分类器/3-gram 打分）
        ↑ 结果只回模型卡/队列，不直接改 write
```

## 接口现状

| 链路 | 机制 | 状态 | 阻碍 |
|---|---|---|---|
| write → paixu | `--write-scan` 读 `标签索引.jsonl` | ✅ 40 ms / 29 卡 / 25 模板 / 1 润色 profile | 无 |
| write → paixu | 评审 `px-…` + ledger | ✅ smoke 每 5 分钟验证 | 无 |
| paixu → peasy-ai | 模型后端 `fit/predict/save/load` | ✅ linear/textcnn/MLP 同契约 | 无 |
| peasy-ai → paixu | 3-gram 重排 / 分类 | ✅ `--rerank markov` / `--train` | 无 |
| paixu → write | 模型结果回写 | ❌ 只写模型卡与队列，不自动改 write | 需人审；设计如此 |

## 最小批次试点（实跑）

| 步骤 | 结果 |
|---|---|
| 数据集 | 104 条（human 52 / machine 52），来自《格物录》正文 + 生成 |
| 训练 | textcnn 10 epoch，**5 折 CV 0.375 / macro F1 0.273** |
| 逐类 | human F1 **0.00**；machine F1 0.55 |
| 推理 | 3 条样本 exit 0，label/confidence 正常输出 |
| 挑样 | 5 条按 uncertainty 降序 |
| 归档 | 10 条，id 正常 |
| 闭环队列 | 3 条，提示覆盖率 <20% |
| 全仓检查 | 0 ERROR / 0 WARN / 2 INFO，gate PASS |

**结论：管道不堵，数据堵。** 机械链路全部 exit 0，但 52 条/类的训练量不足以学到 human 特征；
按「CV 不升不 promote」的闸门，这次模型只能留候选，不能上线。

## 是否构成运行阻碍

| 项 | 判定 | 说明 |
|---|---|---|
| write 校验链 | **不阻碍** | `npm run check` PASS；world-bible 0 ERROR/0 WARN |
| write → paixu 索引 | **不阻碍** | 索引优先，40 ms；不再重扫 Markdown |
| 生成 → 评审 → 队列 | **不阻碍** | 最小批次实跑 exit 0 |
| 训练 → 模型 | **阻碍（数据）** | 52 条/类 → CV 0.375；建议 ≥200 条/类再 promote |
| 模型 → write 回写 | **阻碍（流程）** | 当前设计是人审后回填；没有自动回写，也不该有 |
| L4/L5 卡覆盖 | **阻碍（内容）** | write 主层 L4=0、L5=0，选材维度不全 |

## 试点建议

1. **先跑规则链路**：不启用模型，按 `class_tags + ABC` 选材，验证 write 侧消费是否顺手；
2. **再攒标签**：每天评审 20 条，两周到 200 条/类，再开训练；
3. **模型只做候选**：CV < 0.6 不 promote（现有闸门已如此）；
4. **L4/L5 卡**：按 `docs/CARD_SCHEMAS.md` 的套版从正文拆，先补 20 张生活卡、20 张接口卡。
