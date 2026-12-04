# ai-dacao 物理拆分（参考 allin / allin-governance）

## 原则

allin-governance 独立成仓的理由不是「通用库」，是 **判定器与事实分开**：
判定器只读、零机器事实；事实源归消费仓。分仓后边界是结构事实，不靠目录约定。

对应到 ai-dacao（2026-12-04 定调：只外置判定器，write/paixu 不拆）：

| 目标仓 | 角色 | 拥有 | 禁止 |
|---|---|---|---|
| `ai-dacao` | 总控/编排 | `stack/`、`main.py`、pipeline、agent 契约 | 训练实现、内容事实 |
| `ai-dacao-write` | 保留在 ai-dacao | 正文/设定/零件库、PKM、write gate | 不单独拆仓 |
| `ai-dacao-paixu` | 保留在 ai-dacao | 生成器、归档、选样 | 不单独拆仓 |
| `ai-dacao-peasy` | 判定器/训练 | peasy 模型、gold、train/eval、模型注册 | 内容事实、生成器 |

## 数据边界（已具备）

生产 → `data/train.jsonl` + `data/manifest.json` → 消费：

```json
{"counts":{"train":506,"val":103,"test":89},"sha256":"…","sources":{...}}
```

peasy 训练只读 artifact；meta 记录 `dataset_sha256`。这是双仓隔离的最小结构，
即使暂时同仓，也不允许 peasy 直接扫 write 正文。

## 迁移步骤（未执行）

1. 冻结三端远端，`git bundle create --all` 备份；
2. `git filter-repo --path packages/peasy-ai --path eval --path tools/eval_gold.py` 抽出判定器；
3. 新仓加 `agent.contract.yml`（见 `docs/split/contracts/`）、pyproject、独立 venv；
4. ai-dacao 改为通过数据 artifact + `pip install -e ../ai-dacao-peasy` 消费；
5. 跑 shadow：新旧判定器同 gold 集，分歧 ≤ 阈值再切换；
6. 删除旧目录前保留 bundle 与 30 天双跑。

## 为什么现在不直接切

- 物理拆分会改 import 路径、CI、模型注册路径，必须先有稳定 artifact 契约；
- 新仓名/远端未定；无远端时拆出来只是本地副本，反而制造第二事实源；
- 当前 CI 尚未全绿，拆分只会放大故障面。

## 已做的准备

- `data/train.jsonl` + `manifest.json`（生产/消费唯一交接）；
- `agent.contract.yml`（ai-dacao 在 agent 体系的角色）；
- `docs/split/contracts/` 下 peasy 契约；write/paixu 契约移入 `not-split/` 作历史参考；
- `tools/repo_split_check.py` 校验 artifact 与边界是否满足拆分前提。
