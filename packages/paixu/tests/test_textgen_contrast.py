"""对比导出（v1.6）：人写 vs 机器，配长 + 分组切分。

**测什么、为什么**：对比集最容易被两个东西骗——长度和泄漏。
机器句平均更长，不配长，分类器学的是「数长度」；同一章/同一模板跨 train/test，
准确率是背答案。所以这里钉三件事：

1. 配长只认同桶，不「退到最近桶」（退桶等于没配）；
2. 同一 group（人写=文件，机器=模板）只进一个集合；
3. CLI 两条路径都能出 human/machine 两类的 tsv。
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from paixu.textgen import dataset
from paixu.textgen.cli import main

yaml = pytest.importorskip("yaml", reason="导出走内容包，需要 PyYAML")


def _row(text: str, group: str = "g") -> dict:
    return {"id": hashlib.sha1(text.encode()).hexdigest()[:12], "text": text, "label": "human", "group": group}


def test_length_bucket_boundaries() -> None:
    assert dataset.length_bucket("一" * 23) == 0
    assert dataset.length_bucket("一" * 24) == 1
    assert dataset.length_bucket("一" * 71) == 4
    assert dataset.length_bucket("一" * 72) == 5


def test_match_human_only_pairs_same_bucket() -> None:
    machine = ["一" * 10, "一" * 30, "一" * 40, "一" * 100]
    human = [_row("二" * 12), _row("二" * 30), _row("二" * 41)]
    pairs = dataset.match_human(machine, human)
    assert [index for index, _ in pairs] == [0, 1, 2]  # 100 字那条没有同桶人写样本，丢掉
    assert all(
        dataset.length_bucket(row["text"]) == dataset.length_bucket(machine[index])
        for index, row in pairs
    )


def test_match_human_does_not_fall_back_to_nearest_bucket() -> None:
    # 只有短句人写样本时，长机器样本宁可丢弃，也不退桶
    assert dataset.match_human(["一" * 90], [_row("二" * 10)]) == []


def test_group_split_keeps_groups_whole() -> None:
    records = []
    for label in ("human", "machine"):
        for group in ("a", "b", "c", "d", "e"):
            for index in range(6):
                records.append({"id": f"{label}-{group}-{index}", "text": "句", "label": label, "group": group})
    splits = dataset.group_split(records, ratios=(0.6, 0.2, 0.2), seed=3)
    seen = {}
    for name in dataset.SPLIT_NAMES:
        for record in splits[name]:
            seen.setdefault((record["label"], record["group"]), set()).add(name)
    assert all(len(names) == 1 for names in seen.values())
    assert all(splits[name] for name in dataset.SPLIT_NAMES)


def test_cli_contrast_exports_two_labels(tmp_path: Path, capsys) -> None:
    prose = tmp_path / "prose"
    prose.mkdir()
    sentences = [
        "他推开会议室的门",                      # 8 字
        "他推开会议室的门，发现投影仪还亮着",      # 18 字
        "他推开会议室的门，发现投影仪还亮着，屏幕上停着一个名字",  # 27 字
        "他推开会议室的门，发现投影仪还亮着，屏幕上停着一个名字，像在等他",  # 33 字
    ]
    (prose / "a.txt").write_text("。".join(sentences * 3) + "。", encoding="utf-8")
    target = tmp_path / "ds"
    assert main(["-n", "12", "--seed", "1", "--export-dataset", str(target), "--human-from", str(prose)]) == 0
    out = capsys.readouterr().out
    assert "对比集" in out and "human" in out and "machine" in out
    classes = (target / "class.txt").read_text("utf-8").split()
    assert classes == ["human", "machine"]
    assert (target / "train.txt").stat().st_size > 0


def test_cli_rejects_human_from_without_export(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--human-from", str(tmp_path)])
    assert excinfo.value.code == 2


def test_cli_rejects_label_with_contrast(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--export-dataset", str(tmp_path / "ds"), "--human-from", str(tmp_path), "--label", "x"])
    assert excinfo.value.code == 2
