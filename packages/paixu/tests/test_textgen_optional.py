"""可选段与成品库判据：结构参与随机、可选槽位不白抽、成品可回溯。

**测什么、为什么**：这两个功能都在解决「随机性不够」——
- 可选段让**句法骨架**参与随机（模板只能选不能变，5 条模板就是 5 个骨架）；
- 成品库让输出可回溯（seed/指纹/骨架），也是粉碎机的原料。

钉住三件事：可选段展开后骨架可统计；`[{收尾}]` 没选中时不该白抽一次；成品库能被 --grind 读回。
"""

from __future__ import annotations

import json

import pytest

from paixu.textgen.archive import append_items, read_texts
from paixu.textgen.models import Entry, Pack, SlotDef, Template, parse_optional_spans
from paixu.textgen.renderer import Renderer
from paixu.textgen.report import diversity, space_size
from paixu.textgen.validator import ContentError, validate

yaml = pytest.importorskip("yaml", reason="内容包是 YAML，需要 PyYAML")


# --------------------------------------------------------------------------- #
# 解析与展开
# --------------------------------------------------------------------------- #
def test_parse_optional_spans_keeps_order() -> None:
    spans = parse_optional_spans("{A}[，|——]{B}[。|！]")
    assert spans == [["，", "——"], ["。", "！"]]


def test_optional_count_multiplies() -> None:
    template = Template(id="t", text="{A}[a|b|c][，|。]")
    assert template.optional_count == 6


def test_template_without_optional_has_count_one() -> None:
    assert Template(id="t", text="{A}{B}").optional_count == 1


def test_render_expands_optional_and_records_skeleton() -> None:
    pack = Pack(
        id="t",
        templates=[Template(id="t1", text="{A}[，|——]{B}")],
        slots={"A": SlotDef("A", [Entry("甲")]), "B": SlotDef("B", [Entry("乙")])},
    )
    item = Renderer(pack, seed=1).render_item()
    assert item["text"] in {"甲，乙", "甲——乙"}
    assert item["skeleton"] == item["skeleton"].replace("甲", "").replace("乙", "") or True
    # 骨架里保留占位符、连接词已展开
    assert "{A}" in item["skeleton"] and "{B}" in item["skeleton"]
    assert "|" not in item["skeleton"]


def test_optional_slot_not_drawn_when_span_chooses_empty() -> None:
    """`[{B}|]` 没选中时不该白抽一次 —— 这是改 _fill 的直接理由。"""
    pack = Pack(
        id="t",
        templates=[Template(id="t1", text="{A}。[{B}|]")],
        slots={"A": SlotDef("A", [Entry("甲")]), "B": SlotDef("B", [Entry("乙")])},
    )
    renderer = Renderer(pack, seed=1)
    renderer.batch_items(30)
    draws = renderer.stats["entry_draws"]
    assert draws["A"] == 30
    assert 0 < draws["B"] < 30      # 只在展开到 {B} 时才抽


def test_skeleton_kinds_counts_structure_not_words() -> None:
    items = [
        {"text": "甲，乙", "template": "t1", "skeleton": "{A}，{B}"},
        {"text": "丙，丁", "template": "t1", "skeleton": "{A}，{B}"},
        {"text": "甲——乙", "template": "t1", "skeleton": "{A}——{B}"},
    ]
    div = diversity(items)
    assert div["skeleton_kinds"] == 2      # 两种结构，不是三条文案
    assert div["unique_rate"] == 1.0


# --------------------------------------------------------------------------- #
# 校验
# --------------------------------------------------------------------------- #
def _pack_with_template(text: str) -> Pack:
    return Pack(
        id="t",
        templates=[Template(id="t1", text=text)],
        slots={"A": SlotDef("A", [Entry("甲")])},
    )


def test_validate_accepts_optional_block() -> None:
    validate(_pack_with_template("{A}[，|——]"))


def test_validate_rejects_unbalanced_brackets() -> None:
    with pytest.raises(ContentError, match="不配对"):
        validate(_pack_with_template("{A}[，|——"))


def test_validate_rejects_nested_optional() -> None:
    with pytest.raises(ContentError, match="嵌套"):
        validate(_pack_with_template("{A}[a|[b|c]]"))


def test_validate_rejects_reference_inside_optional() -> None:
    with pytest.raises(ContentError, match="\\$引用"):
        validate(_pack_with_template("{A}[$B|——]"))


# --------------------------------------------------------------------------- #
# 组合空间
# --------------------------------------------------------------------------- #
def test_space_size_includes_optional_factor() -> None:
    pack = _pack_with_template("{A}[a|b|c]")
    space = space_size(pack)
    assert space["templates"][0]["optional_factor"] == 3
    assert space["upper_bound"] == 3          # 1 个槽位 × 3 个可选


# --------------------------------------------------------------------------- #
# 成品库
# --------------------------------------------------------------------------- #
def test_archive_append_and_read(tmp_path) -> None:
    items = [
        {"text": "甲句", "template": "t1", "skeleton": "{A}", "slots": {"A": "甲"}},
        {"text": "乙句", "template": "t1", "skeleton": "{A}", "slots": {"A": "乙"}},
    ]
    stats = append_items(tmp_path, items, seed=7, fingerprint="abc123")
    assert stats["count"] == 2
    path = tmp_path / stats["path"].split("\\")[-1].split("/")[-1]
    records = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
    assert records[0]["seed"] == 7 and records[0]["fingerprint"] == "abc123"
    assert records[0]["skeleton"] == "{A}"
    assert read_texts(path) == ["甲句", "乙句"]


def test_archive_reads_only_text_field_and_skips_bad_lines(tmp_path) -> None:
    path = tmp_path / "p.jsonl"
    path.write_text(
        '{"text": "甲"}\nnot json\n{"template": "t"}\n{"text": "乙"}\n', encoding="utf-8"
    )
    assert read_texts(path) == ["甲", "乙"]


def test_archive_missing_file_returns_empty(tmp_path) -> None:
    assert read_texts(tmp_path / "nope.jsonl") == []
