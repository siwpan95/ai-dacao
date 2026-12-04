"""文风规范自检（v1.8）：把 write 的文风卡变成约束满足率。

**测什么、为什么**：规范自检最容易骗自己的两处——
分母搞错（按「条」还是按「句」）、阈值直接套别人的书。
所以这里钉：句级切分、逗号/破折号口径、以及「校准后 human 是基准线」这件事。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from paixu.textgen import style
from paixu.textgen.cli import main

yaml = pytest.importorskip("yaml", reason="profile 是 YAML")


def _dataset(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    rows = []
    human = [
        "他推开会议室的门，发现投影仪还亮着屏幕上停着一个陌生的名字",
        "所有人都看着他，没有人先开口说话空气里只剩空调的声音",
        "那张通知上写本月水费代收落款是物业的名字和一个电话",
    ]
    machine = ["结果甲方又改了一版——还得再改。", "结果老板说这叫赋能！", "鸽鸽累吗？还在工位就对了。"]
    for index, text in enumerate(human):
        rows.append({"text": text, "label": "human", "group": f"file-{index}"})
    for index, text in enumerate(machine):
        rows.append({"text": text, "label": "machine", "group": f"template-{index}"})
    with (root / "dataset.jsonl").open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return root


def test_profile_loads_and_has_constraints() -> None:
    profile = style.load_profile()
    assert profile["id"] == "write-v1"
    assert "avg_chars" in profile["constraints"]
    assert profile["banned"]


def test_measure_splits_sentences_and_counts_comma_violations() -> None:
    metrics = style.measure(["甲，乙，丙。丁戊己。"], style.load_profile())
    assert metrics["sentences"] == 2
    assert metrics["comma_violations"] == 0.5  # 一句 2 个逗号，一句 0 个
    assert metrics["max_chars"] == 5


def test_measure_counts_dash_density() -> None:
    metrics = style.measure(["甲——乙"], style.load_profile())
    assert metrics["dash_per_100"] == pytest.approx(100 / 4)


def test_calibrate_makes_human_the_baseline(tmp_path: Path) -> None:
    root = _dataset(tmp_path / "ds")
    report = style.compare(root, calibrate_to_human=True)
    assert report["calibrated"] is True
    assert all(report["human_checks"].values())  # 校准后 human 必然达标
    assert not all(report["machine_checks"].values())  # 机器至少有一条不达标


def test_compare_literal_profile_flags_machine(tmp_path: Path) -> None:
    root = _dataset(tmp_path / "ds")
    report = style.compare(root)
    assert report["calibrated"] is False
    assert report["machine"]["sentences"] > 0 and report["human"]["sentences"] > 0
    assert report["machine"]["dash_per_100"] > report["human"]["dash_per_100"]


def test_compare_requires_both_labels(tmp_path: Path) -> None:
    root = tmp_path / "ds"
    root.mkdir()
    (root / "dataset.jsonl").write_text(
        json.dumps({"text": "只有一类", "label": "human", "group": "g"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        style.compare(root)


def test_cli_style_check_prints_table(tmp_path: Path, capsys) -> None:
    root = _dataset(tmp_path / "ds")
    assert main(["--style-check", str(root)]) == 0
    out = capsys.readouterr().out
    assert "文风规范自检" in out and "约束满足率" in out


def test_cli_style_calibrate(tmp_path: Path, capsys) -> None:
    root = _dataset(tmp_path / "ds")
    assert main(["--style-check", str(root), "--style-calibrate"]) == 0
    out = capsys.readouterr().out
    assert "已按 human 校准" in out


def test_cli_rejects_profile_without_check(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--style-profile", str(tmp_path / "x.yaml")])
    assert excinfo.value.code == 2


def test_cli_rejects_calibrate_without_check() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--style-calibrate"])
    assert excinfo.value.code == 2
