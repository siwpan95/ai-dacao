"""指纹选样（v1.17）：按分布选子集，不是逐句打分。

**测什么、为什么**：选样最容易「看起来均匀但没对齐」。
这里钉三件事：名额总和等于 N、输出直方图贴近目标、整组距离确实下降。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from paixu.textgen import fingerprint as fp
from paixu.textgen import selection
from paixu.textgen.cli import main

yaml = pytest.importorskip("yaml", reason="指纹是 YAML")


def _target() -> dict:
    return fp.measure(["一" * 10, "二" * 30])  # 短/长 各一半


def test_select_quota_and_histogram() -> None:
    candidates = ["短" * 10] * 80 + ["长" * 30] * 20
    target = _target()
    chosen, info = selection.select(candidates, target, 20, seed=1)
    assert len(chosen) == 20
    hist = fp.measure(chosen)["length_hist"]
    assert 0.35 <= hist[0] <= 0.65  # 目标 50/50，允许抽样波动
    assert info["distance_after"] <= info["distance_before"]


def test_select_handles_shortage() -> None:
    candidates = ["短" * 10] * 5
    chosen, info = selection.select(candidates, _target(), 20, seed=1)
    assert len(chosen) == 5 and info["after"] == 5


def test_select_empty() -> None:
    chosen, info = selection.select([], _target(), 10)
    assert chosen == [] and info["after"] == 0


def test_cli_select_style(tmp_path: Path, capsys) -> None:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "a.txt").write_text("。".join(["短句"] * 10 + ["长" * 30] * 10), encoding="utf-8")
    fps = tmp_path / "fps"
    assert main(["--fingerprint-build", "t", "--fingerprint-from", str(corpus), "--fingerprint-dir", str(fps)]) == 0
    out = tmp_path / "sel.jsonl"
    assert main(["--select-style", str(corpus), "--fingerprint", "t", "--fingerprint-dir", str(fps), "-n", "5", "--select-out", str(out)]) == 0
    assert len([line for line in out.read_text("utf-8").splitlines() if line.strip()]) == 5
