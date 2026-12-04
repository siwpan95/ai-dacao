"""嵌套引用判据（v0.3）：两层语法、上下文一致性、环检测、搭配约束。

**测什么、为什么**：引用这一层有三类错法，都只在渲染时暴露、且不一定报错 ——
① 中文边界踩坑（``$主角又说`` 会把「主角」之后的字一起吞成槽位名）；
② 同一句里主体变两个人（各槽位独立抽样导致的经典不一致）；
③ 槽位互相引用成环（静态不拦就是递归爆栈）。
另外把「跨进程可复现」钉死：``set`` 遍历顺序受 ``PYTHONHASHSEED`` 影响，
单进程测试永远发现不了这个 bug。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from paixu.textgen.models import (
    Entry,
    Pack,
    SlotDef,
    Template,
    ordered_refs,
    ordered_slots,
    parse_refs,
)
from paixu.textgen.renderer import Renderer, RenderError
from paixu.textgen.validator import ContentError, find_cycles, validate

REPO_ROOT = Path(__file__).resolve().parents[1]


def _pack(**kwargs) -> Pack:
    defaults = dict(
        id="t",
        templates=[Template(id="t1", text="{主角}在{场景}，{转折}")],
        slots={
            "主角": SlotDef("主角", [Entry("打工人")]),
            "场景": SlotDef("场景", [Entry("工位")]),
            "转折": SlotDef("转折", [Entry("结果就这样")]),
        },
    )
    defaults.update(kwargs)
    return Pack(**defaults)


# --------------------------------------------------------------------------- #
# 解析层
# --------------------------------------------------------------------------- #
def test_parse_refs_supports_braced_and_bare() -> None:
    assert parse_refs("${主角}又说 $场景 一句") == {"主角", "场景"}


def test_parse_refs_ignores_escaped_dollar() -> None:
    assert parse_refs("价格 $$5，${主角}埋单") == {"主角"}


def test_parse_refs_does_not_swallow_following_hanzi() -> None:
    """裸 $ 形式会一直吃到非标识符字符 —— 这正是要让作者改用 ${} 的理由。"""
    assert parse_refs("$主角又说了一句") == {"主角又说了一句"}


def test_ordered_refs_follows_first_appearance() -> None:
    assert ordered_refs("${乙}+${甲}+${乙}") == ["乙", "甲"]


def test_ordered_slots_follows_template_text_order() -> None:
    # set 顺序受哈希随机化影响；渲染顺序必须按文本出现顺序，否则跨进程不可复现
    assert ordered_slots("{乙}{甲}{乙}") == ["乙", "甲"]


# --------------------------------------------------------------------------- #
# 上下文一致性
# --------------------------------------------------------------------------- #
def test_reference_reuses_value_already_drawn_for_the_sentence() -> None:
    pack = _pack()
    pack.slots["转折"].entries = [Entry("结果${主角}又说了一句")]
    item = Renderer(pack, seed=1).render_item()
    assert item["slots"]["主角"] == "打工人"
    assert item["text"] == "打工人在工位，结果打工人又说了一句"


def test_reference_to_slot_not_in_template_is_drawn_once_and_shared() -> None:
    pack = _pack()
    pack.templates = [Template(id="t1", text="{主角}说{收尾}")]
    pack.slots["收尾"] = SlotDef("收尾", [Entry("${主角}又来了")])
    item = Renderer(pack, seed=2).render_item()
    assert item["text"] == "打工人说打工人又来了"
    assert item["slots"]["主角"] == "打工人"


def test_reference_takes_value_snapshot_before_modifiers() -> None:
    """引用取的是「抽取时」的值快照；修饰器只包装模板里的直接出现位置。

    这是有意的语义（Tracery 的展开也是定值），不是漏改：句子前半截「又一次打工人」，
    后半截引用处保持干净，读起来反而顺。
    """
    from paixu.textgen.models import Modifier

    pack = _pack()
    pack.templates = [Template(id="t1", text="{主角}{转折}")]
    pack.slots["转折"].entries = [Entry("${主角}还在")]
    pack.modifiers = [Modifier(slot="主角", position="prefix", entries=[Entry("又一次")])]
    assert Renderer(pack, seed=3).render() == "又一次打工人打工人还在"


def test_dollar_escape_renders_literal_dollar() -> None:
    pack = _pack()
    pack.slots["转折"].entries = [Entry("花了 $$5")]
    assert "花了 $5" in Renderer(pack, seed=4).render()


def test_reference_depth_limit_raises_render_error() -> None:
    pack = _pack()
    pack.templates = [Template(id="t1", text="{转折}")]
    pack.slots["转折"].entries = [Entry("$场景")]
    pack.slots["场景"].entries = [Entry("$主角")]
    pack.slots["主角"].entries = [Entry("打工人")]
    with pytest.raises(RenderError, match="引用层级"):
        Renderer(pack, seed=1, max_depth=1).render()


# --------------------------------------------------------------------------- #
# 环检测
# --------------------------------------------------------------------------- #
def test_find_cycles_reports_path() -> None:
    cycles = find_cycles({"A": {"B"}, "B": {"A"}})
    assert cycles and cycles[0][0] == cycles[0][-1]  # 首尾同点，形成闭环
    assert set(cycles[0]) == {"A", "B"}


def test_find_cycles_detects_self_loop() -> None:
    assert find_cycles({"A": {"A"}}) == [["A", "A"]]


def test_find_cycles_dedupes_rotations() -> None:
    cycles = find_cycles({"A": {"B"}, "B": {"C"}, "C": {"A"}})
    assert len(cycles) == 1


def test_find_cycles_handles_diamond_without_false_positive() -> None:
    # A→B, A→C, B→D, C→D 是合法 DAG，不能误报
    assert find_cycles({"A": {"B", "C"}, "B": {"D"}, "C": {"D"}, "D": set()}) == []


def test_validate_rejects_cycle_with_readable_path() -> None:
    pack = _pack()
    pack.slots["转折"].entries = [Entry("$场景")]
    pack.slots["场景"].entries = [Entry("$转折")]
    with pytest.raises(ContentError, match="引用成环"):
        validate(pack)


def test_validate_rejects_reference_to_unknown_slot() -> None:
    pack = _pack()
    pack.slots["转折"].entries = [Entry("$不存在")]
    with pytest.raises(ContentError, match="不存在的槽位"):
        validate(pack)


# --------------------------------------------------------------------------- #
# 搭配约束 requires
# --------------------------------------------------------------------------- #
def test_requires_restricts_candidates_to_tagged_entries() -> None:
    pack = _pack()
    pack.slots["场景"].entries = [
        Entry("工位", tags={"place"}),
        Entry("需求变更群", tags={"channel"}),
    ]
    pack.templates = [
        Template(id="sit", text="坐在{场景}", requires={"场景": {"place"}}),
    ]
    texts = {Renderer(pack, seed=i).render() for i in range(20)}
    assert texts == {"坐在工位"}


def test_requires_accepts_list_and_bare_string() -> None:
    pack = _pack()
    pack.slots["场景"].entries = [Entry("工位", tags={"place"})]
    pack.templates = [Template(id="a", text="{场景}", requires={"场景": ["place"]})]
    assert pack.templates[0].requires == {"场景": {"place"}}
    pack.templates = [Template(id="b", text="{场景}", requires={"场景": "place"})]
    assert pack.templates[0].requires == {"场景": {"place"}}


def test_validate_rejects_unsatisfiable_requires() -> None:
    pack = _pack()
    pack.templates = [Template(id="sit", text="{场景}", requires={"场景": {"nowhere"}})]
    with pytest.raises(ContentError, match="没有词条满足"):
        validate(pack)


def test_validate_rejects_requires_on_unused_slot() -> None:
    pack = _pack()
    pack.templates = [Template(id="x", text="{主角}", requires={"场景": {"place"}})]
    with pytest.raises(ContentError, match="没用到的槽位"):
        validate(pack)


def test_render_error_when_entry_filter_leaves_nothing() -> None:
    pack = _pack()
    with pytest.raises(RenderError, match="--with"):
        Renderer(pack, seed=1, entry_tags={"nowhere"}).render()


# --------------------------------------------------------------------------- #
# 跨进程可复现（修掉的隐藏 bug）
# --------------------------------------------------------------------------- #
def _run_cli(seed: int, hash_seed: str) -> str:
    env = os.environ.copy()
    env["PYTHONHASHSEED"] = hash_seed
    env["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        [sys.executable, "-m", "paixu.textgen", "-n", "5", "--seed", str(seed), "--no-output"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_same_seed_reproduces_across_processes_regardless_of_hash_seed() -> None:
    first = _run_cli(2026, "0")
    second = _run_cli(2026, "12345")
    assert first == second
    assert len(first.strip().splitlines()) == 5
