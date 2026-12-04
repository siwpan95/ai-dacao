"""互斥判据（§八.5）：`excludes` 让「主角不是鸽鸽」时不再配鸽鸽的梗。

**测什么、为什么**：文档原本的例子是「同一句里不重复同一主角」，但那个场景已被
「引用 + 上下文」覆盖了；`excludes` 真正解决的是**跨槽位语义冲突** ——
「深夜改稿的编辑……鸽鸽的蛋还是没吃到」这种句子语法通、语义错。
另外两条边界：候选全被排斥时必须**回退**（不能让整批渲染失败），
以及排斥标签写错时必须在校验期报（否则永远静默失效）。
"""

from __future__ import annotations

import pytest

from paixu.textgen.models import Entry, Pack, SlotDef, Template
from paixu.textgen.renderer import Renderer
from paixu.textgen.validator import ContentError, validate


def _pack(**kwargs) -> Pack:
    defaults = dict(
        id="t",
        templates=[Template(id="t1", text="{主角}{收尾}")],
        slots={
            "主角": SlotDef("主角", [Entry("打工人", excludes={"pigeon"}), Entry("鸽鸽")]),
            "收尾": SlotDef(
                "收尾", [Entry("干活", weight=5), Entry("鸽鸽的蛋", tags={"pigeon"})]
            ),
        },
    )
    defaults.update(kwargs)
    return Pack(**defaults)


def test_entry_parses_excludes_from_yaml(tmp_path) -> None:
    pytest.importorskip("yaml")
    from paixu.textgen.loader import load_pack

    root = tmp_path / "p"
    (root / "lexicons").mkdir(parents=True)
    (root / "pack.yaml").write_text("id: p\nschema: 1\n", encoding="utf-8")
    (root / "lexicons" / "a.yaml").write_text(
        "slot: A\nentries:\n  - text: 甲\n    excludes: [x, y]\n", encoding="utf-8"
    )
    entry = load_pack(root).slots["A"].entries[0]
    assert entry.excludes == {"x", "y"}


def test_excluded_tag_never_appears_after_drawing_that_entry() -> None:
    pack = _pack()
    # 固定成「打工人」：种子挑到它之后，收尾不该再出 pigeon
    texts = {Renderer(pack, seed=seed).render() for seed in range(30)}
    assert all("鸽鸽的蛋" not in text for text in texts if text.startswith("打工人"))
    assert any("鸽鸽的蛋" in text for text in texts)  # 鸽鸽在场时仍可能出


def test_excludes_applies_across_slots_not_within_context() -> None:
    """已抽到的值走上下文复用，不重复触发排斥 —— 只有新抽取才更新 blocked。"""
    pack = _pack()
    pack.templates = [Template(id="t1", text="{主角}{收尾}{主角}")]
    item = Renderer(pack, seed=1).render_item()
    assert item["text"].count(item["slots"]["主角"]) == 2  # 复用的是同一个主角


def test_falls_back_when_every_candidate_is_excluded() -> None:
    pack = Pack(
        id="t",
        templates=[Template(id="t1", text="{A}{B}")],
        slots={
            "A": SlotDef("A", [Entry("甲", excludes={"b"})]),
            "B": SlotDef("B", [Entry("乙", tags={"b"})]),  # 全部被排斥
        },
    )
    renderer = Renderer(pack, seed=1)
    assert renderer.render() == "甲乙"  # 回退而不是报错
    assert renderer.stats["exclusion_fallbacks"] == 1


def test_validate_rejects_unknown_exclusion_tag() -> None:
    pack = _pack()
    pack.slots["主角"].entries[0] = Entry("打工人", excludes={"nowhere"})
    with pytest.raises(ContentError, match="不存在的标签"):
        validate(pack)


def test_excludes_combines_with_requires() -> None:
    pack = _pack()
    pack.templates = [
        Template(id="sit", text="{主角}{收尾}", requires={"收尾": {"pigeon"}}),
    ]
    # requires 只留 pigeon，excludes 又把它排掉 → 回退到 pigeon 并计数
    renderer = Renderer(pack, seed=3)
    items = [renderer.render_item() for _ in range(10)]
    assert all("鸽鸽的蛋" in item["text"] for item in items)
    assert renderer.stats["exclusion_fallbacks"] > 0
