"""加载器判据：合并语义 + 「paixu 输出当词库」这条接缝。

**测什么、为什么**：``merge_packs`` 的两个方向最容易写反 —— 模板要「后覆盖」，
词条要「去重合并」。写反了不会报错，只会让用户改了半天内容却没生效，
或者让同一个词被抽中的概率凭空翻倍。接缝那侧同理：行首编号既是列表序号
也是权重，剥错了就是权重全变 1，静默无感。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from paixu.textgen.loader import (
    find_pack_dirs,
    load_content,
    load_pack,
    load_text_dir,
    load_text_slot,
    merge_packs,
)
from paixu.textgen.models import Entry, Pack, SlotDef, Template
from paixu.textgen.validator import ContentError

yaml = pytest.importorskip("yaml", reason="内容包是 YAML，需要 PyYAML")


def _pack(root: Path, *, pack_id: str = "p1", priority: int = 0, lexicons: str = "", templates: str = "") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pack.yaml").write_text(
        f"id: {pack_id}\nversion: 1.0.0\nlocale: zh-CN\nschema: 1\npriority: {priority}\n",
        encoding="utf-8",
    )
    if lexicons:
        (root / "lexicons").mkdir(exist_ok=True)
        (root / "lexicons" / "main.yaml").write_text(lexicons, encoding="utf-8")
    if templates:
        (root / "templates").mkdir(exist_ok=True)
        (root / "templates" / "main.yaml").write_text(templates, encoding="utf-8")
    return root


# --------------------------------------------------------------------------- #
# 结构化包
# --------------------------------------------------------------------------- #
def test_entries_accept_plain_string_and_object(tmp_path: Path) -> None:
    root = _pack(
        tmp_path / "p",
        lexicons="slot: 主角\nentries:\n  - 打工人\n  - text: 鸽鸽\n    weight: 3\n    tags: [meme]\n",
    )
    slot = load_pack(root).slots["主角"]
    assert [entry.text for entry in slot.entries] == ["打工人", "鸽鸽"]
    assert slot.entries[1].weight == 3.0
    assert slot.entries[1].tags == {"meme"}
    assert slot.entries[0].weight == 1.0


def test_slot_name_falls_back_to_filename(tmp_path: Path) -> None:
    root = _pack(tmp_path / "p")
    (root / "lexicons").mkdir()
    (root / "lexicons" / "收尾.yaml").write_text("entries:\n  - 真香\n", encoding="utf-8")
    assert "收尾" in load_pack(root).slots


def test_pack_requires_meta_file(tmp_path: Path) -> None:
    with pytest.raises(ContentError, match="缺少 pack.yaml"):
        load_pack(tmp_path)


def test_unknown_schema_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "p"
    root.mkdir()
    (root / "pack.yaml").write_text("id: p\nschema: 99\n", encoding="utf-8")
    with pytest.raises(ContentError, match="schema 99"):
        load_pack(root)


def test_template_slots_are_parsed_from_text(tmp_path: Path) -> None:
    root = _pack(
        tmp_path / "p",
        lexicons="slot: 主角\nentries:\n  - 打工人\n",
        templates="templates:\n  - id: t1\n    text: \"{主角}说{收尾}\"\n",
    )
    template = load_pack(root).templates[0]
    assert template.slots == {"主角", "收尾"}  # 收尾 不存在，留给 validator 拦
    assert template.weight == 1.0


# --------------------------------------------------------------------------- #
# 合并
# --------------------------------------------------------------------------- #
def _simple(slot: str, texts: list[str], *, priority: int = 0, tid: str = "t1", text: str = "{主角}") -> Pack:
    return Pack(
        id=f"p{priority}",
        priority=priority,
        slots={slot: SlotDef(slot, [Entry(text=t) for t in texts])},
        templates=[Template(id=tid, text=text)],
    )


def test_merge_overrides_template_by_id() -> None:
    low = _simple("主角", ["甲"], priority=0, tid="tpl.same", text="低优先 {主角}")
    high = _simple("主角", ["乙"], priority=100, tid="tpl.same", text="高优先 {主角}")
    merged = merge_packs([low, high])
    assert len(merged.templates) == 1
    assert merged.templates[0].text.startswith("高优先")


def test_merge_order_does_not_depend_on_input_order() -> None:
    low = _simple("主角", ["甲"], priority=0, tid="tpl.same", text="低")
    high = _simple("主角", ["乙"], priority=100, tid="tpl.same", text="高")
    assert merge_packs([high, low]).templates[0].text == "高"
    assert merge_packs([low, high]).templates[0].text == "高"


def test_merge_appends_entries_and_collapses_duplicates() -> None:
    a = _simple("主角", ["甲", "乙"])
    b = _simple("主角", ["乙", "丙"])
    merged = merge_packs([a, b])
    assert [entry.text for entry in merged.slots["主角"].entries] == ["甲", "乙", "丙"]
    assert merged.deduped == 1  # 「乙」被吃掉，不该变成两倍权重


def test_merge_duplicate_keeps_higher_weight_and_unions_tags() -> None:
    low = Pack(id="low", slots={"主角": SlotDef("主角", [Entry("甲", weight=1.0)])})
    high = Pack(id="high", priority=10, slots={"主角": SlotDef("主角", [Entry("甲", weight=5.0, tags={"x"})])})
    entry = merge_packs([low, high]).slots["主角"].entries[0]
    assert entry.weight == 5.0
    assert entry.tags == {"x"}


def test_merge_does_not_mutate_source_entries() -> None:
    low = Pack(id="low", slots={"主角": SlotDef("主角", [Entry("甲", weight=1.0)])})
    high = Pack(id="high", priority=10, slots={"主角": SlotDef("主角", [Entry("甲", weight=9.0)])})
    merge_packs([low, high])
    assert low.slots["主角"].entries[0].weight == 1.0  # 源包保持原样


def test_merge_empty_returns_empty_pack() -> None:
    assert merge_packs([]).id == "empty"


# --------------------------------------------------------------------------- #
# paixu 输出 → 文本词库
# --------------------------------------------------------------------------- #
def _list(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_text_slot_uses_line_number_as_weight(tmp_path: Path) -> None:
    slot = load_text_slot(_list(tmp_path / "主角.txt", "3. 打工人\n1. 鸽鸽\n"))
    assert [(e.text, e.weight) for e in slot.entries] == [("打工人", 3.0), ("鸽鸽", 1.0)]
    assert slot.name == "主角"


def test_text_slot_strips_list_markers_without_numbers(tmp_path: Path) -> None:
    slot = load_text_slot(_list(tmp_path / "s.txt", "一、张三\nA) 李四\n（2）王五\n"))
    assert [e.text for e in slot.entries] == ["张三", "李四", "王五"]
    assert [e.weight for e in slot.entries] == [1.0, 1.0, 2.0]


def test_text_slot_keeps_decimal_numbers(tmp_path: Path) -> None:
    # 1.5 倍 不是编号（paixu 的既有判断），文本必须原样保留
    slot = load_text_slot(_list(tmp_path / "s.txt", "1.5 倍速\n"))
    assert slot.entries[0].text == "1.5 倍速"
    assert slot.entries[0].weight == 1.0


def test_text_slot_skips_comments_and_blanks_and_dedupes(tmp_path: Path) -> None:
    slot = load_text_slot(_list(tmp_path / "s.txt", "# 注释\n\n打工人\n1. 打工人\n"))
    assert [e.text for e in slot.entries] == ["打工人"]


def test_text_slot_reads_slot_directive(tmp_path: Path) -> None:
    slot = load_text_slot(_list(tmp_path / "whatever.txt", "# slot: 收尾\n真香\n"))
    assert slot.name == "收尾"


def test_text_slot_keeps_quotes_but_drops_list_bullets(tmp_path: Path) -> None:
    slot = load_text_slot(_list(tmp_path / "s.txt", "· 「开会」\n- 《张三》\n"))
    # 只剥列表符号；引号书名号是文案的一部分，不能像排序键那样 lstrip 掉
    assert [e.text for e in slot.entries] == ["「开会」", "《张三》"]


def test_text_dir_maps_each_file_to_a_slot(tmp_path: Path) -> None:
    _list(tmp_path / "主角.txt", "打工人\n")
    _list(tmp_path / "收尾.txt", "真香\n")
    pack = load_text_dir(tmp_path)
    assert pack is not None
    assert sorted(pack.slots) == ["主角", "收尾"]
    assert pack.priority < 0  # 文本词库最先合并，不覆盖任何包


def test_text_dir_ignores_sorted_txt(tmp_path: Path) -> None:
    _list(tmp_path / "sorted.txt", "张三\n")
    assert load_text_dir(tmp_path) is None


def test_text_dir_missing_returns_none(tmp_path: Path) -> None:
    assert load_text_dir(tmp_path / "nope") is None


# --------------------------------------------------------------------------- #
# 总装
# --------------------------------------------------------------------------- #
def test_load_content_merges_builtin_and_text_lists(tmp_path: Path) -> None:
    lists = tmp_path / "output"
    lists.mkdir()
    _list(lists / "收尾.txt", "9. 我自己的收尾\n")
    pack = load_content([], output_dirs=[lists])
    endings = {entry.text for entry in pack.slots["收尾"].entries}
    assert "我自己的收尾" in endings  # 文本词库进来了
    assert "这活儿，脚本比人稳。" in endings  # 内置包也还在
    weight = next(e.weight for e in pack.slots["收尾"].entries if e.text == "我自己的收尾")
    assert weight == 9.0


def test_load_content_without_builtin(tmp_path: Path) -> None:
    lists = tmp_path / "output"
    lists.mkdir()
    _list(lists / "收尾.txt", "只有这一条\n")
    pack = load_content([], output_dirs=[lists], builtin=False)
    assert sorted(pack.slots) == ["收尾"]
    assert pack.templates == []


def test_load_content_rejects_dir_without_packs(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    with pytest.raises(ContentError, match="没有内容包"):
        load_content([tmp_path / "empty"], builtin=False)


def test_find_pack_dirs_is_recursive_but_bounded(tmp_path: Path) -> None:
    _pack(tmp_path / "group" / "a")
    _pack(tmp_path / "b")
    found = {path.name for path in find_pack_dirs(tmp_path)}
    assert found == {"a", "b"}


# --------------------------------------------------------------------------- #
# schema 迁移链
# --------------------------------------------------------------------------- #
def test_latest_schema_defaults_to_one() -> None:
    from paixu.textgen.loader import latest_schema

    assert latest_schema() == 1


def test_pack_with_newer_schema_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "future"
    root.mkdir()
    (root / "pack.yaml").write_text("id: f\nschema: 99\n", encoding="utf-8")
    with pytest.raises(ContentError, match="拒绝加载"):
        load_pack(root)


def test_registered_migration_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from paixu.textgen import loader

    def migrate_1_to_2(meta):
        meta["id"] = f"{meta['id']}-v2"
        return meta

    monkeypatch.setitem(loader.MIGRATIONS, 1, migrate_1_to_2)
    assert loader.latest_schema() == 2
    root = _pack(tmp_path / "p")
    assert load_pack(root).id == "p1-v2"


def test_migration_chain_advances_schema_even_if_migration_forgets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """迁移函数忘了写 schema 也不能死循环 —— 链自己推进版本。"""
    from paixu.textgen import loader

    monkeypatch.setitem(loader.MIGRATIONS, 1, lambda meta: {**meta, "id": "a"})
    monkeypatch.setitem(loader.MIGRATIONS, 2, lambda meta: {**meta, "id": meta["id"] + "b"})

    migrated = loader.migrate_meta({"id": "x", "schema": 1}, "test")
    assert migrated["schema"] == 3
    assert migrated["id"] == "ab"


def test_missing_migration_step_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from paixu.textgen import loader

    monkeypatch.setitem(loader.MIGRATIONS, 2, lambda meta: meta)  # 有 2→3，缺 1→2
    with pytest.raises(ContentError, match="缺少 schema 1→2"):
        loader.migrate_meta({"id": "x", "schema": 1}, "test")


def test_migration_does_not_mutate_input(monkeypatch: pytest.MonkeyPatch) -> None:
    """迁移函数拿到的是副本：它改自己的 dict 不该污染调用方手里那份。"""
    from paixu.textgen import loader

    def mutate(meta):
        meta["id"] = "changed"
        return meta

    monkeypatch.setitem(loader.MIGRATIONS, 1, mutate)
    original = {"id": "x", "schema": 1}
    loader.migrate_meta(original, "test")
    assert original["id"] == "x"
