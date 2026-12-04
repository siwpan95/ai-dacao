"""粉碎机与循环判据：切得可用、只增不减、两个停止条件都灵。

**测什么、为什么**：粉碎机最容易「切出一堆垃圾还显得很能干」——
按固定长度切会得到「二十」「州刺」，按标点切会得到整句。所以这里钉住过滤层的四条线
（长度、虚词首尾、汉字占比、模板残留）。循环那侧钉住两个停止条件：
`target`（够用了）与 `saturation`（榨干了）——只留一个，不是无限跑就是提前停。
"""

from __future__ import annotations

from paixu.textgen import splitter
from paixu.textgen.cycle import CycleReport, run_cycles


# --------------------------------------------------------------------------- #
# 切分与过滤
# --------------------------------------------------------------------------- #
def test_split_sentences_breaks_on_chinese_endings() -> None:
    assert splitter.split_sentences("甲来了。乙走了！丙呢？") == ["甲来了", "乙走了", "丙呢"]


def test_split_phrases_strips_punctuation() -> None:
    assert splitter.split_phrases("结果甲方说，还是要第一版") == ["结果甲方说", "还是要第一版"]


def test_long_chunk_is_cut_into_bounded_pieces() -> None:
    pieces = splitter.split_phrases("一" * 40)
    assert all(len(piece) <= splitter.MAX_LEN for piece in pieces)
    assert sum(len(piece) for piece in pieces) == 40


def test_usable_rejects_weak_heads_and_tails() -> None:
    assert not splitter.usable("的工位")      # 虚词开头
    assert not splitter.usable("工位的")      # 虚词结尾
    assert splitter.usable("凌晨三点的工位")


def test_usable_rejects_short_long_and_non_hanzi() -> None:
    assert not splitter.usable("二十")                 # 太短
    assert not splitter.usable("一" * (splitter.MAX_LEN + 1))  # 太长
    assert not splitter.usable("abc123")               # 汉字占比不足


def test_usable_rejects_template_residue() -> None:
    assert not splitter.usable("结果{主角}说")
    assert not splitter.usable("花了$5的钱")


def test_extract_counts_across_sentences() -> None:
    counter = splitter.extract(["凌晨三点的工位。凌晨三点的工位。", "凌晨三点的工位"])
    assert counter["凌晨三点的工位"] == 3


# --------------------------------------------------------------------------- #
# 入库
# --------------------------------------------------------------------------- #
def test_merge_into_skips_existing() -> None:
    counter = splitter.extract(["凌晨三点的工位。茶水间的灯。"])
    fresh = splitter.merge_into(counter, existing={"凌晨三点的工位"})
    assert [text for text, _ in fresh] == ["茶水间的灯"]


def test_feed_fragments_is_incremental_and_keeps_max_weight(tmp_path) -> None:
    first = splitter.extract(["凌晨三点的工位。凌晨三点的工位。"])
    added, total = splitter.feed_fragments(tmp_path, "碎片", first, limit=10)
    assert (added, total) == (1, 1)

    # 同样的内容再喂一次：不新增，权重不叠加
    added2, total2 = splitter.feed_fragments(tmp_path, "碎片", first, limit=10)
    assert (added2, total2) == (0, 1)

    lexicon = splitter.read_lexicon(tmp_path / "碎片.txt")
    assert list(lexicon) == ["凌晨三点的工位"]


def test_lexicon_roundtrip(tmp_path) -> None:
    path = tmp_path / "碎片.txt"
    splitter.write_lexicon(path, {"甲甲甲": 3, "乙乙乙": 1})
    assert splitter.read_lexicon(path) == {"甲甲甲": 3, "乙乙乙": 1}


# --------------------------------------------------------------------------- #
# 饱和判据
# --------------------------------------------------------------------------- #
def test_saturation_needs_full_window() -> None:
    assert not splitter.saturation_reached([0], threshold=2, window=2)
    assert not splitter.saturation_reached([0, 5], threshold=2, window=2)
    assert splitter.saturation_reached([0, 1], threshold=2, window=2)


def test_saturation_only_looks_at_recent_window() -> None:
    assert splitter.saturation_reached([9, 9, 1, 1], threshold=2, window=2)


# --------------------------------------------------------------------------- #
# 循环外壳
# --------------------------------------------------------------------------- #
class _FakeRenderer:
    def __init__(self, texts):
        self.texts = texts
        self.seeds = []

    def batch_items(self, count):
        return [{"text": text, "template": "t", "slots": {}} for text in self.texts[:count]]


def test_run_cycles_rebuilds_each_cycle_with_new_seed(tmp_path) -> None:
    builds = []

    def build(cycle):
        builds.append(cycle)
        return object(), _FakeRenderer(["凌晨三点的工位。"])

    reports = run_cycles(
        build, cycles=2, count=1, feed_dir=tmp_path, slot="碎片", saturation=False
    )
    assert builds == [1, 2]
    assert [r.cycle for r in reports] == [1, 2]


def test_run_cycles_stops_when_target_reached(tmp_path) -> None:
    def build(cycle):
        return object(), _FakeRenderer(["凌晨三点的工位。"])

    reports = run_cycles(
        build, cycles=5, count=1, feed_dir=tmp_path, slot="碎片", target=1, saturation=False
    )
    assert len(reports) == 1
    assert reports[-1].stop == "target"


def test_run_cycles_stops_on_saturation(tmp_path) -> None:
    """第 1 圈只新增 1 条（已低于阈值 2），第 2 圈 0 条 → 连续两圈枯竭，停。

    不去给首圈开豁免：首圈就只切出 1 条，说明素材本来就少，早停比空转好。
    """

    def build(cycle):
        return object(), _FakeRenderer(["凌晨三点的工位。"])

    reports = run_cycles(
        build, cycles=10, count=1, feed_dir=tmp_path, slot="碎片",
        saturation=True, threshold=2, window=2,
    )
    assert reports[-1].stop == "saturated"
    assert len(reports) == 2
    assert [r.added for r in reports] == [1, 0]


def test_run_cycles_marks_cycles_when_limit_hit(tmp_path) -> None:
    def build(cycle):
        # 每圈给不同内容，保证一直有新增
        return object(), _FakeRenderer([f"第{cycle}圈的素材片段。"])

    reports = run_cycles(
        build, cycles=2, count=1, feed_dir=tmp_path, slot="碎片", saturation=False
    )
    assert reports[-1].stop == "cycles"


def test_cycle_report_line_mentions_reason() -> None:
    report = CycleReport(cycle=3, generated=5, candidates=6, added=1, total=42, stop="saturated")
    line = report.line()
    assert "第 3 圈" in line and "枯竭" in line and "42" in line
