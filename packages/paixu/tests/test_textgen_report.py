"""报告判据：组合空间、快照对比、A/B 对照、互斥回退的可见性。

**测什么、为什么**：这三样都是「给人看的数字」，最容易出的错不是崩，而是**算错还好看**。
组合空间漏乘修饰器、diff 把「改权重」报成「新增」、A/B 的熵算成最大似然而不是
香农熵 —— 这几种错都不会让程序报警，只会让人拿错数字去做决定。
"""

from __future__ import annotations

from collections import Counter

import pytest

from paixu.textgen.models import Entry, Modifier, Pack, SlotDef, Template
from paixu.textgen.report import (
    arm_summary,
    build_snapshot,
    diff_snapshot,
    entropy,
    format_ab,
    format_diff,
    space_size,
)


def _pack(**kwargs) -> Pack:
    defaults = dict(
        id="t",
        templates=[Template(id="t1", text="{A}{B}")],
        slots={
            "A": SlotDef("A", [Entry("甲"), Entry("乙")]),
            "B": SlotDef("B", [Entry("丙"), Entry("丁"), Entry("戊")]),
        },
    )
    defaults.update(kwargs)
    return Pack(**defaults)


# --------------------------------------------------------------------------- #
# 组合空间
# --------------------------------------------------------------------------- #
def test_space_size_multiplies_slots_and_modifiers() -> None:
    pack = _pack(modifiers=[Modifier(slot="A", entries=[Entry(""), Entry("又")])])
    space = space_size(pack)
    assert space["templates"][0]["slot_combos"] == 6      # 2 × 3
    assert space["modifier_factor"] == 2
    assert space["upper_bound"] == 12                      # 6 × 2


def test_space_size_respects_requires() -> None:
    pack = _pack()
    pack.slots["B"].entries = [Entry("丙", tags={"x"}), Entry("丁")]
    pack.templates = [Template(id="t1", text="{A}{B}", requires={"B": {"x"}})]
    assert space_size(pack)["upper_bound"] == 2            # 只有「丙」可用


def test_space_size_without_modifiers() -> None:
    assert space_size(_pack())["modifier_factor"] == 1


# --------------------------------------------------------------------------- #
# 快照与 diff
# --------------------------------------------------------------------------- #
def test_snapshot_roundtrip_has_no_diff() -> None:
    pack = _pack()
    snap = build_snapshot(pack)
    diff = diff_snapshot(snap, build_snapshot(pack))
    assert diff["summary"] == {"added": 0, "removed": 0, "changed": 0}
    assert diff["space"]["delta_pct"] == 0.0


def test_diff_reports_added_and_removed_entries() -> None:
    pack = _pack()
    before = build_snapshot(pack)
    pack.slots["B"].entries = [Entry("丙"), Entry("己")]
    diff = diff_snapshot(before, build_snapshot(pack))
    assert diff["slots"]["B"]["added"] == ["己"]
    assert diff["slots"]["B"]["removed"] == ["丁", "戊"]
    assert diff["summary"]["added"] == 1 and diff["summary"]["removed"] == 2


def test_diff_reports_weight_change_not_as_add_remove() -> None:
    pack = _pack()
    before = build_snapshot(pack)
    pack.slots["A"].entries[0].weight = 5.0
    diff = diff_snapshot(before, build_snapshot(pack))
    assert diff["slots"]["A"]["added"] == [] and diff["slots"]["A"]["removed"] == []
    assert diff["slots"]["A"]["changed"][0]["field"] == "weight"
    assert diff["slots"]["A"]["changed"][0]["before"] == 1.0


def test_diff_reports_space_delta_percent() -> None:
    pack = _pack()
    before = build_snapshot(pack)      # 2 × 3 = 6
    pack.slots["B"].entries.append(Entry("庚"))   # 2 × 4 = 8
    diff = diff_snapshot(before, build_snapshot(pack))
    assert diff["space"]["after"] > diff["space"]["before"]
    assert diff["space"]["delta_pct"] == pytest.approx(33.3, abs=0.1)


def test_format_diff_mentions_space_and_changes() -> None:
    pack = _pack()
    before = build_snapshot(pack)
    pack.slots["A"].entries = [Entry("甲")]
    lines = format_diff(diff_snapshot(before, build_snapshot(pack)))
    text = "\n".join(lines)
    assert "组合空间" in text and "槽位 A" in text and "- 乙" in text


