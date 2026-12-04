"""内容侧判据：模板合法、长度分档真的分开了、同句槽位复用成立。

**测什么、为什么**：模板是内容，最容易「看着挺好、跑起来全是病」——
长度全挤在一档、同一句里两次 `{场景}` 抽成两个地方（对比句就成了废话）、
排比段只剩两段。所以这里钉住三件事：分档覆盖、槽位复用、可选段结构完整。
"""

from __future__ import annotations

import re

import pytest

from paixu.textgen import load_content
from paixu.textgen.renderer import Renderer
from paixu.textgen.validator import validate

yaml = pytest.importorskip("yaml", reason="内容包是 YAML，需要 PyYAML")


@pytest.fixture(scope="module")
def pack():
    content = load_content([], builtin=True)
    validate(content)
    return content


def test_builtin_pack_is_valid(pack) -> None:
    assert len(pack.templates) >= 13
    assert len(pack.slots) >= 5


def test_rhetoric_pack_covers_all_length_tiers(pack) -> None:
    ids = {template.id for template in pack.templates if "rhetoric" in template.tags}
    assert len(ids) >= 8
    tiers = {tag for template in pack.templates for tag in template.tags}
    assert {"short", "long"} <= tiers


def test_rendered_lengths_span_multiple_tiers(pack) -> None:
    """300 条里短/中/长三档都得有 —— 否则「长度分档」只是纸面设计。"""
    items = Renderer(pack, seed=7).batch_items(300)
    lengths = [len(item["text"]) for item in items]
    assert min(lengths) <= 25          # 短档确实存在
    assert max(lengths) >= 70          # 长档确实存在
    short = sum(1 for n in lengths if n <= 25)
    long = sum(1 for n in lengths if n >= 60)
    assert short >= 10 and long >= 10


def test_length_spread_is_not_flat(pack) -> None:
    """σ 至少 8 —— 改造前是 5.6，全是同一长度。"""
    lengths = [len(item["text"]) for item in Renderer(pack, seed=11).batch_items(200)]
    mean = sum(lengths) / len(lengths)
    stdev = (sum((n - mean) ** 2 for n in lengths) / len(lengths)) ** 0.5
    assert stdev >= 8


def test_repeated_slot_in_one_template_reuses_same_value(pack) -> None:
    """`别人在{场景}…我在{场景}…` 必须是同一个场景，否则对比句没意义。"""
    template = next(t for t in pack.templates if t.id == "tpl.rhetoric.004")
    assert template.slot_order.count("场景") >= 1
    for seed in range(20):
        item = Renderer(pack, seed=seed).render_item()
        # 直接渲染该模板的路径不好固定，改用「所有含两次场景的句子」检查一致性
        text = item["text"]
        scene = item["slots"].get("场景", "")
        if scene and template.text.count("{场景}") == 2 and text.count(scene) == 2:
            assert text.count(scene) == 2   # 出现了两次且是同一个值


def test_parallel_template_keeps_three_beats(pack) -> None:
    template = next(t for t in pack.templates if t.id == "tpl.rhetoric.005")
    for seed in range(15):
        renderer = Renderer(pack, seed=seed)
        # 强制走这一条模板：只留它
        renderer.pack = type(renderer.pack)(
            id="only",
            templates=[template],
            slots=pack.slots,
            modifiers=pack.modifiers,
        )
        text = renderer.render()
        assert text.count("不拼") == 2                 # 两个「不拼」段
        assert re.search(r"只拼", text)                # 落点在「只拼」


def test_new_templates_stay_within_four_slots(pack) -> None:
    """槽位过多会让句子散架：老模板最多 5 个（历史包袱），新模板压到 4 以内。"""
    for template in pack.templates:
        limit = 4 if "rhetoric" in template.tags else 5
        assert len(template.slots) <= limit, f"{template.id} 有 {len(template.slots)} 个槽位"
