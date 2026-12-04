# 批量车卡（Card Mill）

> 本地解析是逐字挖，网上拉结构化物料是整批进。目标不是「每张更快」，是**单次产量**。

## 本轮产线

```bash
python tools/open5e_cards.py --out output/cards/open5e.jsonl
```

| 项 | 数字 |
|---|---|
| 来源 | Open5e API · **仅 `document__slug=wotc-srd`**（SRD 5.1） |
| 许可 | **CC-BY-4.0**（附 REQUIRED 署名，见 `open5e.summary.json`） |
| 产量 | **915 张** / 35 s（monsters 322 / spells 319 / magicitems 237 / weapons 37） |
| 去重 | 按 `o5e-<slug>`，915 唯一 |
| 文本 | 中位 600 字，空文本 0 |
| 标签密度 | 4 类 linear 5 折 CV **0.985** |

每张卡已是 TagItem schema 3：`id/sku/kind/title/text/tags/class_tags/tag_locator/license/batch`。

## 为什么只取 wotc-srd

Open5e 是聚合站，许可混杂：SRD 5.1 / Level Up 是 CC-BY-4.0，Kobold Press 等是 OGL 1.0a。
不按 `document__slug` 过滤就会把不同许可的内容混进同一批卡，署名义务也说不清。
**宁可少拉，不混许可。**

## 产线边界

- **英文**：SRD 是英文；要进中文模板包，需要翻译层，不能直接混训（会把语种当标签）。
- **规则文本 ≠ 小说素材**：这批卡适合做「结构/角色/能力」的骨架参照，不是文风语料。
- **无图**：只拉文本字段，不碰图片（图片多为 CC-BY-NC）。
- **串行 + 0.2 s 间隔**：10 个请求换 915 张，没必要并发压 API。

## 下一步

1. 翻译/结构化：把 `desc/actions` 压成中文「角色卡」字段（身份/能力/弱点/关系），再进 write。
2. 扩源：同 API 的 `conditions/feats/races`，或其它 CC-BY 数据集（Dataforged 已接）。
3. 质量闸：抽 50 张人工评「能否直接当零件卡」，不合格的退回购料规则，不硬塞。
