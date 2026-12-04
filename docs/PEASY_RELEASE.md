# peasy-ai 重启与发布（2026-12-04，**已过期**）

> 本文记录的是 1.1.0 时期的过程，**已不适用于当前状态**：
> peasy 已独立成仓（`G:/repos/peasy-ai`），最新版见 PyPI，本仓只通过
> `peasy-ai>=1.8,<2` 消费契约。打包与发版流程见该仓 `docs/`。
> 本仓不再有 `packages/peasy-ai/` 目录。

## 现状

| 项 | 状态 |
|---|---|
| PyPI `peasy-ai` | **1.1.0 已上线**（wheel + sdist） |
| 本地包 | **1.1.0**，已构建 wheel 并导入验证 |
| 旧仓重启 | `G:/repos/peasy-ai`，从 bundle 恢复完整历史 + 1.1.0 提交；Gitee/GitHub 双端已推 |
| 上传 PyPI | **已执行**，`https://pypi.org/project/peasy-ai/1.1.0/` |

## 1.1.0 新增

`features.py`、`calibration.py`、`linear.py`、`model_store.py`、`backend.py`、`rules.py`、`decision.py`。

## 构建/验证

```bash
cd packages/peasy-ai && pip wheel --no-deps -w dist .
pip install --no-deps --target /tmp/peasy-test dist/peasy_ai-1.1.0-py3-none-any.whl
```

## 消费

```bash
pip install -e ../peasy-ai          # 本地旧仓
pip install peasy-ai==1.1.0         # 上传后
```

## 版本锁定

ai-dacao 的 optional extra：`peasy = ["peasy-ai==1.1.0"]`；
本地开发用 `pip install -e G:/repos/peasy-ai`。

## 已发布

- PyPI: https://pypi.org/project/peasy-ai/1.1.0/
- Gitee: https://gitee.com/siwpan98/peasy-ai（public）
- GitHub: https://github.com/siwpan95/peasy-ai（public）

## 发布待办

1. 配置 PyPI token（`~/.pypirc` 或 `TWINE_PASSWORD`）；
2. `twine upload dist/peasy_ai-1.1.0*`；
3. 旧仓加远端并 push；
4. ai-dacao 的 `sys.path.insert` 换成正式依赖，随后删本地副本。
