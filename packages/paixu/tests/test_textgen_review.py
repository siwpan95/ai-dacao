"""评审闭环判据：文件格式、折算是温和的、累计只增不减、覆盖表可读。

**测什么、为什么**：这层最容易出的错不是崩，而是**悄悄把权重带偏** ——
一次 ``+`` 就把权重翻倍（命中率的陷阱）、重复 apply 让数字滚雪球、
stats 用不可读的拼接 key。所以这里钉住四条：样本门槛、上下限、
以 base 为锚单调收敛、YAML 里是嵌套结构而不是 ``场景\\0茶水间``。
"""

from __future__ import annotations

import pytest

from paixu.textgen.models import Entry, Pack, SlotDef, Template
from paixu.textgen.review import (
    Verdict,
    apply_overrides,
    build_overrides,
    build_review,
    compute_weight,
    fold_verdicts,
    load_weights,
    merge_stats,
    parse_review,
    save_weights,
)

yaml = pytest.importorskip("yaml", reason="权重表是 YAML，需要 PyYAML")


def _pack() -> Pack:
    return Pack(
        id="t",
        templates=[Template(id="t1", text="{A}", weight=3.0)],
        slots={"A": SlotDef("A", [Entry("甲", weight=2.0), Entry("乙")])},
    )


# --------------------------------------------------------------------------- #
# 导出与解析
# --------------------------------------------------------------------------- #
def test_build_review_is_human_editable() -> None:
    pack = _pack()
    text = build_review(
        [{"text": "甲在丙", "template": "t1", "slots": {"A": "甲"}}], pack, seed=7
    )
    assert "[ ] 1. 甲在丙" in text
    assert "# id=px-" in text and "模板=t1 | A=甲" in text
    assert "seed=7" in text


def test_parse_review_reads_marks_and_meta() -> None:
    text = (
        "# 头部注释\n"
        "[+] 1. 甲在丙\n"
        "    # 模板=t1 | A=甲 | B=乙\n"
        "[-] 2. 乙在丁\n"
        "    # 模板=t2 | A=乙\n"
        "[ ] 3. 未标\n"
        "    # 模板=t1 | A=丙\n"
    )
    verdicts, problems = parse_review(text)
    assert problems == []
    assert [v.mark for v in verdicts] == ["+", "-", " "]
    assert verdicts[0].template == "t1"
    assert verdicts[0].slots == {"A": "甲", "B": "乙"}
    assert [v.counted for v in verdicts] == [True, True, False]


def test_parse_review_reports_bad_lines_without_raising() -> None:
    verdicts, problems = parse_review("[ ] 1. 甲\n随便一行不是注释\n")
    assert len(verdicts) == 1
    assert any("无法识别" in p for p in problems)


def test_parse_review_warns_when_meta_is_empty() -> None:
    _, problems = parse_review("[+] 1. 甲\n    # 什么都没有\n")
    assert any("没有模板或槽位" in p for p in problems)


# --------------------------------------------------------------------------- #
# 折算
# --------------------------------------------------------------------------- #
def test_fold_verdicts_credits_template_and_entries() -> None:
    verdicts = [
        Verdict(mark="+", index=1, text="x", template="t1", slots={"A": "甲", "B": "$引用"}),
        Verdict(mark="-", index=2, text="y", template="t1", slots={"A": "甲"}),
        Verdict(mark=" ", index=3, text="z", template="t2", slots={"A": "乙"}),
    ]
    counts = fold_verdicts(verdicts)
    assert counts["templates"]["t1"] == {"plus": 1, "minus": 1}
    assert counts["slots"]["A"]["甲"] == {"plus": 1, "minus": 1}
    assert "B" not in counts["slots"]        # 引用值反查不到词条，跳过
    assert "t2" not in counts["templates"]   # 未标记的不计


def test_compute_weight_needs_minimum_votes() -> None:
    assert compute_weight(2.0, 1, 0) == 2.0   # 样本 1 < 3
    assert compute_weight(2.0, 2, 0) == 2.0   # 样本 2 < 3
    assert compute_weight(2.0, 3, 0) == pytest.approx(3.2, abs=0.001)


