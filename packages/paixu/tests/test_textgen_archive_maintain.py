"""成品库清理（v1.3）：日档 → 月包，校验通过才删。

**测什么、为什么**：清理工具最不能犯的错，是把没备份的东西删掉。所以这里钉的不是
「压缩率好不好」，而是三条安全线：

1. 不加 ``--force`` 一个字节都不动（演练是默认行为）；
2. 行数与 sha256 对不上就不删原件，并如实报错；
3. 删完之后月包还能被 ``--grind`` 读回来 —— 否则「清理」等于把原料删了。

顺带钉住「今天的不动」：正在写的日档被压走，下一次 append 会又建一个同名文件，
看着像没归档，其实是把当天的尾巴切断了。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from paixu.textgen import archive
from paixu.textgen.cli import main

TODAY = date(2026, 12, 3)


def _write_day(root: Path, day: str, texts) -> Path:
    path = root / f"products-{day}.jsonl"
    with path.open("w", encoding="utf-8") as handle:
        for text in texts:
            handle.write(json.dumps({"text": text, "template": "t.1"}, ensure_ascii=False) + "\n")
    return path


def _seed(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    _write_day(root, "20261001", ["甲句", "乙句"])
    _write_day(root, "20261002", ["丙句"])
    _write_day(root, "20261015", ["丁句"])
    _write_day(root, "20261120", ["太新的日档"])
    _write_day(root, "20261203", ["今天的句子"])


def test_plan_only_picks_days_older_than_cutoff(tmp_path: Path) -> None:
    _seed(tmp_path)
    plan = archive.plan_maintenance(tmp_path, older_than_days=20, today=TODAY)
    assert [path.name for path in plan["files"]] == [
        "products-20261001.jsonl",
        "products-20261002.jsonl",
        "products-20261015.jsonl",
    ]
    assert plan["lines"] == 4
    assert sorted(plan["by_month"]) == ["202610"]


def test_dry_run_changes_nothing(tmp_path: Path) -> None:
    _seed(tmp_path)
    before = sorted(path.name for path in tmp_path.iterdir())
    report = archive.maintain(tmp_path, older_than_days=20, force=False, today=TODAY)
    assert report["dry_run"] is True and report["ok"] is True
    assert sorted(path.name for path in tmp_path.iterdir()) == before
    assert report["removed"] == []


def test_force_bundles_by_month_and_removes_dailies(tmp_path: Path) -> None:
    _seed(tmp_path)
    report = archive.maintain(tmp_path, older_than_days=20, force=True, today=TODAY)
    assert report["ok"] is True
    assert {item["month"] for item in report["bundles"]} == {"202610"}
    assert not (tmp_path / "products-20261001.jsonl").exists()
    assert not (tmp_path / "products-20261015.jsonl").exists()
    # 今天与未到期的日档必须留下
    assert (tmp_path / "products-20261120.jsonl").exists()
    assert (tmp_path / "products-20261203.jsonl").exists()
    assert archive.read_texts(tmp_path / "products-202610.jsonl.gz") == ["甲句", "乙句", "丙句", "丁句"]


def test_manifest_records_what_went_where(tmp_path: Path) -> None:
    _seed(tmp_path)
    archive.maintain(tmp_path, older_than_days=20, force=True, today=TODAY)
    lines = (tmp_path / archive.MANIFEST_NAME).read_text("utf-8").splitlines()
    records = [json.loads(line) for line in lines]
    assert len(records) == 1
    first = records[0]
    assert first["source_files"] == [
        "products-20261001.jsonl",
        "products-20261002.jsonl",
        "products-20261015.jsonl",
    ]
    assert first["source_lines"] == 4 and first["bundle_lines"] == 4
    assert first["sha256"]


def test_existing_bundle_is_merged_not_overwritten(tmp_path: Path) -> None:
    _seed(tmp_path)
    archive.maintain(tmp_path, older_than_days=20, force=True, today=TODAY)
    _write_day(tmp_path, "20261009", ["后补的一句"])

    report = archive.maintain(tmp_path, older_than_days=20, force=True, today=TODAY)
    merged = next(item for item in report["bundles"] if item["month"] == "202610")
    assert merged["merged"] is True
    assert archive.read_texts(tmp_path / "products-202610.jsonl.gz") == [
        "甲句",
        "乙句",
        "丙句",
        "丁句",
        "后补的一句",
    ]


def test_failed_verification_keeps_sources(tmp_path: Path, monkeypatch) -> None:
    _seed(tmp_path)
    monkeypatch.setattr(archive, "_verify_bundle", lambda *args, **kwargs: "内容哈希不符")
    report = archive.maintain(tmp_path, older_than_days=20, force=True, today=TODAY)
    assert report["ok"] is False
    assert report["bundles"] == [] and report["removed"] == []
    assert (tmp_path / "products-20261001.jsonl").exists()
    assert not (tmp_path / "products-202610.jsonl.gz").exists()


def test_maintenance_is_idempotent(tmp_path: Path) -> None:
    _seed(tmp_path)
    archive.maintain(tmp_path, older_than_days=20, force=True, today=TODAY)
    again = archive.maintain(tmp_path, older_than_days=20, force=True, today=TODAY)
    assert again["files"] == 0
    assert again["bundles"] == [] and again["removed"] == []


def test_crash_between_replace_and_delete_does_not_double_lines(tmp_path: Path) -> None:
    """模拟「包已替换、日档还没删完」：重跑不能把整月内容翻倍。"""
    _seed(tmp_path)
    archive.maintain(tmp_path, older_than_days=20, force=True, today=TODAY)
    # 原样重建日档（相当于删除步骤没跑完），内容与包里完全一致
    _write_day(tmp_path, "20261001", ["甲句", "乙句"])
    _write_day(tmp_path, "20261002", ["丙句"])
    report = archive.maintain(tmp_path, older_than_days=20, force=True, today=TODAY)
    assert report["ok"] is True
    assert archive.read_texts(tmp_path / "products-202610.jsonl.gz") == ["甲句", "乙句", "丙句", "丁句"]


def test_read_texts_accepts_gzip_bundle(tmp_path: Path) -> None:
    _seed(tmp_path)
    archive.maintain(tmp_path, older_than_days=20, force=True, today=TODAY)
    assert archive.read_texts(tmp_path / "products-202610.jsonl.gz") == [
        "甲句",
        "乙句",
        "丙句",
        "丁句",
    ]


def test_cli_defaults_to_dry_run(tmp_path: Path, capsys) -> None:
    _seed(tmp_path)
    assert main(["--archive-maintain", str(tmp_path), "--older-than", "0"]) == 0
    out = capsys.readouterr().out
    assert "演练模式" in out
    assert (tmp_path / "products-20261001.jsonl").exists()


def test_cli_force_bundles(tmp_path: Path, capsys) -> None:
    _seed(tmp_path)
    assert main(["--archive-maintain", str(tmp_path), "--older-than", "0", "--force"]) == 0
    out = capsys.readouterr().out
    assert "删除日档" in out
    assert (tmp_path / "products-202610.jsonl.gz").exists()


def test_cli_rejects_force_without_maintain() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--force"])
    assert excinfo.value.code == 2


def test_cli_rejects_mixing_modes(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--archive-maintain", str(tmp_path), "--archive", str(tmp_path / "p")])
    assert excinfo.value.code == 2
