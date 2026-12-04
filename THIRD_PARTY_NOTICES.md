# 第三方组件声明

本仓自有代码以 **MIT-0** 发布（不要求保留声明）。但下列组件的许可要求保留声明，
本仓在分发时包含它们，故整体分发仍须满足各自的义务。

| 组件 | 位置 | 版本 | 许可 | 版权 |
|---|---|---|---|---|
| Cordis（Python 移植） | `vendor/cordis/` | 4.0.0 | MIT | Copyright (c) 2024 Cordis Python Port Contributors |
| peasy-ai | PyPI 依赖（`peasy-ai>=1.13,<2`） | >=1.13 | MIT | siwpan |
| `packages/write` | 本仓 | 1.0.0 | MIT-0 | siwpan |
| `packages/paixu` | 本仓 | 1.0.0 | MIT-0 | siwpan |
| tokenizer 词表 | `vendor/tokenizer/deepseek-r1-1.5b.json` | — | MIT（上游 DeepSeek-R1-Distill-Qwen-1.5B） | DeepSeek |

## 说明

- `vendor/cordis` 的完整许可原文见 `vendor/cordis/LICENSE`，本仓未修改其内容；
- `peasy-ai` 通过 PyPI 安装，不是内嵌副本（`packages/peasy-ai/` 已于 2026-12-05 删除）；
- 词表的借用范围仅「token 词表与 BPE 合并规则」，不含模型权重，
  来源与重新导出方法见 `vendor/tokenizer/README.md`；
- 两份 bundle（`bundles/`）保存的是整合时点的仓库快照，内含上述组件的历史版本，
  回退克隆时同样受各自许可约束。

## 检查方式

```bash
python -m pip install -e . && python -m pip check
python -m build && python -m twine check dist/*
```

若将来引入新依赖或内嵌新组件，必须在此表增行，并在 `pyproject.toml` 的
`license-files` 中补上其许可文件路径。