def test_compute_weight_is_symmetric_around_base() -> None:
    up = compute_weight(2.0, 3, 0)
    down = compute_weight(2.0, 0, 3)
    assert up > 2.0 > down
    assert up - 2.0 == pytest.approx(2.0 - down, abs=0.01)


def test_compute_weight_respects_bounds() -> None:
    assert compute_weight(2.0, 100, 1) <= 2.0 * 3.0
    assert compute_weight(2.0, 0, 100) >= 2.0 * 0.2
    assert compute_weight(0.0, 5, 0) == 0.0   # 基准非正时不动


def test_merge_stats_accumulates() -> None:
    first = {"templates": {"t1": {"plus": 1, "minus": 0}}, "slots": {"A": {"甲": {"plus": 2, "minus": 1}}}}
    second = {"templates": {"t1": {"plus": 0, "minus": 2}}, "slots": {"A": {"甲": {"plus": 1, "minus": 0}}}}
    merged = merge_stats(first, second)
    assert merged["templates"]["t1"] == {"plus": 1, "minus": 2}
    assert merged["slots"]["A"]["甲"] == {"plus": 3, "minus": 1}


def test_build_overrides_reports_changes_and_skips_unknown() -> None:
    pack = _pack()
    stats = {
        "templates": {"t1": {"plus": 3, "minus": 0}, "gone": {"plus": 9, "minus": 0}},
        "slots": {"A": {"甲": {"plus": 0, "minus": 3}, "不存在": {"plus": 5, "minus": 0}}},
    }
    overrides, changes = build_overrides(pack, stats)
    assert overrides["templates"]["t1"] == pytest.approx(4.8)   # 3.0 × 1.6
    assert overrides["slots"]["A"]["甲"] == pytest.approx(0.8)   # 2.0 × 0.4
    assert "gone" not in overrides["templates"]          # 模板已删，忽略
    assert "不存在" not in overrides["slots"]["A"]        # 词条已删，忽略
    assert any("t1" in line for line in changes)


def test_build_overrides_is_anchored_to_base_not_previous_override() -> None:
    """多轮 apply 从 base 重算，不因上一轮覆盖值产生滚雪球。"""
    pack = _pack()
    one_round = {"templates": {}, "slots": {"A": {"甲": {"plus": 3, "minus": 0}}}}
    two_rounds = {"templates": {}, "slots": {"A": {"甲": {"plus": 6, "minus": 0}}}}
    first = build_overrides(pack, one_round)[0]["slots"]["A"]["甲"]
    second = build_overrides(pack, two_rounds)[0]["slots"]["A"]["甲"]
    assert first < second <= 2.0 * 3.0     # 单调上升但有上界


# --------------------------------------------------------------------------- #
# 覆盖表读写
# --------------------------------------------------------------------------- #
def test_weights_roundtrip_keeps_nested_structure(tmp_path) -> None:
    path = tmp_path / "weights.yaml"
    overrides = {"templates": {"t1": 4.8}, "slots": {"A": {"甲": 1.2}}}
    stats = {"templates": {"t1": {"plus": 3, "minus": 0}}, "slots": {"A": {"甲": {"plus": 1, "minus": 2}}}}
    save_weights(path, overrides, stats)

    raw = path.read_text("utf-8")
    assert "甲: 1.2" in raw and "plus: 3" in raw
    assert "\\x00" not in raw and "\x00" not in raw   # 不用拼接 key

    loaded_overrides, loaded_stats = load_weights(path)
    assert loaded_overrides["slots"]["A"]["甲"] == 1.2
    assert loaded_stats["slots"]["A"]["甲"] == {"plus": 1, "minus": 2}


def test_load_weights_missing_file_returns_empty(tmp_path) -> None:
    overrides, stats = load_weights(tmp_path / "nope.yaml")
    assert overrides == {"templates": {}, "slots": {}}
    assert stats == {"templates": {}, "slots": {}}


