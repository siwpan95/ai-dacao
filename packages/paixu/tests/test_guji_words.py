"""古籍抽词工具判据：许可白名单、频次→权重、输出能被 textgen 直接吃。

**测什么、为什么**：这个工具跨仓读别人的语料，最容易出事的不是算法而是**许可**——
CC-BY-SA 的整理本一旦被抽进词表，本仓的 MIT-0 就被污染了。所以第一条测试就是
「跳过的书一个词都不许出现」。其余两条钉住输出契约（`N. 词` 格式、权重 1–9），
那是 `paixu` 词表与 `textgen` 加权加载共同的约定。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "guji_words.py"


def _load_tool():
    spec = importlib.util.spec_from_file_location("guji_words", TOOL)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


guji = _load_tool()


def _library(tmp_path: Path) -> Path:
    """造一个 mini 书目：一本公有领域、一本 CC-BY-SA。"""
    library = tmp_path / "library"
    (library / "public").mkdir(parents=True)
    (library / "copyleft").mkdir()
    (library / "public" / "a.md").write_text(
        "君子之道，金石为开。天下归仁焉。君子不器，天下太平。", encoding="utf-8"
    )
    (library / "copyleft" / "b.md").write_text(
        "独占词独占词独占词独占词独占词独占词独占词独占词独占词独占词独占词", encoding="utf-8"
    )
    manifest = {
        "books": [
            {"id": "public", "title": "公版书", "license": "public-domain-claim", "enabled": True},
            {"id": "copyleft", "title": "传染性许可书", "license": "CC-BY-SA-4.0", "enabled": True},
        ]
    }
    (library.parent / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )
    return library


def test_readable_books_skips_copyleft(tmp_path: Path) -> None:
    library = _library(tmp_path)
    readable, skipped = guji.readable_books(library)
    assert [book["id"] for book in readable] == ["public"]
    assert any("传染性" in name for name in skipped)


def test_copyleft_words_never_reach_the_output(tmp_path: Path) -> None:
    library = _library(tmp_path)
    out = tmp_path / "out"
    code = guji.main(
        ["--library", str(library), "--out", str(out), "--limit", "20", "--min-freq", "1"]
    )
    assert code == 0
    text = (out / "意象.txt").read_text(encoding="utf-8")
    assert "独占词" not in text
    assert "君子" in text or "天下" in text


def test_output_uses_paixu_lexicon_format(tmp_path: Path) -> None:
    library = _library(tmp_path)
    out = tmp_path / "out"
    guji.main(["--library", str(library), "--out", str(out), "--min-freq", "1", "--limit", "10"])
    lines = [line for line in (out / "意象.txt").read_text("utf-8").splitlines() if line]
    assert lines, "词表不该是空的"
    for line in lines:
        weight, _, word = line.partition(". ")
        assert word and 1 <= int(weight) <= 9


def test_weight_mapping_is_monotonic() -> None:
    assert guji.to_weight(1, 100) == 1
    assert guji.to_weight(100, 100) == 9
    assert guji.to_weight(10, 100) >= guji.to_weight(2, 100)


def test_missing_library_returns_error(tmp_path: Path, capsys) -> None:
    code = guji.main(["--library", str(tmp_path / "nope"), "--out", str(tmp_path / "out")])
    assert code == 1
    assert "找不到书目目录" in capsys.readouterr().err


def test_min_freq_filters_rare_words(tmp_path: Path) -> None:
    library = _library(tmp_path)
    out = tmp_path / "out"
    code = guji.main(["--library", str(library), "--out", str(out), "--min-freq", "99"])
    assert code == 1  # 一条都留不下时明确失败，而不是给个空文件
