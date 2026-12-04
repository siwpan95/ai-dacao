# AI大操练（ai-dacao）

三合一整合工程：**唯一入口**，write / paixu / peasy-ai 作为子包由 Cordis 配置树挂载。
不再保留三个独立入口。

## 结构

```
main.py                 # 唯一 CLI：status / check / generate / bench
stack/                  # Cordis 配置树 + 服务
packages/
  write/                # 事实源：正文/设定/模板/零件/PKM
  paixu/                # 生成/选样/训练/闭环
  peasy-ai/             # 自研 AI 核心（easy_ai）
```

## 命令

```bash
python main.py status     # 挂载四服务并打印健康
python main.py check      # write 世界观 SSOT 校验
python main.py generate -n 10
python main.py pipeline -n 5
python main.py bench --data <dataset.jsonl> --pretrain <dir>
```

`status` 实测：

```
services: ['write', 'paixu', 'peasy', 'span']
write: {'docs': 1813, 'links': 2851}
paixu: write 资产: ...\packages\write（来源 索引，41.4 ms）
peasy: {'available': True, 'backend': 'NeuralIntentClassifier'}
span: {'ok': True, 'problems': [], 'cards': 5}
```

## 流水线

`python main.py pipeline -n 5`：scan → generate → check → span，每阶段写
`output/pipeline/state.json`；`--resume` 跳过已完成阶段，失败不重跑上游。
服务实现由 `stack/registry.py` 白名单解析，配置树只写 id。

## 依赖

Cordis 运行时复用 `G:/repos/allin/vendor/cordis/src`（`CORDIS_SRC` 可覆盖）。
Python 依赖按需装：

```bash
pip install -e ".[textgen,ml,cst,gguf]"
```

## 迁移状态

- write / paixu / peasy-ai 已复制进 `packages/`（排除 .git/.venv/构建产物）；
- 三个旧仓远端已删除并复核 404（Gitee/GitHub）；
- bundle 留痕在仓内 `bundles/`（write/paixu/peasy-ai，均 verify 通过）；
- 旧本地目录移至 `G:/repos/_archive-ai-dacao/`，不再作为独立入口。
