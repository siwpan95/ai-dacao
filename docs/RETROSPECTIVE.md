# 复盘：AI大操练第一阶段（2026-12-04）

## 做了什么

| 时间 | 事件 |
|---|---|
| 07:10–09:10 | 后台拉料 + 拆卡：136 张，pass 5 / review 131；外部语料 0 命中 |
| 09:00–09:45 | tokenizer、统一 span、CST 第二实现、四后端基准 |
| 09:45–09:55 | 决定三合一；复制三仓；Cordis 栈挂载四服务 |
| 09:55–10:05 | 新仓公开；三仓远端删除；bundle 入仓；归档移出 repos |
| 10:05–10:12 | 服务白名单 + pipeline `--resume`；收尾 |

## 最终形态

- 一个仓、一个入口：`ai-dacao`；
- 五个服务：write / paixu / peasy / span / pipeline；
- 配置树只写 id，实现由 `stack/registry.py` 白名单解析；
- pipeline 四阶段 + 检查点 + `--resume`；
- 旧三仓远端 404，历史在 `bundles/`，本地归档在 `G:/_archive-ai-dacao/`。

## 验收

- `status`：write 1813 docs / 2851 links；paixu 41.7ms；peasy 可用；span 5 卡通过。
- `pipeline --resume`：`ok: true`，四阶段复用检查点。
- 新仓双端公开（匿名 GET 200 / private=false）。

## 这次犯的错（按严重度）

1. **把 agent / allin 判成治理杂物**：它们分别是 AI 总入口与配置树运行时；已收回判断并吸收 brief/kb/tree 纪律。
2. **「需要时再接」**：tree-sitter 等第二实现应写进 requirements，默认不 import 但装得上；已补 `cst/gguf/ml` extras + `cst.py`。
3. **新仓忘转公开**：Gitee/GitHub 默认私有；已 PATCH 并匿名复核。
4. **归档塞进 repos 发布区**：已移到 `G:/_archive-ai-dacao/`。
5. **删除范围理解偏差**：上一轮只删了六仓远端，这一轮按明确指令删三仓远端并留 bundle。

## 教训

- **配置即白名单**：配置树只写 id，否则「配置即任意 import」。
- **检查点先于重试**：没有 state 的 pipeline，失败只能整条重跑。
- **统一口径要可执行**：token 与 AST 共用 byte/line/column，才有「同一位置」。
- **默认零依赖，第二实现写进 requirements**：不是以后再说。
- **不可逆动作先 bundle + verify + 双端 404 复核**。

## 没解决的

- 生产级：无 CI、无独立 venv、write 全量 gate 未接、pipeline 未接 review/train；
- 质量级：拆卡 96% 停 review，外部语料筛子未适配方言；
- 可移植：Cordis 路径、tokenizer 绝对路径、span 首载 13s。

## 一句话

骨架通了，门也开了；下一阶段的主题不是「再并一个仓」，是**把 gate 和评审接进 pipeline，让它真能无人跑**。
