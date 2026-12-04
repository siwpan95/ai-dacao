# peasy-ai 接入 review：实战缺陷与增强（2026-12-04）

## 接入方式

pipeline 新增三阶段：

```
scan → generate → train → review → select → check → span
```

- `train`：人写（write 正文）vs 机器（paixu 生成）训练 peasy 分类器；
- `review`：对生成 archive 逐条分类，输出 accept / audit / negative；
- `select`：写 `output/pipeline/selected.jsonl`，按角色分档。

## 实战暴露的缺陷

### 1. 特征层坏了（已修）

`NeuralIntentClassifier._vectorize` 旧实现：

- 字符按 Unicode 排序取前 128 个 → 中文几乎全被截断；
- n-gram 写在 `vocab_size + j`，通常越界 → 等于没有；
- 所谓「位置编码」不存在。

**修复**：改成特征哈希（char uni/bi/trigram，CRC32 取模 256，L2 归一化），
不再依赖字符排序或词表截断。修复后同一小样本 accuracy 从约 0.7 升到 0.83–1.0 区间。

### 2. 样本太小，指标不稳（未修完）

当前人写语料只取到 74 条（格物录正文按句切分），test 15 条。
连续几轮 accuracy：**0.833 / 0.917 / 1.0 / 0.867** —— 抖动说明指标不可用于决策。
需要扩人写语料到 ≥1000 条，或改用分组交叉验证。

### 3. provenance 分类器不能当质量裁判（结构性）

生成稿全部被判 `machine`，所以：

```
samples 16 / human 2 / machine 14
accept 0 / audit 5 / negative 11
```

`select` 只能选出 0 条 accept。这不是 bug，是任务错配：
「人写 vs 机器」学的是来源，不是质量；用它 review 生成稿必然全拒。

## 增强：三档替代二分类

按 selective classification 的思路，把 review 输出改为：

| 角色 | 条件 | 用途 |
|---|---|---|
| accept | human 且 conf ≥0.6 | 正样本 |
| audit | conf <0.6 | 人工/程序抽检 |
| negative | machine 且 conf ≥0.6 | 负样本 |

这样 pipeline 不再因「全拒」而空转，负样本也能进训练。

## 调研依据

- 选择性分类：不确定就弃权，按风险-覆盖率选阈值；
- LLM-as-judge：有长度/位置/自偏好，不能当唯一裁判；
- provenance ≠ quality：来源标签训练出的分类器不能直接做质量门。

## 下一步

1. 扩人写语料（≥1000 条）+ 分组 CV，稳定指标；
2. 用「卡片硬门 pass/reject」或编辑采纳记录做**质量标签**，替代 provenance；
3. 校准 confidence（temperature/isotonic），再决定 accept 阈值；
4. 训练/选样已进 pipeline，下一步把选出的 audit 批做程序抽检。

## 追加：质量标签模式（P1）

- 旧：human vs machine（provenance）→ 生成稿必然全 bad；
- 新：human 原句 vs 同一句的退化版（句序打乱/去标点/重复尾巴）→ 只学质量退化；
- 数据：600 条（300 good / 300 bad），test 120；
- 结果：char 0.742 / token 0.875 / AST 0.842 / **hybrid 0.892**；
- review 仍 0 accept，但 select 增加 `top`（P(good) 前 10%），本轮 1/3 进 top。

结论：质量标签方向对，但缺「生成稿被采纳」的正样本；下一步必须从编辑记录/硬门
构建真实 good 样本，否则 accept 永远为 0。
