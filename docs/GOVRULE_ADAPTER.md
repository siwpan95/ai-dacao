# 与 agent / allin-governance / govrule 的接线

## 结论

可以接，但只接 **verdict 层**，不把 govrule DSL 搬进 ai-dacao。

理由：govrule 是特殊化治理 DSL（四值、证据、基线棘轮），ai-dacao 是内容质量
流水线。两者共享的是「判据不能伪装成通过」，不是规则语法。

## 三层接线

| 层 | 做法 | 状态 |
|---|---|---|
| L1 契约 | 仓根 `agent.contract.yml` 声明 role/entrypoint/verification | 已加 |
| L2 适配器 | `stack/services/govrule_service.py`：subprocess 调 `python -m govrule run`；`pip install govrule` 后自动可用 | 已加，默认不挂载 |
| L3 判据 | 特殊规则留在 govrule；ai-dacao 只消费 verdict | 不合并 |

## 四值映射

| govrule | ai-dacao 动作 |
|---|---|
| Pass | 允许进入 auto_pass / accept |
| Fail | reject |
| Skip | 不判，转人工/上游 |
| Unknown | defer，绝不当作 Pass |

## 为什么不做硬依赖

- govrule 未安装时 ai-dacao 仍应能跑（`available=False → Skip`）；
- 已加 optional extra：`pip install -e ".[govrule]"`；
- 规则解释权单点归 govrule，ai-dacao 不复制 DSL；
- CI 不拉 govrule 仓库，避免跨仓耦合；
- 需要时在 cordis.yml 手动加：
  ```yaml
  - id: govrule
    config: {root: ../govrule, rules: rules}
  ```

## 待办

- 把 govrule 的 F-DEAD-ROOT / 索引双射规则对 ai-dacao 做一次 shadow run；
- 若 shadow 与现有 gate 分歧 ≤ 阈值，再考虑把 Pass/Fail 接入 pipeline 的 gate 阶段。