# --------------------------------------------------------------------------- #
# A/B
# --------------------------------------------------------------------------- #
def test_entropy_is_zero_for_single_category() -> None:
    assert entropy(Counter({"a": 10})) == 0.0


def test_entropy_matches_shannon_for_uniform_distribution() -> None:
    assert entropy(Counter({"a": 5, "b": 5})) == 1.0
    assert entropy(Counter({"a": 1, "b": 1, "c": 1, "d": 1})) == 2.0


def test_arm_summary_counts_unique_and_lengths() -> None:
    pack = _pack()
    items = [
        {"text": "甲丙", "template": "t1"},
        {"text": "甲丙", "template": "t1"},
        {"text": "乙丁", "template": "t2"},
    ]
    summary = arm_summary("A", pack, items)
    assert summary["count"] == 3
    assert summary["unique"] == 2
    assert summary["unique_rate"] == pytest.approx(0.667, abs=0.001)
    assert summary["avg_chars"] == pytest.approx(2.0)
    assert summary["template_entropy"] == pytest.approx(0.918, abs=0.01)


def test_format_ab_renders_table_and_top_templates() -> None:
    pack = _pack()
    arms = [
        arm_summary("A", pack, [{"text": "甲丙", "template": "t1"}]),
        arm_summary("B", pack, [{"text": "乙丁", "template": "t1"}]),
    ]
    lines = format_ab(arms)
    assert "arm" in lines[0]
    assert "A 模板分布 top3" in "\n".join(lines)


# --------------------------------------------------------------------------- #
# CLI 接线
# --------------------------------------------------------------------------- #
def _make_pack(root) -> "object":
    root.mkdir(parents=True, exist_ok=True)
    (root / "lexicons").mkdir(exist_ok=True)
    (root / "templates").mkdir(exist_ok=True)
    (root / "pack.yaml").write_text("id: p\nschema: 1\n", encoding="utf-8")
    (root / "templates" / "t.yaml").write_text(
        'templates:\n  - id: t1\n    text: "{A}"\n', encoding="utf-8"
    )
    (root / "lexicons" / "a.yaml").write_text("slot: A\nentries:\n  - 甲\n  - 乙\n", encoding="utf-8")
    return root


def test_cli_snapshot_then_diff(tmp_path, capsys, monkeypatch) -> None:
    from paixu.textgen.cli import main

    monkeypatch.chdir(tmp_path)
    pack = _make_pack(tmp_path / "pack")
    snap = tmp_path / "snap.json"
    assert main(["--snapshot", str(snap), "--content", str(pack), "--no-builtin", "--no-output"]) == 0
    assert snap.is_file()

    (pack / "lexicons" / "a.yaml").write_text("slot: A\nentries:\n  - 甲\n", encoding="utf-8")
    code = main(["--diff", str(snap), "--content", str(pack), "--no-builtin", "--no-output"])
    out = capsys.readouterr().out
    assert code == 0
    assert "- 乙" in out and "组合空间" in out


def test_cli_diff_with_broken_snapshot_is_usage_error(tmp_path, monkeypatch) -> None:
    from paixu.textgen.cli import main

    monkeypatch.chdir(tmp_path)
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        main(["--diff", str(bad), "--no-output"])
    assert excinfo.value.code == 2


def test_cli_ab_compares_two_packs(tmp_path, capsys, monkeypatch) -> None:
    from paixu.textgen.cli import main

    monkeypatch.chdir(tmp_path)
    a = _make_pack(tmp_path / "a")
    b = _make_pack(tmp_path / "b")
    code = main(["--ab", f"A={a}", "--ab", f"B={b}", "-n", "5", "--seed", "1", "--no-builtin", "--no-output"])
    out = capsys.readouterr().out
    assert code == 0
    assert "模板熵" in out and "A 模板分布" in out


def test_cli_ab_requires_name_dir_form(tmp_path, monkeypatch) -> None:
    from paixu.textgen.cli import main

    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        main(["--ab", "just-a-path", "--no-output"])
    assert excinfo.value.code == 2


def test_cli_ab_conflicts_with_list(tmp_path, monkeypatch) -> None:
    from paixu.textgen.cli import main

    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        main(["--ab", "A=x", "--list"])
    assert excinfo.value.code == 2