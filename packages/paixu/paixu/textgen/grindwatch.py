#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""素材注入自动化：素材目录变了就只处理「变了的那几个文件」。

为什么需要它：`--grind` 每次都要把整个素材目录重读一遍。素材是几十万字的正文时，
`--watch` 每保存一次就全量重切，既慢又白白占 IO。这里加一张状态表，
按 ``(size, mtime_ns, sha256)`` 判断文件是否真的变了：

- ``size`` / ``mtime_ns`` 都没变 → 连读都不读，直接跳过（快路径）；
- 变了 → 算 sha256，和上次一样就只更新状态（`touch` 不该触发重切）；
- sha256 也变了 → 才读正文、切碎、入库。

**状态文件只是省 IO，不承担正确性**：重复喂同一段正文不会再进库，
去重由 ``splitter.merge_into`` 兜底。所以状态丢了、被删了、换了机器，
最多是慢一次，不会写坏库存。这条是刻意设计 —— 缓存一坏就出错的东西，不如不要。

状态表也存在「只增不减」的反面：素材文件被删掉后，它的词条**不从库存里删**。
切碎是提取，不是同步；删源文件不等于反悔已经写下的文案。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List

from . import splitter
from .archive import read_texts

STATE_NAME = ".grind-state.json"
TEXT_SUFFIXES = {".txt", ".md", ".text", ".jsonl"}


def is_source(path: Path) -> bool:
    """能被粉碎机读的素材：纯文本、Markdown、成品库 jsonl（含 .gz）。"""
    if path.name.lower().endswith(".jsonl.gz"):
        return True
    return path.suffix.lower() in TEXT_SUFFIXES


def collect(roots: Iterable[Path]) -> List[Path]:
    """展开素材目录；顺序稳定，保证同样的输入产出同样的批次。"""
    files: List[Path] = []
    for root in roots:
        root = Path(root).expanduser()
        if root.is_file():
            if is_source(root):
                files.append(root)
            continue
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if path.is_file() and is_source(path):
                files.append(path)
    return files


def load_state(feed_dir: Path) -> Dict[str, Dict[str, Any]]:
    path = Path(feed_dir) / STATE_NAME
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    files = data.get("files") if isinstance(data, dict) else None
    return files if isinstance(files, dict) else {}


def save_state(feed_dir: Path, files: Dict[str, Dict[str, Any]]) -> None:
    feed_dir = Path(feed_dir)
    feed_dir.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "files": files}
    (feed_dir / STATE_NAME).write_text(
        json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )


def _digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _read_texts(path: Path) -> List[str]:
    if path.name.lower().endswith(".jsonl") or path.name.lower().endswith(".jsonl.gz"):
        return read_texts(path)
    return [path.read_text("utf-8-sig", errors="ignore")]


def grind_incremental(
    roots: Iterable[Path],
    feed_dir: Path,
    slot: str,
    *,
    limit: int = 500,
    rebuild: bool = False,
) -> Dict[str, Any]:
    """只处理新增/变化的素材，把碎片并入 ``feed_dir/<slot>.txt``。

    ``rebuild=True`` 忽略状态表，全量重切一次（库存去重仍然生效）。
    """
    feed_dir = Path(feed_dir)
    files = collect(roots)
    state = {} if rebuild else load_state(feed_dir)
    texts: List[str] = []
    changed: List[str] = []
    skipped = 0

    for path in files:
        key = str(path.resolve())
        try:
            stat = path.stat()
        except OSError:  # 素材在扫描与读取之间被删了
            continue
        previous = state.get(key) or {}
        if (
            not rebuild
            and previous.get("size") == stat.st_size
            and previous.get("mtime_ns") == stat.st_mtime_ns
        ):
            skipped += 1
            continue
        digest = _digest(path)
        if not rebuild and previous.get("sha256") == digest:
            # touch / 重新保存但内容没变：更新状态，不重切
            state[key] = {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns, "sha256": digest}
            skipped += 1
            continue
        texts.extend(_read_texts(path))
        state[key] = {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns, "sha256": digest}
        changed.append(str(path))

    present = {str(path.resolve()) for path in files}
    gone = [key for key in state if key not in present]
    for key in gone:
        state.pop(key, None)

    total = len(splitter.read_lexicon(feed_dir / f"{slot}.txt"))
    candidates = splitter.extract(texts) if texts else {}
    added = 0
    pending = 0
    if candidates:
        stats: Dict[str, int] = {}
        added, total = splitter.feed_fragments(
            feed_dir, slot, candidates, limit=limit, stats=stats
        )
        pending = max(0, stats.get("new_candidates", 0) - stats.get("fed", 0))
    save_state(feed_dir, state)

    return {
        "files": len(files),
        "changed": len(changed),
        "skipped": skipped,
        "gone": len(gone),
        "chars": sum(len(text) for text in texts),
        "candidates": len(candidates),
        "added": added,
        "pending": pending,
        "total": total,
        "feed": str(feed_dir / f"{slot}.txt"),
    }


def summarize(stats: Dict[str, Any]) -> str:
    tail = ""
    if stats.get("pending"):
        tail = f"，另有 {stats['pending']} 个候选未入库（调大 --grind-limit 或再跑一次 --grind）"
    return (
        f"素材: {stats['files']} 个文件（变化 {stats['changed']} / 跳过 {stats['skipped']}）"
        f"，切出候选 {stats['candidates']} 个，新增 {stats['added']} 条，库存 {stats['total']} 条"
        + (f"，已消失 {stats['gone']} 个" if stats["gone"] else "")
        + tail
    )
