# 三合一 Cordis 栈（write / paixu / peasy-ai）

参照 allin：**配置树是唯一清单，服务走白名单**；不新建仓，先做成 paixu 内的 `stack/`。

## 结构

```
stack/
  cordis.yml              # 唯一清单：write / paixu / peasy / span
  main.py                 # 挂载 + demo
  services/
    write_service.py      # 资产索引 / kb_ask / world_bible_check
    paixu_service.py      # write-scan / 生成 / 自动评审
    peasy_service.py      # easy_ai 后端状态 / 推理
    span_service.py       # 统一坐标校验
```

## 挂载

Cordis 运行时复用 allin 的 vendor（`CORDIS_SRC` 可覆盖，默认 `G:/repos/allin/vendor/cordis/src`）：

```bash
python stack/main.py --demo
```

实测输出：

```
mounted: ['write', 'paixu', 'peasy', 'span']
write.summary: docs 1813 / 链接 2851
paixu.scan: write 资产: G:\repos\write（来源 索引，512.4 ms）
peasy.status: {'available': True, 'backend': 'NeuralIntentClassifier'}
span.check: {'ok': True, 'problems': [], 'cards': 5}
```

## 边界

- 这是 **Python 控制面**；write 的 JS Cordis 插件链不重写，通过子进程调用 `npm run check`。
- 服务之间只通过 Cordis 容器拿依赖（`ctx.write` / `ctx.paixu` / `ctx.peasy` / `ctx.span`），不互相 import 实现。
- 配置树里的 `impl` 是显式类路径；要加服务必须同时加 YAML 与类，避免「配置即任意 import」。
- 运行时来自 allin vendor，暂不复制 Cordis 源码；要独立分发时再 vendoring。

## 下一步

1. `write.check()` 接入 `npm run check`，把 gate 结果作为服务状态；
2. `paixu.pipeline()` 串起 scan → generate → auto_review；
3. `peasy` 后端切到统一 `fit/predict` 契约，与 linear/textcnn 同台。
