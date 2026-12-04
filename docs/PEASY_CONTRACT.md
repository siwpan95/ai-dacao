# 与 peasy-ai 的契约边界（2026-12-04，peasy-ai 1.8.0）

## 结论

运行时只依赖 `easy_ai.quality`（契约 `peasy.quality.v1`），不再 import
`easy_ai.ai.neural` / `ai.backend` / `ai.model_store` / `ai.decision` / `ai.rules`。
依赖声明从 `peasy-ai==1.1.0` 改为 `peasy-ai>=1.8,<2`。

## 改了哪些

| 文件 | 变化 |
|---|---|
| `pyproject.toml` | `peasy = ["peasy-ai>=1.8,<2"]` |
| `stack/services/peasy_service.py` | 判定与训练改走 `QualityService`；数据集构造仍留在本仓 |
| `README.md` | status 快照更新为契约字段 |
| `docs/PEASY_CONTRACT.md` | 本文 |

方法映射：

| 本仓方法 | 契约方法 |
|---|---|
| `status()` | `manifest()` + `available` |
| `train_reviewer()` | `train(dataset_ref, config)` |
| `route()` | `route(text, accept, escalate)` |
| `review_archive()` | `review(path=...)`，旧的扁平计数在服务里拼回 |
| `select()` | `select(archive, out, min_confidence)` |

## 为什么这么做

- 热路径（逐句分类）保持进程内，无 IPC 开销；
- 需要跨进程时用 `open_client(transport="stdio")`，业务代码不变；
- peasy 内部重构（P8 收口到 `packs/quality`）不会打断本仓；
- 数据与 tokenizer 用 manifest + spec 交换，不跨仓传 Python 对象。

## 还留着私有 import 的地方（如实记录）

`tools/bench_algorithms.py`、`tools/bench_cv.py`、`tools/eval_gold.py` 仍直接 import
`easy_ai.ai.*`。原因是它们要原始分类器与 ECE 校准曲线，契约里没有这些能力。
它们属于算法实验/评测脚本，不在运行时链路上；等 peasy-ai 的 P6 评测层
（`evaluation/metrics`）落地后，一起迁到公开接口。

## 验收

```
python main.py status                # contract=peasy.quality.manifest/v1, model_ready=True
python main.py route --text "……"     # {'action': 'fast_accept', 'label': 'good', ...}
python main.py eval                  # gold 32 / accuracy 0.781 / system_accuracy 0.906 / ECE 0.192
```

## 版本策略

- 契约版本 `v1` 独立于包版本；peasy 1.8 → 1.9 只要不动契约，本仓无需改动；
- 部署侧可用 lockfile 锁精确版本，但源码依赖声明保持范围 `>=1.8,<2`；
- 契约破坏性变更会升 `v2`，届时本仓按 `docs/PEASY_CONTRACT.md` 迁移。

## 附：评测路径上的一个确定性缺陷（2026-12-04 修复）

`tools/eval_gold.py` 会给模型挂一个外部 tokenizer
（`model._tokenizer = get_tokenizer(...)`），这条路**绕过了契约里的 tokenizer spec**。
排查发现 `paixu.textgen.tokenizer._encode_piece` 里：

```python
pairs = {(parts[i], parts[i + 1]) for i in range(...)}
best = min(pairs, key=lambda pair: self.rank.get("".join(pair), 1 << 60))
```

`set` 的迭代顺序随 `PYTHONHASHSEED` 变化；当多个合并对的 rank 并列（缺 rank 时全是 `1 << 60`）
`min` 会挑到不同结果，于是同一文本的 token 序列跨进程不一致 —— 标签不变，但置信度与 ECE 抖动
（实测 ECE 在 0.169 / 0.192 之间摆动）。

已改为「按位置顺序扫描 + 严格小于取最小 rank」，即 BPE 标准的 leftmost 并列规则。
修复后 `PYTHONHASHSEED=0/1/2/4` 四组跑出完全相同的 ECE（0.192）。

长期修法：评测也应走 `peasy.quality.v1` 的 tokenizer spec（`kind=file` 或插件式 `custom`），
而不是给模型塞对象。这条留待 peasy P9 的插件机制落地后一起做。

## `train(promote=...)` 必须显式传（2026-12-05）

peasy 1.13.0 的 `promote` 默认是 `auto`，即「按 peasy 自己的判据自动上线」。
本仓**不要依赖这个默认值**，理由不是它错，而是它不知道自己是否可信：

- peasy 的判据是「不低于历史最优 `test_accuracy`」，而 `test` 与训练集同源 →
  棘轮效应，且它看不到本仓的金标；
- 判断「这个模型该不该上线」需要**独立评测集**，只有调用方有。

所以本仓固定写 `promote="never"`，产出候选留在 `versions/`，由本仓用金标评估后
调 `promote(root, version)`。默认值保持 `auto` 不动 —— 改默认是破坏性变更，
所有现有调用方的行为都会变；保护应该落在有评测集的一方，不在库。

顺带一条：`save(promote=False)` 不写 `meta.json`（它描述的是 current），
候选只落 `versions/`，版本号由返回值带给调用方。

