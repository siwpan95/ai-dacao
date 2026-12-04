"""渲染器判据：三层随机的确定性、标签过滤、修饰器位置。

**测什么、为什么**：``--seed`` 承诺可复现，这是内容调试的基本工具 ——
同一句出问题时得能再来一遍。另外修饰器的空串分支最容易被当成「没生效」，
所以单独钉一条：空修饰必须等于不加修饰。
"""

from __future__ import annotations

import random

import pytest

from paixu.textgen.models import Entry, Modifier, Pack, SlotDef, Template
from paixu.textgen.renderer import Renderer
from paixu.textgen.sampler import weighted_choice


def _pack(**kwargs) -> Pack:
    defaults = dict(
        id="t",
        templates=[Template(id="t1", text="{主角}在{场景}")],
        slots={
            "主角": SlotDef("主角", [Entry("打工人"), Entry("鸽鸽")]),
            "场景": SlotDef("场景", [Entry("工位"), Entry("茶水间")]),
        },
    )
    defaults.update(kwargs)
    return Pack(**defaults)


def test_same_seed_reproduces_the_same_batch() -> None:
    first = Renderer(_pack(), seed=42).batch(5)
    second = Renderer(_pack(), seed=42).batch(5)
    assert first == second


def test_different_seeds_diverge() -> None:
    assert Renderer(_pack(), seed=1).batch(20) != Renderer(_pack(), seed=2).batch(20)


def test_seed_none_uses_fresh_randomness() -> None:
    assert Renderer(_pack()).batch(20) != Renderer(_pack()).batch(20)


def test_tag_filter_only_uses_matching_templates() -> None:
    pack = _pack(
        templates=[
            Template(id="w", text="W{主角}", tags={"workplace"}),
            Template(id="m", text="M{主角}", tags={"meme"}),
        ]
    )
    texts = Renderer(pack, seed=3).batch(30, {"meme"})
    assert all(text.startswith("M") for text in texts)


def test_unknown_tag_raises_lookup_error() -> None:
    with pytest.raises(LookupError, match="tags="):
        Renderer(_pack(), seed=1).render({"nope"})


def test_prefix_modifier_is_applied() -> None:
    pack = _pack(modifiers=[Modifier(slot="主角", position="prefix", entries=[Entry("又一次")])])
    assert Renderer(pack, seed=1).render().startswith("又一次")


def test_suffix_modifier_is_applied() -> None:
    pack = _pack(modifiers=[Modifier(slot="场景", position="suffix", entries=[Entry("（真的）")])])
    assert any(text.endswith("）") for text in Renderer(pack, seed=1).batch(20))


def test_empty_modifier_equals_no_modifier() -> None:
    """空修饰是「不加修饰」的那一支，不能改变文案（也不能凭空插空格）。"""
    plain = _pack()
    with_empty = _pack(modifiers=[Modifier(slot="主角", position="prefix", entries=[Entry("")])])
    assert Renderer(plain, seed=9).render_item() == Renderer(with_empty, seed=9).render_item()
    assert Renderer(plain, seed=9).batch(10) != []  # 顺带确认基线本身有输出


def test_modifier_for_unused_slot_is_skipped() -> None:
    pack = _pack(modifiers=[Modifier(slot="转折", position="prefix", entries=[Entry("结果")])])
    assert "结果" not in Renderer(pack, seed=5).render()


def test_render_item_reports_template_and_slots() -> None:
    item = Renderer(_pack(), seed=11).render_item()
    assert item["template"] == "t1"
    assert item["text"] == f"{item['slots']['主角']}在{item['slots']['场景']}"


def test_unique_batch_has_no_duplicates() -> None:
    texts = Renderer(_pack(), seed=4).batch(3, unique=True)
    assert len(texts) == len(set(texts)) == 3


def test_unique_batch_gives_up_when_space_is_exhausted() -> None:
    pack = Pack(
        id="tiny",
        templates=[Template(id="only", text="{A}")],
        slots={"A": SlotDef("A", [Entry("唯一")])},
    )
    assert Renderer(pack, seed=1).batch(5, unique=True) == ["唯一"]


def test_batch_zero_or_negative_returns_empty() -> None:
    assert Renderer(_pack()).batch(0) == []
    assert Renderer(_pack()).batch(-3) == []


def test_preview_covers_every_template_and_does_not_consume_rng() -> None:
    pack = _pack(
        templates=[Template(id="a", text="A{主角}"), Template(id="b", text="B{场景}")]
    )
    renderer = Renderer(pack, seed=8)
    samples = renderer.preview()
    assert [sample["template"] for sample in samples] == ["a", "b"]
    # 预览之后再出正文，应当和「没预览过」完全一致
    assert renderer.batch(3) == Renderer(pack, seed=8).batch(3)


# --------------------------------------------------------------------------- #
# 抽样器
# --------------------------------------------------------------------------- #
def test_weighted_choice_never_picks_zero_weight() -> None:
    rng = random.Random(1)
    items = [Entry("零", weight=0.0), Entry("正", weight=1.0)]
    assert {weighted_choice(items, rng).text for _ in range(200)} == {"正"}


def test_weighted_choice_follows_relative_weight() -> None:
    rng = random.Random(0)
    items = [Entry("常见", weight=9.0), Entry("罕见", weight=1.0)]
    picks = [weighted_choice(items, rng).text for _ in range(2000)]
    assert 1700 < picks.count("常见") < 1900


def test_weighted_choice_falls_back_to_uniform() -> None:
    items = [Entry("甲", weight=0.0), Entry("乙", weight=0.0)]
    assert weighted_choice(items, random.Random(2)).text in {"甲", "乙"}


def test_weighted_choice_rejects_empty_pool() -> None:
    with pytest.raises(LookupError):
        weighted_choice([], random.Random(0))
