"""禁词判据（v0.4）：两道闸分工 + 丢弃重抽 + 指纹与分布输出。

**测什么、为什么**：禁词有两道闸，覆盖的是两种不同事故 ——
① 词条/模板**本身**带禁词（内容问题，`--validate` 直接报，别等抽中）；
② 各槽位单独看都干净，**拼起来**才出现禁词（组合问题，只能渲染期拦）。
把这两条混成一条，要么漏掉②，要么把①也降级成「偶尔少一条」。
另外钉住 `--stats` 的期望值语义：Σ期望 应当等于抽样次数，否则数字会骗人。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from paixu.textgen.ban import BanList, audit_pack
from paixu.textgen.models import Entry, Modifier, Pack, SlotDef, Template
from paixu.textgen.renderer import Renderer, RenderError

yaml = pytest.importorskip("yaml", reason="内容包是 YAML，需要 PyYAML")


def _pack(**kwargs) -> Pack:
    defaults = dict(
        id="t",
        templates=[Template(id="t1", text="{主角}{动作}")],
        slots={
            "主角": SlotDef("主角", [Entry("打工人"), Entry("鸽鸽")]),
            "动作": SlotDef("动作", [Entry("把模板套了三层"), Entry("面无表情地发呆")]),
        },
    )
    defaults.update(kwargs)
    return Pack(**defaults)


# --------------------------------------------------------------------------- #
# BanList
# --------------------------------------------------------------------------- #
def test_banlist_hits_dedupes_and_keeps_order() -> None:
    banned = BanList(["鸽鸽", "打工人"])
    assert banned.hits("打工人说鸽鸽、鸽鸽又说打工人") == ["打工人", "鸽鸽"]


def test_banlist_prefers_longest_match() -> None:
    banned = BanList(["赌", "赌博"])
    assert banned.hits("涉嫌赌博") == ["赌博"]


def test_empty_banlist_is_falsy_and_never_matches() -> None:
    banned = BanList(["  ", ""])
    assert not banned and len(banned) == 0
    assert banned.hits("任何文本") == []


def test_banlist_from_file_skips_comments(tmp_path: Path) -> None:
    words = tmp_path / "words.txt"
    words.write_text("# 注释\n\n鸽鸽\n打工人\n", encoding="utf-8")
    assert BanList.from_paths([words]).words == {"鸽鸽", "打工人"}


def test_banlist_from_directory_reads_txt(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.txt").write_text("甲\n", encoding="utf-8")
    (tmp_path / "b.md").write_text("乙\n", encoding="utf-8")
    (tmp_path / "skip.json").write_text("丙\n", encoding="utf-8")
    assert BanList.from_paths([tmp_path]).words == {"甲", "乙"}


# --------------------------------------------------------------------------- #
# 第一道闸：静态审核
# --------------------------------------------------------------------------- #
def test_audit_reports_entries_templates_and_modifiers() -> None:
    pack = _pack()
    pack.slots["主角"].entries = [Entry("鸽鸽", source="c.yaml")]
    pack.templates = [Template(id="bad", text="{主角}在鸽鸽里")]
    pack.modifiers = [Modifier(slot="主角", position="prefix", entries=[Entry("鸽鸽")])]
    problems = audit_pack(pack, BanList(["鸽鸽"]))
    text = "\n".join(problems)
    assert "c.yaml" in text          # 词条命中带来源
    assert "[bad]" in text           # 模板命中带 ID
    assert "修饰器" in text


def test_audit_passes_clean_pack() -> None:
    assert audit_pack(_pack(), BanList(["不存在的词"])) == []


# --------------------------------------------------------------------------- #
# 第二道闸：渲染期丢弃
# --------------------------------------------------------------------------- #
def test_render_drops_sentences_that_become_banned_only_when_joined() -> None:
    """词条各自干净，拼起来才出现「人面」—— 只有渲染期能拦住。"""
    pack = _pack()
    banned = BanList(["人面"])
    assert audit_pack(pack, banned) == []  # 静态这一闸放过
    items = Renderer(pack, seed=1, banned=banned).batch_items(20)
    assert items  # 还有不含禁词的组合能出
    assert all("人面" not in item["text"] for item in items)


def test_render_counts_dropped_sentences() -> None:
    pack = Pack(
        id="always",
        templates=[Template(id="t", text="{A}")],
        slots={"A": SlotDef("A", [Entry("必命中")])},
    )
    renderer = Renderer(pack, seed=1, banned=BanList(["命中"]))
    assert renderer.batch_items(5) == []          # 全都命中，给不出正文
    assert renderer.stats["dropped"] > 0


def test_strict_raises_on_first_hit() -> None:
    pack = Pack(
        id="always",
        templates=[Template(id="t", text="{A}")],
        slots={"A": SlotDef("A", [Entry("必命中")])},
    )
    with pytest.raises(RenderError, match="命中禁词"):
        Renderer(pack, seed=1, banned=BanList(["命中"]), strict=True).render()


def test_empty_banlist_disables_filtering() -> None:
    renderer = Renderer(_pack(), seed=1, banned=BanList([]))
    assert renderer.banned is None
    assert len(renderer.batch(5)) == 5


# --------------------------------------------------------------------------- #
# 分布记账
# --------------------------------------------------------------------------- #
def test_expected_frequencies_sum_to_draws() -> None:
    from paixu.textgen.cli import _distribution

    pack = _pack()
    renderer = Renderer(pack, seed=7)
    renderer.batch_items(30)
    dist = _distribution(renderer, pack)
    assert dist["draws"] == 30
    assert sum(t["expected"] for t in dist["templates"]) == pytest.approx(30, abs=0.1)
    for slot in dist["slots"].values():
        assert sum(e["expected"] for e in slot["entries"]) == pytest.approx(
            slot["draws"], abs=0.1
        )


def test_observation_counts_match_rendered_items() -> None:
    pack = _pack()
    renderer = Renderer(pack, seed=11)
    items = renderer.batch_items(12)
    observed = sum(
        entry["observed"]
        for slot in _dist(renderer, pack)["slots"].values()
        for entry in slot["entries"]
    )
    # 主角 + 动作 两个槽位各抽 12 次
    assert observed == 24
    assert len(items) == 12


def _dist(renderer: Renderer, pack: Pack) -> dict:
    from paixu.textgen.cli import _distribution

    return _distribution(renderer, pack)


def test_pack_fingerprint_is_stable_and_content_sensitive(tmp_path: Path) -> None:
    from paixu.textgen.loader import load_pack

    root = tmp_path / "p"
    (root / "lexicons").mkdir(parents=True)
    (root / "pack.yaml").write_text("id: fp\nschema: 1\n", encoding="utf-8")
    lexicon = root / "lexicons" / "a.yaml"
    lexicon.write_text("slot: A\nentries:\n  - 甲\n", encoding="utf-8")

    first = load_pack(root).fingerprint()
    assert first == load_pack(root).fingerprint()  # 同样内容 → 同样指纹
    lexicon.write_text("slot: A\nentries:\n  - 乙\n", encoding="utf-8")
    assert load_pack(root).fingerprint() != first  # 内容变了指纹就变
