"""本地重排（v1.10）：用 peasy-ai 的语言模型挑候选。

**测什么、为什么**：重排最容易出的错是「打分错了但看起来正常」——
排序反了、保留数不对、统计口径错。所以这里用可控的假打分器钉住排序与统计；
真模型只在装了 easy_ai 时做一次冒烟（缺依赖不是失败）。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from paixu.textgen import rerank
from paixu.textgen.cli import main


class FakeScorer:
    """分数 = 文本里 '好' 的个数，便于断言顺序。"""

    def score(self, text: str) -> float:
        return float(text.count("好"))


def _items() -> list:
    return [
        {"text": "一般", "template": "t1"},
        {"text": "好好好", "template": "t2"},
        {"text": "好", "template": "t3"},
        {"text": "差", "template": "t4"},
    ]


def test_rerank_keeps_top_scores_in_order() -> None:
    chosen, info = rerank.rerank_items(_items(), FakeScorer(), keep=2)
    assert [item["text"] for item in chosen] == ["好好好", "好"]
    assert info["before"] == 4 and info["after"] == 2
    assert info["mean_kept"] > info["mean_before"]


def test_rerank_keep_zero_returns_empty() -> None:
    chosen, info = rerank.rerank_items(_items(), FakeScorer(), keep=0)
    assert chosen == [] and info["after"] == 0


def test_rerank_does_not_mutate_input() -> None:
    items = _items()
    original = [dict(item) for item in items]
    rerank.rerank_items(items, FakeScorer(), keep=2)
    assert items == original


def test_summarize_reports_scores() -> None:
    _chosen, info = rerank.rerank_items(_items(), FakeScorer(), keep=2)
    line = rerank.summarize(info)
    assert "4 候选 → 2 条" in line and "均分" in line


def test_cli_requires_corpus() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--rerank", "markov"])
    assert excinfo.value.code == 2


def test_cli_rerank_k_without_rerank() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--rerank-k", "5"])
    assert excinfo.value.code == 2


def test_real_markov_smoke(tmp_path: Path, capsys) -> None:
    pytest.importorskip("easy_ai", reason="peasy-ai 未安装，跳过真模型冒烟")
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "a.txt").write_text(
        "他推开会议室的门，发现投影仪还亮着。所有人都看着他，没有人先开口说话。",
        encoding="utf-8",
    )
    assert main(["-n", "4", "--seed", "1", "--rerank", "markov", "--rerank-corpus", str(corpus)]) == 0
    err = capsys.readouterr().err
    assert "重排:" in err
