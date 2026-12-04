"""风格指纹库（v1.12）：只存分布，不存原文。

**测什么、为什么**：指纹最容易在单位上骗人（按句还是按字、每千字还是每百字），
以及把「长度过滤后的子集」当全书分布。这里钉：指标口径、同分布距离为 0、
指纹能直接喂 `--style-check`。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from paixu.textgen import fingerprint as fp
from paixu.textgen.cli import main

yaml = pytest.importorskip("yaml", reason="指纹输出是 YAML")


def _corpus(root: Path, name: str = "a.txt") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(
        "他推开门。所有人都看着他，没有人先开口。窗外下雨了。",
        encoding="utf-8",
    )
    return root / name


def test_measure_units() -> None:
    stats = fp.measure(["一" * 10, "二" * 20, "三" * 30])
    assert stats["sentences"] == 3
    assert stats["avg_chars"] == 20.0
    assert stats["median_chars"] == 20.0
    assert stats["short15_share"] == pytest.approx(1 / 3, abs=0.001)
    assert stats["long35_share"] == 0.0


def test_read_corpus_keeps_all_sentences() -> None:
    texts = fp.read_corpus([_corpus(Path("C:/Users/psw/AppData/Local/Temp/paixu-fp-test"))])
    assert len(texts) == 3  # 不合并、不去重


def test_build_save_load_and_zero_distance(tmp_path: Path) -> None:
    path = _corpus(tmp_path / "c")
    data = fp.build([path], name="test")
    out = fp.save(data, tmp_path / "fps")
    loaded = fp.load(out, tmp_path / "fps")
    score, deviations = fp.distance(loaded["features"], data["features"])
    assert score == 0.0 and deviations == []
    assert data["constraints"]["avg_chars"]["min"] < data["constraints"]["avg_chars"]["max"]


def test_distance_detects_different_distribution(tmp_path: Path) -> None:
    short = fp.measure(["短句"] * 10)
    long = fp.measure(["一" * 60] * 10)
    score, deviations = fp.distance(short, long)
    assert score > 0.3
    assert deviations[0][0] in {"avg_chars", "median_chars", "short15_share"}


def test_constraints_fit_style_profile_schema(tmp_path: Path) -> None:
    data = fp.build([_corpus(tmp_path / "c")], name="t")
    allowed = {"avg_chars", "short_share_8", "short_share_15", "long_share_25", "long_share_35", "cv"}
    assert set(data["constraints"]) <= allowed


def test_cli_build_list_compare(tmp_path: Path, capsys) -> None:
    path = _corpus(tmp_path / "c")
    fps = tmp_path / "fps"
    assert main(["--fingerprint-build", "demo", "--fingerprint-from", str(path), "--fingerprint-dir", str(fps)]) == 0
    assert (fps / "demo.yaml").exists()
    capsys.readouterr()
    assert main(["--fingerprint-list", "--fingerprint-dir", str(fps)]) == 0
    assert "demo" in capsys.readouterr().out
    assert main(["--fingerprint-compare", str(path), "--fingerprint", "demo", "--fingerprint-dir", str(fps)]) == 0
    out = capsys.readouterr().out
    assert "加权距离 0.000" in out


def test_cli_build_requires_from() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--fingerprint-build", "x"])
    assert excinfo.value.code == 2
