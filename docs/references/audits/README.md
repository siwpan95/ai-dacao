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

---

# v1.1 与 DeepSeek2.0 增量分析（2026-12-04 17:50）

新增归档：

| 文件 | 说明 |
|---|---|
| `DeepSeek2.0.txt` | 战略转向：把分类器改成「延迟路由层」，不是质量裁判 |
| `ai_dacao技术尽调报告_v1.1.md` | v1.0 勘误 + 65KB 深读 |
| `ai_dacao服务与状态快照表_v1.1.csv` | 六服务 v1.1 快照 |

## v1.1 的关键勘误

- `vendor/cordis` 已修，但 `CORDIS_SRC` 探测仍在；
- 退出码 0/1/2 **已修**；但 `kb/check_world` 的 subprocess returncode 未同步检查；
- mount 改为 3s 轮询，判据仍是属性存在，不是 Cordis ACTIVE/inject；
- rollback 主路径按 parent 链，同秒多版本且 parent 断链时仍可能错回滚；
- `pickle` 校验在 v1.1 快照时未修（本轮已补 sha256 + 可信根）；
- `F:/models` 默认路径仍在；
- resume 无指纹/无锁/无原子写；
- provenance 标签死结仍在（本轮已改合成质量标签，但正样本仍少）。

## DeepSeek2.0 的核心建议

1. **守门员不做质量判定**，只做 `auto_pass / defer / reject` 路由；
2. 不确定是一等公民，defer 给大模型/更强 Judge；
3. 用外部确定性规则（网文质量标准、AI 味指标）替代模型自评；
4. 校准后再设 defer 区间；evolve 记录阈值变更与回放；
5. 若 defer 占比 >60–70%，降级为纯规则过滤器，不要继续堆分类器。

与当前实现的关系：我们已有 `accept/audit/negative` 与 `route`，
但 `accept` 仍来自质量分类器，尚未接外部规则门禁；这是下一项。

## 本轮 CI

`.github/workflows/ci.yml`：

- `smoke`：Python 3.13，装最小依赖，跑 `main.py status` + `pytest packages/paixu/tests`；
- `write-gate`：Node 22，`npm ci` + `npm run check`。

Gitee 镜像不自动跑 GitHub Actions；需要 Gitee Go 时再单独配置。
