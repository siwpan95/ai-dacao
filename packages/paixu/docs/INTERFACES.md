# 跨仓接口契约（write ↔ paixu ↔ peasy-ai）

四个数据结构 + 一个后端协议。**只增字段、不改语义**；消费方忽略不认识的字段。

## 1. TagItem（write → paixu）

`tools/write_tags.py` 产出的统一索引，一行一条：

```json
{
  "schema_version": 2,
  "id": "WB-INST-0001",
  "sku": "WB-INST-0001",
  "kind": "part",
  "title": "记录即存在",
  "text": "……",
  "source": "零件库/02-制度型零件.md",
  "bin": "PAR-零件库-0007",
  "batch": "零件库",
  "state": "active",
  "license": "internal",
  "tags": ["制度", "施压", "L2"],
  "model_tags": [{"label": "地理资源", "confidence": 0.302, "accepted": false}],
  "tag_status": "degraded",
  "links": ["WB-INST-0002", "WB-MECH-0020"],
  "usage": 19,
  "abc": "A"
}
```

- `tags`：规则标签，**永远可用**，业务只读这一层。
- `model_tags`：模型预测，`accepted` 为采信门控；`false` 仍保留供审计。
- `tag_status`：`full` / `degraded` / `rule-only`。
- 库存字段（`sku/bin/batch/state/license/links/usage/abc`）见 [INVENTORY.md](INVENTORY.md)：
  标签说「是什么」，库存说「在哪、什么状态、被谁用」。

## 2. ModelCard（paixu → 任何消费方）

`--train` 写 `<stem>-card.json`：

| 字段 | 说明 |
|---|---|
| `backend` | `peasy-ai/NeuralIntentClassifier` / `paixu/linear` / `paixu/textcnn` |
| `labels` | 类别列表，顺序即索引 |
| `cv_accuracy` / `cv_macro_f1` | 5 折分组 CV |
| `per_class` | `{label: {precision, recall, f1, support}}` |
| `confusion` | `{gold: {pred: count}}` |
| `data_fingerprint` | `ds-<sha1前12>` |
| `promotion` | `{promoted, previous_cv, latest}`（`--promote` 时） |

## 3. ReviewRecord（台账）

```json
{"ts": "...", "id": "px-…", "mark": "+", "text": "...", "template": "tpl.x", "slots": {}}
```

`id` 与成品库同源（正文 sha1 前 12），台账只追加。

## 4. Fingerprint

```yaml
id: modern-luxun
name: 鲁迅·呐喊
source: guji_puller/kanseki/library/luxun-nahan
license: public-domain-claim
features: {avg_chars: 23.79, cv_chars: 0.736, length_hist: [...]}
constraints: {avg_chars: {min: 20.2, max: 27.4}}
```

只存统计量；`constraints` 兼容 `--style-check --style-profile`。

## 5. 后端协议（paixu ↔ peasy-ai）

任何后端实现四件：

| 方法 | 约定 |
|---|---|
| `fit(texts, labels, num_classes, epochs, seed)` | 返回可序列化模型 |
| `predict(model, text)` | 返回 `(label_index, confidence)` |
| `save(model, path)` / `load(path)` | 自带 `backend` 字段 |

peasy-ai 的 `NeuralIntentClassifier` 已满足：`intents` = `labels`，
`classify()` → `(label, confidence)`，`classify_top_k(k)` → `[(label, p)]`；
paixu 只在外面包一层 `_load_any` 做 backend 分派。

## 版本规则

- 新字段必须**可缺省**；消费方不得因未知字段报错。
- 语义变更（如 `accepted` 含义）必须同时升 `schema_version`。
- 跨仓引用一律用 `id`（`px-…` / `WB-*` / `tpl-…` / `pol-…`），不用正文做键。
