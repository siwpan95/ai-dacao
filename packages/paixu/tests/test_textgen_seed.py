"""种子导入（v1.4）：句子级、保留语序、只增不减。

**测什么、为什么**：`--seed-from` 和 `--grind` 最容易混——一个要句子，一个要碎片。
混了不会报错，只会让 write 的「声音」被切没。所以这里钉三件事：

1. 只按句末断句，句内逗号保留；
2. 编号、模板残留、过短过长、非汉字都要挡掉（素材常是 paixu 自己的 output）；
3. 重复导入同一批素材新增 0 条，且不会把自己的词库当素材再吃一遍。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from paixu.textgen import seed
from paixu.textgen.cli import main


def test_collect_keeps_full_sentences_with_inner_punctuation() -> None:
    counter = seed.collect_sentences(["他推开会议室的门，发现投影仪还亮着。"])
    assert list(counter) == ["他推开会议室的门，发现投影仪还亮着"]


def test_collect_strips_line_numbers() -> None:
    counter = seed.collect_sentences(["3. 凌晨三点的工位。", "（2）所有人都看着他。"])
    assert set(counter) == {"凌晨三点的工位", "所有人都看着他"}


def test_collect_rejects_short_long_residue_and_non_hanzi() -> None:
    texts = ["短句。", "一" * 41 + "。", "结果{主角}说。", "abc123", "，。！"]
    assert seed.collect_sentences(texts) == {}


def test_import_is_idempotent_and_incremental(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_text("凌晨三点的工位。所有人都看着他。", encoding="utf-8")
    feed = tmp_path / "feed"
    first = seed.import_seeds([src], feed, "种子")
    assert first["added"] == 2 and first["total"] == 2
    second = seed.import_seeds([src], feed, "种子")
    assert second["added"] == 0 and second["total"] == 2


def test_import_does_not_eat_its_own_feed(tmp_path: Path) -> None:
    """素材目录里包含词库目录时，第二次导入不能把词库当素材。"""
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_text("凌晨三点的工位。", encoding="utf-8")
    feed = src / "feed"
    seed.import_seeds([src], feed, "种子")
    again = seed.import_seeds([src], feed, "种子")
    assert again["files"] == 1 and again["added"] == 0


def test_import_respects_limit_and_reports_pending(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_text("凌晨三点的工位。所有人都看着他。需求变更群又响了。", encoding="utf-8")
    stats = seed.import_seeds([src], tmp_path / "feed", "种子", limit=1)
    assert stats["added"] == 1 and stats["pending"] == 2
    assert any("没入库" in line for line in seed.summarize(stats))


def test_cli_writes_seed_slot(tmp_path: Path, capsys) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_text("凌晨三点的工位。", encoding="utf-8")
    feed = tmp_path / "feed"
    assert main(["--seed-from", str(src), "--feed", str(feed)]) == 0
    assert "新增 1 句" in capsys.readouterr().out
    assert (feed / "种子.txt").read_text("utf-8").strip().endswith("凌晨三点的工位")


def test_cli_rejects_missing_source(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--seed-from", str(tmp_path / "nope")])
    assert excinfo.value.code == 2


def test_cli_rejects_mixing_with_grind(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--seed-from", str(tmp_path), "--grind", str(tmp_path)])
    assert excinfo.value.code == 2


def test_cli_rejects_seed_slot_without_seed_from() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--seed-slot", "别的东西"])
    assert excinfo.value.code == 2


def test_collect_rejects_capture_artifacts() -> None:
    """网页/对话转录的残渣不是「写得不好」，是根本不是正文。"""
    texts = [
        "已思考（用时4秒）",
        "###9.9一个必要的反面提醒",
        "**加粗**的句子",
        "本回答由AI生成，内容仅供参考。",
        "搜索到60个网页。",
    ]
    assert seed.collect_sentences(texts) == {}


def test_collect_rejects_unbalanced_brackets() -> None:
    assert seed.collect_sentences(["他推开（会议室的门。"]) == {}
    assert list(seed.collect_sentences(["他推开（会议室的门），走了进去。"])) == [
        "他推开（会议室的门），走了进去"
    ]


def test_collect_respects_banned_words() -> None:
    class _Ban:
        def hits(self, text):
            return ["屏蔽"] if "屏蔽" in text else []

    assert seed.collect_sentences(["这是一句带屏蔽词的句子。"], banned=_Ban()) == {}
    assert seed.collect_sentences(["这是一句干净的句子。"], banned=_Ban())