def test_apply_overrides_updates_pack() -> None:
    pack = _pack()
    changed = apply_overrides(pack, {"templates": {"t1": 9.0}, "slots": {"A": {"甲": 0.5}}})
    assert changed == 2
    assert pack.templates[0].weight == 9.0
    assert pack.slots["A"].entries[0].weight == 0.5


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _cli_pack(tmp_path):
    pack = tmp_path / "pack"
    (pack / "lexicons").mkdir(parents=True)
    (pack / "templates").mkdir()
    (pack / "pack.yaml").write_text("id: p\nschema: 1\n", encoding="utf-8")
    (pack / "templates" / "t.yaml").write_text(
        'templates:\n  - id: t1\n    text: "{A}"\n', encoding="utf-8"
    )
    (pack / "lexicons" / "a.yaml").write_text(
        "slot: A\nentries:\n  - 甲\n  - 乙\n", encoding="utf-8"
    )
    return pack


def test_cli_review_then_apply(tmp_path, capsys, monkeypatch) -> None:
    from paixu.textgen.cli import main

    monkeypatch.chdir(tmp_path)
    pack = _cli_pack(tmp_path)
    review = tmp_path / "review.txt"
    weights = tmp_path / "w.yaml"

    assert main([
        "-n", "3", "--seed", "1", "--review", str(review), "--weights", str(weights),
        "--content", str(pack), "--no-builtin", "--no-output",
    ]) == 0
    assert review.is_file() and "[ ] 1." in review.read_text("utf-8")

    # 全部标 +，连做两轮才够样本门槛（3 次）
    marked = review.read_text("utf-8").replace("[ ]", "[+]")
    review.write_text(marked, encoding="utf-8")
    for _ in range(2):
        assert main(["--apply", str(review), "--weights", str(weights),
                     "--content", str(pack), "--no-builtin", "--no-output"]) == 0
    out = weights.read_text("utf-8")
    assert "overrides:" in out and "templates:" in out


def test_cli_apply_with_no_marks_changes_nothing(tmp_path, capsys, monkeypatch) -> None:
    from paixu.textgen.cli import main

    monkeypatch.chdir(tmp_path)
    pack = _cli_pack(tmp_path)
    review = tmp_path / "review.txt"
    review.write_text("[ ] 1. 甲\n    # 模板=t1 | A=甲\n", encoding="utf-8")
    weights = tmp_path / "w.yaml"
    code = main(["--apply", str(review), "--weights", str(weights),
                 "--content", str(pack), "--no-builtin", "--no-output"])
    out = capsys.readouterr().out
    assert code == 0
    assert "没有需要调整的条目" in out
    assert load_weights(weights)[0] == {"templates": {}, "slots": {}}


def test_cli_review_rejects_json(tmp_path, monkeypatch) -> None:
    from paixu.textgen.cli import main

    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        main(["--review", "x.txt", "--format", "json"])
    assert excinfo.value.code == 2


def test_ledger_and_status(tmp_path: Path) -> None:
    from paixu.textgen.archive import append_items
    from paixu.textgen.review import Verdict, review_status, write_ledger

    archive = tmp_path / "arch"
    append_items(archive, [{"text": "甲在丙", "template": "t1"}, {"text": "乙在丁", "template": "t2"}])
    ledger = tmp_path / "ledger.jsonl"
    assert write_ledger(ledger, [Verdict("+", 1, "甲在丙"), Verdict(" ", 2, "乙在丁")]) == 1
    report = review_status(archive, ledger)
    assert report["total"] == 2 and report["reviewed"] == 1 and report["unreviewed"] == 1


def test_cli_review_status(tmp_path: Path, capsys) -> None:
    from paixu.textgen.archive import append_items
    from paixu.textgen.cli import main
    from paixu.textgen.review import Verdict, write_ledger

    archive = tmp_path / "arch"
    append_items(archive, [{"text": "甲在丙", "template": "t1"}])
    ledger = tmp_path / "ledger.jsonl"
    write_ledger(ledger, [Verdict("+", 1, "甲在丙")])
    capsys.readouterr()
    assert main(["--review-status", str(archive), "--ledger", str(ledger)]) == 0
    out = capsys.readouterr().out
    assert "成品 1 条" in out and "已评审 1" in out
