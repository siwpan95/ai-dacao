"""训练集导出（v1.4）：标签、可复现、分层、下游能直接吃。

**测什么、为什么**：导出是「生成」和「训练」之间的接缝，最容易出的错都不报错——
标签顺序不稳定（tags 是 set）、切分把某个类整类切走、class.txt 与 tsv 编号对不上。
所以这里钉四件事：标签来源稳定、id 可对账、分层切分保小类、tsv 编号与 class.txt 一致。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from paixu.textgen import dataset
from paixu.textgen.cli import main

yaml = pytest.importorskip("yaml", reason="导出走内容包，需要 PyYAML")


# --------------------------------------------------------------------------- #
# 标签与记录
# --------------------------------------------------------------------------- #
def test_label_comes_from_template_id_not_tags() -> None:
    # tags 是 set，顺序不稳定；label 必须只由模板 ID 决定
    assert dataset.infer_label("tpl.workplace.001", {"long", "workplace"}) == "workplace"
    assert dataset.infer_label("tpl.rhetoric.008", {"short"}) == "rhetoric"


def test_label_falls_back_to_sorted_tag_then_unknown() -> None:
    assert dataset.infer_label("note.misc", {"b", "a"}) == "note"
    assert dataset.infer_label("custom", {"b", "a"}) == "a"  # 没有可分组前缀时退回标签
    assert dataset.infer_label("", {"meme", "long"}) == "long"
    assert dataset.infer_label("", set()) == dataset.UNKNOWN_LABEL


def test_record_id_is_content_hash_and_stable() -> None:
    item = {"text": "同一句话", "template": "tpl.a.1", "skeleton": "{A}"}
    first = dataset.build_record(
        item, label="a", tags=["x"], source="test", seed=1, fingerprint="fp"
    )
    second = dataset.build_record(
        item, label="a", tags=["x"], source="test", seed=2, fingerprint="fp"
    )
    assert first["id"] == second["id"]          # 同一句话跨批次同 id
    assert first["id"].startswith("px-") and len(first["id"]) == 15
    assert first["text"] == "同一句话" and first["label"] == "a"
    assert first["seed"] == 1 and second["seed"] == 2


def test_record_keeps_traceability_fields() -> None:
    record = dataset.build_record(
        {"text": "甲", "template": "tpl.a.1", "skeleton": "{A}"},
        label="a", tags=(), source="paixu-textgen 1.4.0", seed=7, fingerprint="abc",
    )
    for key in ("text", "label", "tags", "source", "template", "skeleton", "seed", "fingerprint"):
        assert key in record
    assert record["chars"] == 1


# --------------------------------------------------------------------------- #
# 比例与切分
# --------------------------------------------------------------------------- #
def test_parse_ratios_accepts_and_rejects() -> None:
    assert dataset.parse_ratios("0.8,0.1,0.1") == (0.8, 0.1, 0.1)
    for bad in ("0.8,0.2", "a,b,c", "1.2,-0.1,-0.1", "0.5,0.2,0.2"):
        with pytest.raises(ValueError):
            dataset.parse_ratios(bad)


def _records(labels) -> list:
    return [
        dataset.build_record(
            {"text": f"{label}-{index}", "template": f"tpl.{label}.001"},
            label=label, tags=(), source="t", seed=0, fingerprint="f",
        )
        for label, index in labels
    ]


def test_split_is_stratified_and_keeps_small_classes_visible() -> None:
    rows = _records([("a", i) for i in range(100)] + [("b", i) for i in range(5)])
    splits = dataset.stratified_split(rows, ratios=(0.8, 0.1, 0.1), seed=7)
    assert len(splits["train"]) == 83
    assert len(splits["dev"]) == 11 and len(splits["test"]) == 11
    # 小类（5 条）也要在 dev/test 里出现，否则验证集等于没测
    for name in ("dev", "test"):
        assert any(row["label"] == "b" for row in splits[name])


def test_split_is_reproducible_with_same_seed() -> None:
    rows = _records([("a", i) for i in range(30)] + [("b", i) for i in range(30)])
    one = dataset.stratified_split(rows, seed=3)
    two = dataset.stratified_split(rows, seed=3)
    assert [row["id"] for row in one["train"]] == [row["id"] for row in two["train"]]


def test_split_never_loses_records() -> None:
    rows = _records([("a", i) for i in range(37)] + [("b", i) for i in range(4)] + [("c", 0)])
    splits = dataset.stratified_split(rows, ratios=(0.8, 0.1, 0.1), seed=1)
    total = sum(len(splits[name]) for name in dataset.SPLIT_NAMES)
    assert total == len(rows)


# --------------------------------------------------------------------------- #
# 落盘
# --------------------------------------------------------------------------- #
def _split(rows):
    return dataset.stratified_split(rows, seed=0)


def test_write_jsonl_only(tmp_path: Path) -> None:
    rows = _records([("a", i) for i in range(6)])
    info = dataset.write_dataset(tmp_path, rows, _split(rows), formats="jsonl")
    assert (tmp_path / "dataset.jsonl").exists()
    assert not (tmp_path / "class.txt").exists()
    assert len(info["files"]) == 1
    first = json.loads((tmp_path / "dataset.jsonl").read_text("utf-8").splitlines()[0])
    assert first["text"] and first["label"] == "a"


def test_write_tsv_matches_class_txt(tmp_path: Path) -> None:
    rows = _records([("b", i) for i in range(6)] + [("a", i) for i in range(6)])
    dataset.write_dataset(tmp_path, rows, _split(rows), formats="tsv")
    labels = (tmp_path / "class.txt").read_text("utf-8").split()
    assert labels == ["a", "b"]                 # 按名排序，编号稳定
    for name in dataset.SPLIT_NAMES:
        for line in (tmp_path / f"{name}.txt").read_text("utf-8").splitlines():
            text, _, index = line.rpartition("\t")
            assert text and int(index) in (0, 1)


def test_tsv_escapes_tabs_in_text(tmp_path: Path) -> None:
    rows = [
        dataset.build_record(
            {"text": "带\t制表符的句子", "template": "tpl.a.1"},
            label="a", tags=(), source="t", seed=0, fingerprint="f",
        )
    ]
    dataset.write_dataset(tmp_path, rows, _split(rows), formats="tsv")
    line = (tmp_path / "train.txt").read_text("utf-8").strip()
    assert line.count("\t") == 1


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def test_cli_exports_both_formats(tmp_path: Path, capsys) -> None:
    target = tmp_path / "ds"
    assert main(["-n", "30", "--seed", "3", "--export-dataset", str(target)]) == 0
    out = capsys.readouterr().out
    assert "训练集: 30 条" in out
    for name in ("dataset.jsonl", "class.txt", "train.txt", "dev.txt", "test.txt"):
        assert (target / name).exists()
        assert (target / name).stat().st_size > 0


def test_cli_constant_label_collapses_classes(tmp_path: Path, capsys) -> None:
    target = tmp_path / "ds"
    assert main(["-n", "10", "--seed", "1", "--export-dataset", str(target), "--label", "good"]) == 0
    classes = (target / "class.txt").read_text("utf-8").split()
    assert classes == ["good"]
    assert "标签: good 10" in capsys.readouterr().out


def test_cli_rejects_dataset_flags_without_export() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--label", "x"])
    assert excinfo.value.code == 2


def test_cli_rejects_export_with_json_format(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--export-dataset", str(tmp_path), "--format", "json"])
    assert excinfo.value.code == 2


def test_cli_rejects_export_with_other_modes(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--export-dataset", str(tmp_path), "--watch"])
    assert excinfo.value.code == 2


def test_summary_flags_duplicate_texts(tmp_path: Path) -> None:
    item = {"text": "重复的句子", "template": "tpl.a.001"}
    rows = [
        dataset.build_record(item, label="a", tags=(), source="t", seed=0, fingerprint="f"),
        dataset.build_record(item, label="a", tags=(), source="t", seed=1, fingerprint="f"),
    ]
    lines = dataset.summarize(rows, dataset.stratified_split(rows), directory=str(tmp_path))
    assert any("重复正文" in line for line in lines)
