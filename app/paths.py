"""路径单一真相源（F1 修复 · 2026-12-05）。

以前四个消费点各自硬编码 `ROOT/output/models/peasy`，而 peasy-ai 的
`quality train` 默认写到 `.peasy/models/quality/`（facade.DEFAULT_MODEL_DIR）——
训练成功但消费方找不到模型，报 `QUALITY_NO_MODEL`。

这里给一个统一入口：

    from app.paths import quality_model_dir

- 默认仍是 `ROOT/output/models/peasy`（**行为不变**，老产物继续可用）；
- `AI_DACAO_QUALITY_MODEL_DIR` 可覆盖（隔离测试 / 他机 / 不拷模型时用）；
- 若该目录不存在但 `.peasy/models/quality` 存在，自动回退到后者
  —— 让「直接跑 quality train 后跑 eval」无需手工拷模型。

只依赖标准库，import 本模块不需要 easy_ai / cordis。
"""
from __future__ import annotations

import os
from pathlib import Path

# 本文件在 <ROOT>/app/paths.py
ROOT = Path(__file__).resolve().parents[1]


def quality_model_dir(root: Path | None = None) -> Path:
    """返回当前应使用的 quality 模型目录（Path，未确保存在）。"""
    base = root or ROOT
    override = os.environ.get("AI_DACAO_QUALITY_MODEL_DIR", "").strip()
    if override:
        p = Path(override).expanduser()
        return p if p.is_absolute() else base / p

    canonical = base / "output" / "models" / "peasy"
    if canonical.exists():
        return canonical

    # peasy-ai quality train 的默认落点
    native = base / ".peasy" / "models" / "quality"
    if native.exists():
        return native
    return canonical
