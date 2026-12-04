# 三份外部报告归档与交叉分析（2026-12-04）

本目录保存外部基于 `gitee.com/siwpan98/ai-dacao` 源码给出的分析：

| 文件 | 来源 | 性质 |
|---|---|---|
| `DeepSeek.txt` | DeepSeek | 接手维护版技术尽调（12KB） |
| `yuanbao-1.txt` | 元宝 | 对话总结 + P0–P3 待办（含表格） |
| `ai_dacao技术尽调报告.md` | 第三方 | 57KB 深度尽调（证据分级） |
| `ai_dacao服务与状态快照表.csv` | 元宝 | 六服务状态快照 |

## 三家共识

1. **定位一致**：不是量化/大操盘，是「网文工作区 + 生成/选样 + 自研文本分类器」；
2. **模型很弱**：534–19k 参数、601 条数据、无预训练/多模态；
3. **CI 缺失**：所有检查靠本地手跑；
4. **环境路径敏感**：Cordis、tokenizer、write 的 node_modules；
5. **样本太小**：test 15/121，分数抖动，不能当泛化。

## 分歧与时效

- `DeepSeek.txt` 说 Cordis 仍依赖 `allin/vendor`——该条在后续提交已修（仓内 `vendor/cordis`），报告快照落后；
- `ai_dacao技术尽调报告.md` 的 HEAD 锚点是 `a8d69a6`，当前已继续前进；其「pickle 加载即执行」「rollback 按时间戳」仍是有效风险；
- 元宝版建议「2k–5k 样本 + TextCNN 基线」，与当前 601 条 + linear 强于 MLP 的实测不同，属于路线分歧而非事实冲突。

## 本轮按报告修掉的

| 报告问题 | 修复 |
|---|---|
| CLI 永远 `return 0`，CI 无法判失败 | `main.py` 改为 0 成功 / 1 判据失败 / 2 环境错误 |
| mount 只 `sleep(0)` 32 次，不看就绪 | 改轮询服务属性，3s 超时并报缺失服务 |
| rollback 按文件名时间戳排序 | 改为按 meta `parent` 链，缺失才回落 |
| `status` 的 `cards:5` 被误读为全库 | 输出改为 `span(sample)`，明确是单文件样本 |

## 仍未修

- **CI**：未做（按约定暂缓）；
- 阈值已按验证集标定（accept=0.74, precision=0.911, coverage=0.372）。
- **write 全量 gate**：已进 pipeline 的 `gate` 阶段；
- **pickle 信任边界**：`load_current` 校验 sha256 + 限定可信根；
- **status 全库卡数**：已加 `cards_total`（当前 29）；
- **inject**：pipeline 已声明 write/paixu/peasy/span/evolve。

## 调研依据

- pickle 模型文件加载可执行任意代码，优先 safetensors / 仅加载可信来源；
- CLI 应区分「成功 / 判据失败 / 工具错误」三类退出码，CI 才能正确阻断。
