#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""内容目录监听：让「改 YAML → 立刻看效果」不用手动重跑。

为什么用轮询而不是 watchdog（调研结论）：inotify 系列事件适合常驻服务；
对一次性 CLI，10 个文件 × 每秒 2 次的 ``os.stat`` 开销可以忽略，而且跨平台、
零依赖。真正的坑不在监听方式，而在**编辑器保存**：VS Code 之类是「写临时文件
+ 原子 rename」，一次保存会抖出好几个事件，文件甚至可能短暂不存在。
所以这里做两件事：

1. 快照用 ``(mtime_ns, size)`` 双指标 —— 只看 mtime 在粗粒度文件系统上会漏；
2. 检测到变化后先等一个**静默期**，期间还在变就继续等，稳定了才回调一次。

回调失败不切断循环：调用方负责「校验不过就沿用上一次的内容」，
监听器只保证「文件稳定了再叫你」。

已知限制（Windows 实测）：同尺寸覆盖写入后，目录项里的 mtime 可能滞后一轮才可见 ——
真实编辑几乎总伴随长度变化（加词条、改句子），``(mtime_ns, size)`` 双指标已覆盖
绝大多数情况；若遇到「改了没反应」，把 ``--interval`` 调大一档即可。
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, Dict, Iterable, Optional, Tuple

Snapshot = Dict[str, Tuple[int, int]]

# 目录里当成内容文件看的后缀（与 loader 保持一致，另加词表）
WATCHED_SUFFIXES = {".yaml", ".yml", ".json", ".txt", ".text", ".md", ".gz", ""}


def snapshot(roots: Iterable[Path], exclude: Iterable[Path] = ()) -> Snapshot:
    """给若干目录/文件拍一张 ``(mtime_ns, size)`` 快照。

    ``exclude`` 用来剪掉「自己会写」的目录：``--watch --grind`` 时碎片库存
    由监听器自己写入，不排除就会「写一次 → 触发一次」地自激。
    """
    excluded = [Path(item).expanduser().resolve() for item in exclude]

    def skipped(path: Path) -> bool:
        try:
            resolved = path.resolve()
        except OSError:
            return True
        return any(resolved == root or root in resolved.parents for root in excluded)

    result: Snapshot = {}
    for root in roots:
        root = Path(root)
        candidates: Iterable[Path]
        if root.is_file():
            candidates = [root]
        elif root.is_dir():
            candidates = sorted(root.rglob("*"))
        else:
            continue
        for path in candidates:
            if not path.is_file() or path.suffix.lower() not in WATCHED_SUFFIXES:
                continue
            if excluded and skipped(path):
                continue
            try:
                stat = path.stat()
            except OSError:  # 原子写过程中文件可能短暂消失
                continue
            result[str(path)] = (stat.st_mtime_ns, stat.st_size)
    return result


def watch_loop(
    roots: Iterable[Path],
    on_change: Callable[[], None],
    *,
    interval: float = 0.5,
    settle: float = 0.2,
    max_rounds: Optional[int] = None,
    sleep: Callable[[float], None] = time.sleep,
    exclude: Iterable[Path] = (),
) -> int:
    """阻塞监听；返回实际回调次数（便于测试断言）。

    ``max_rounds`` 只用于测试/自检：到点就退出，不改变生产行为。
    """
    roots = list(roots)
    baseline = snapshot(roots, exclude)
    callbacks = 0
    rounds = 0
    while max_rounds is None or rounds < max_rounds:
        sleep(interval)
        rounds += 1
        current = snapshot(roots, exclude)
        if current == baseline:
            continue
        # 等文件稳定：编辑器原子写会连抖几下，抖完再重载，避免渲染半个文件
        stable = current
        while True:
            sleep(settle)
            again = snapshot(roots, exclude)
            if again == stable:
                break
            stable = again
        baseline = stable
        on_change()
        callbacks += 1
    return callbacks
