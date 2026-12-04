"""素材注入自动化（v1.3）：只处理变了的文件，别的连读都不读。

**测什么、为什么**：增量状态最容易出的错是「省了 IO，结果漏了内容」——
mtime 没变但内容变了（编辑器同尺寸覆盖）、size 变了但内容没变（touch）、
文件删了状态还在。三条都要有确定行为：

- 内容真变了 → 必须重切（正确性优先于省事）；
- 只是 touch / 同内容重存 → 跳过（sha256 兜底，不靠 mtime 猜）；
- 源文件删了 → 状态表清掉，但**库存里已提取的词条不删**（切碎是提取，不是同步）。

另钉一条设计红线：状态文件只是缓存，丢了最多慢一次 —— 因为入库去重由库存自己兜底。
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from paixu.textgen import grindwatch, splitter, watch
from paixu.textgen.cli import main


def _materials(tmp_path: Path) -> Path:
    root = tmp_path / "materials"
    root.mkdir()
    (root / "a.txt").write_text("凌晨三点的工位。", encoding="utf-8")
    (root / "b.md").write_text("需求变更群。", encoding="utf-8")
    return root


def test_first_run_processes_every_file(tmp_path: Path) -> None:
    root = _materials(tmp_path)
    feed = tmp_path / "feed"
    stats = grindwatch.grind_incremental([root], feed, "碎片")
    assert stats["files"] == 2 and stats["changed"] == 2
    assert stats["added"] == 2 and stats["total"] == 2
    assert (feed / grindwatch.STATE_NAME).exists()


def test_second_run_skips_unchanged_files(tmp_path: Path) -> None:
    root = _materials(tmp_path)
    feed = tmp_path / "feed"
    grindwatch.grind_incremental([root], feed, "碎片")
    stats = grindwatch.grind_incremental([root], feed, "碎片")
    assert stats["changed"] == 0 and stats["skipped"] == 2
    assert stats["added"] == 0
    assert stats["chars"] == 0  # 没读正文


def test_content_change_is_picked_up(tmp_path: Path) -> None:
    root = _materials(tmp_path)
    feed = tmp_path / "feed"
    grindwatch.grind_incremental([root], feed, "碎片")
    (root / "a.txt").write_text("凌晨三点的工位。茶水间的灯。", encoding="utf-8")
    stats = grindwatch.grind_incremental([root], feed, "碎片")
    assert stats["changed"] == 1 and stats["added"] == 1
    words = splitter.read_lexicon(feed / "碎片.txt")
    assert "茶水间的灯" in words


def test_touch_without_content_change_is_skipped(tmp_path: Path) -> None:
    root = _materials(tmp_path)
    feed = tmp_path / "feed"
    grindwatch.grind_incremental([root], feed, "碎片")
    target = root / "a.txt"
    os.utime(target, (1_800_000_000, 1_800_000_000))
    stats = grindwatch.grind_incremental([root], feed, "碎片")
    assert stats["changed"] == 0 and stats["skipped"] == 2


def test_deleted_source_is_pruned_but_stock_remains(tmp_path: Path) -> None:
    root = _materials(tmp_path)
    feed = tmp_path / "feed"
    grindwatch.grind_incremental([root], feed, "碎片")
    (root / "b.md").unlink()
    stats = grindwatch.grind_incremental([root], feed, "碎片")
    assert stats["gone"] == 1
    assert grindwatch.load_state(feed) and len(grindwatch.load_state(feed)) == 1
    assert "需求变更群" in splitter.read_lexicon(feed / "碎片.txt")


def test_rebuild_reprocesses_everything(tmp_path: Path) -> None:
    root = _materials(tmp_path)
    feed = tmp_path / "feed"
    grindwatch.grind_incremental([root], feed, "碎片")
    stats = grindwatch.grind_incremental([root], feed, "碎片", rebuild=True)
    assert stats["changed"] == 2
    # 库存去重仍然生效：重切不会写重复词条
    assert stats["total"] == 2 and stats["added"] == 0


def test_missing_state_is_only_a_slow_path(tmp_path: Path) -> None:
    root = _materials(tmp_path)
    feed = tmp_path / "feed"
    grindwatch.grind_incremental([root], feed, "碎片")
    (feed / grindwatch.STATE_NAME).unlink()
    stats = grindwatch.grind_incremental([root], feed, "碎片")
    assert stats["changed"] == 2 and stats["added"] == 0  # 重读了，但没重复入库


def test_pending_is_reported_when_limit_truncates(tmp_path: Path) -> None:
    """超限的候选不能静默消失：报表要说清「还有几条没进」。"""
    root = tmp_path / "materials"
    root.mkdir()
    (root / "a.txt").write_text("凌晨三点的工位。茶水间的灯。需求变更群。", encoding="utf-8")
    stats = grindwatch.grind_incremental([root], tmp_path / "feed", "碎片", limit=1)
    assert stats["added"] == 1
    assert stats["pending"] == 2
    assert "未入库" in grindwatch.summarize(stats)


def test_snapshot_excludes_self_written_feed(tmp_path: Path) -> None:
    _materials(tmp_path)
    feed = tmp_path / "feed"
    feed.mkdir()
    (feed / "碎片.txt").write_text("1. 茶水间的灯\n", encoding="utf-8")
    shot = watch.snapshot([tmp_path], exclude=[feed])
    assert all("feed" not in key for key in shot)
    assert any("a.txt" in key for key in shot)


def test_cli_rejects_rebuild_without_watch_grind() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--rebuild-grind"])
    assert excinfo.value.code == 2


def test_cli_rejects_missing_grind_source_in_watch(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--watch", "--grind", str(tmp_path / "nope")])
    assert excinfo.value.code == 2
