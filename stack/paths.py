"""仓根定位：向上查找，而不是数层数。

为什么需要这个：原来两处分别用 `Path(__file__).parents[1]` 与 `.parent` 算仓根。
在开发树里对，但 `pip install .` 之后 `__file__` 在 site-packages，
算出来的「仓根」是 Python 安装目录，于是 `vendor/`、`output/`、`eval/`、`packages/`
全部指向不存在的位置 —— 报错是一串 `ModuleNotFoundError`，看不出真正原因
（外部尽调报告实测到的是 `No module named 'app'`，同一根因）。

本仓是「内容 + 工具」的合体：工具依赖仓根的数据目录，**不适合当 pip 包分发**。
所以这里不试图让安装模式可用，而是让它在不可用时说清楚为什么。
"""
from __future__ import annotations

import os
from pathlib import Path

MARKER = Path("stack") / "cordis.yml"


def find_root(start: Path | None = None, max_up: int = 6) -> Path | None:
    """从 start 向上找含 `stack/cordis.yml` 的目录。找不到返回 None。"""
    current = (start or Path(__file__).resolve()).resolve()
    if current.is_file():
        current = current.parent
    for _ in range(max_up):
        if (current / MARKER).is_file():
            return current
        if current.parent == current:
            break
        current = current.parent
    return None


def require_root(start: Path | None = None) -> Path:
    """取仓根；找不到就抛出带操作指引的错误。

    优先顺序：`AI_DACAO_ROOT`（多克隆时指定用哪一份）→ 从 `start` 向上找。
    环境变量只在它确实指向一个含 `stack/cordis.yml` 的目录时才生效，
    不会因为设错而让错误信息变得更难懂。
    """
    env = os.environ.get("AI_DACAO_ROOT")
    if env:
        found = find_root(Path(env))
        if found is not None:
            return found

    found = find_root(start or Path(__file__))
    if found is None:
        raise RuntimeError(
            "找不到仓根（未发现 stack/cordis.yml）。\n"
            "本仓以**开发树**方式运行：克隆后进仓根执行 `python main.py status`。\n"
            "不要 `pip install` 本仓——它依赖仓根下的 vendor/、eval/、data/、packages/，\n"
            "这些不随 wheel 分发，装完也跑不起来。"
        )
    return found
