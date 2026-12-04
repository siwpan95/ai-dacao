# 交接清单（2026-12-04 阶段收尾）

## 结论

「AI大操练」第一阶段结束：三仓已并为一个工程、一个入口，双端公开，验收通过。
**状态：可运行骨架，不是生产完成品。**

## 资产位置

| 项 | 位置 |
|---|---|
| 新仓 | `G:/repos/ai-dacao` ｜ Gitee `siwpan98/ai-dacao` ｜ GitHub `siwpan95/ai-dacao` |
| 旧三仓历史 | `bundles/{write,paixu,peasy-ai}.bundle`（仓内，verify 通过） |
| 旧本地归档 | `G:/_archive-ai-dacao/{write,paixu,peasy-ai}`（仓外） |
| 旧远端 | 已删，Gitee/GitHub 均 404 |
| 测试用 venv | `G:/_archive-ai-dacao/paixu/.venv`（旧仓自带，未入新仓） |
| Cordis 运行时 | `G:/repos/allin/vendor/cordis/src`（`CORDIS_SRC` 可覆盖） |

## 验收命令

```bash
cd G:/repos/ai-dacao
G:/_archive-ai-dacao/paixu/.venv/Scripts/python.exe main.py status
G:/_archive-ai-dacao/paixu/.venv/Scripts/python.exe main.py pipeline --resume
```

期望：

- `status` 打印 write 1813 docs / 2851 links、paixu 索引 ~42ms、peasy 可用、span 5 卡通过；
- `pipeline --resume` 返回 `ok: true`，四阶段均已记录。

## 已知缺口（按优先级）

1. ~~运行时未 vendoring~~：Cordis 已入 `vendor/cordis`（MIT，源 allin `d088374`）；`CORDIS_SRC` 仅作覆盖。
2. **CI 已存在但曾长期为红**：`.github/workflows/ci.yml` 锁 `peasy-ai==1.1.0`，而 1.1.0 没有
   `easy_ai.quality`，`main.py status` 必失败。2026-12-04 已改为 `peasy-ai>=1.8,<2`，
   并在干净 venv（1.12.0 + pypinyin/PyYAML/numpy）实测 status rc=0、eval 数字不变。
3. ~~write 全量门禁未接~~：已进 pipeline `gate` 阶段；换机仍需先 `npm install`。
   **但 gate 21.2 s 里 76% 与内容质量无关**（dse_check 8.3 s + sync_check 5.8 s），见摸底 S2。
4. **pipeline 已接 train/review/select/evolve**：三档评审 + 进化动作记录；质量标签、权重更新仍未接。
   `train` 阶段每次 `promoted: false`，只产指标不产模型（摸底 S4）。
5. tokenizer 路径可用 `AI_DACAO_TOKENIZER` 覆盖；缓存 `.pkl` 首载 13s→0.44s。
6. ~~span 首载 13s~~：默认只验 AST，token 扫描按需；实测 467ms。
7. 资料已归档 `docs/references/大模型/`（6 份）与 `docs/references/audits/`（DeepSeek/元宝/尽调 4 份）。
8. CLI 退出码已分 0/1/2；mount 改就绪轮询；rollback 按 parent 链；模型加载校验 sha256 + 可信根；status 加全库卡数。

## 回退

- 代码回退：`git clone bundles/write.bundle`、`paixu.bundle`、`peasy-ai.bundle`；
- 本地旧目录仍完整，未删；
- 旧远端已 404，不能从平台恢复。

## 摸底基线（2026-12-04）

`docs/archive/BASELINE-2026-12-04.md`：实测数据 + 六个结构性问题 + 能力层判断（已归档；活数据在 `output/eval/baseline.json`）。
结论：结构是**调整**（装配层 615 行、82% 代码是纯库），能力是**换路线**（698 条数据锁死判官上限）。

`docs/CONSTRUCTION-PLAN.md`：整合调研报告与改造计划书后的**唯一执行口径**，
T01–T23 六个波次 + 能力轨 E1–E3，每项带文件、验收命令、回滚方式。

## 1.0.0（2026-12-05）

六波次全部完成：W0 止血（pipeline 25.4 s -> 5.8 s）、W1 七个数据契约、W2 端口化
（quality 双 transport）、W3 stage 化 + 逐 stage 哈希、W4 评测门（金标门 + 基线对比 +
阈值扫描）、W5 观测统一与文档合并。逐项数据见 `docs/CONSTRUCTION-LOG.md`。

未完成且已具名的：金标 v2 的人工复核、能力轨 E2/E3、物理拆仓。

## 下一阶段建议

1. 在新仓建 `.venv` 并跑通 `pip install -e ".[...]"` + `status`，去掉对归档 venv 的依赖；
2. vendor Cordis 或声明为依赖，消除 `G:/repos/allin` 路径；
3. `write.check()` 接 `npm run check`，把 gate 结果纳入 pipeline；
4. pipeline 加 `review/train/select` 阶段，复用 paixu 的 auto_review；
5. 加一个最小 CI：`status` + `pipeline --resume` + `pytest packages/paixu/tests`。
