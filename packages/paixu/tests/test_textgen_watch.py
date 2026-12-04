"""监听与 locale 判据（v0.5）：静默期去抖、失败保留、语言过滤。

**测什么、为什么**：轮询监听的难点从来不是「发现变化」，而是「一次保存别触发五次」
—— VS Code 之类是「写临时文件 + 原子 rename」，一次保存能抖出好几个事件，
文件甚至短暂消失。所以这里用可注入的 sleep 精确控制时序，钉住三件事：
① 变了才回调；② 连续抖动只回调一次；③ 回调失败不切断循环。
locale 那侧钉住「文本词库不受语言过滤影响」—— 它本来就没有语言属性。
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, Optional

import pytest

from paixu.textgen.cli import main
from paixu.textgen.loader import load_content
from paixu.textgen.watch import snapshot, watch_loop

yaml = pytest.importorskip("yaml", reason="内容包是 YAML，需要 PyYAML")


class _Sleeper:
    """假 sleep：第 n 次被调用时执行预置动作，用来精确编排时序。"""

    def __init__(self, actions: Optional[Dict[int, Callable[[], None]]] = None) -> None:
        self.actions = actions or {}
        self.calls = 0

    def __call__(self, seconds: float) -> None:
        self.calls += 1
        action = self.actions.get(self.calls)
        if action is not None:
            action()


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def test_snapshot_tracks_content_files(tmp_path: Path) -> None:
    _write(tmp_path / "a.yaml", "x: 1")
    _write(tmp_path / "skip.bin", "binary")
    shot = snapshot([tmp_path])
    assert list(shot) == [str(tmp_path / "a.yaml")]


def test_snapshot_changes_when_file_changes(tmp_path: Path) -> None:
    target = tmp_path / "a.yaml"
    _write(target, "x: 1")
    before = snapshot([tmp_path])
    _write(target, "x: 22")
    assert snapshot([tmp_path]) != before


def test_watch_loop_without_changes_never_calls_back(tmp_path: Path) -> None:
    _write(tmp_path / "a.yaml", "x: 1")
    calls = []
    assert watch_loop([tmp_path], lambda: calls.append(1), max_rounds=3, sleep=_Sleeper()) == 0
    assert calls == []


def test_watch_loop_calls_back_once_per_change(tmp_path: Path) -> None:
    target = tmp_path / "a.yaml"
    _write(target, "x: 1")
    calls = []
    # 内容长度也变：Windows 上同尺寸覆盖的 mtime 可能滞后一轮才可见，
    # 真实编辑（加一个词条、改一句文案）几乎总伴随长度变化
    sleeper = _Sleeper({1: lambda: _write(target, "x: 2222")})
    assert watch_loop([tmp_path], lambda: calls.append(1), max_rounds=3, sleep=sleeper) == 1
    assert len(calls) == 1


def test_watch_loop_debounces_bursty_writes(tmp_path: Path) -> None:
    """模拟编辑器原子写：一次保存期间文件连改两次，只该重载一次。"""
    target = tmp_path / "a.yaml"
    _write(target, "x: 1")
    calls = []
    sleeper = _Sleeper(
        {
            1: lambda: _write(target, "x: 2"),  # 轮询间隔里被改了
            2: lambda: _write(target, "x: 333"),  # 静默期里又被改了
        }
    )
    watch_loop([tmp_path], lambda: calls.append(1), max_rounds=3, sleep=sleeper)
    assert len(calls) == 1


def test_watch_loop_propagates_callback_failure(tmp_path: Path) -> None:
    """监听器不吞异常：重载失败由调用方（CLI）决定保留旧内容，而不是这里假装没事。"""
    target = tmp_path / "a.yaml"
    _write(target, "x: 1")
    attempts = []

    def boom() -> None:
        attempts.append(1)
        raise RuntimeError("内容坏了")

    with pytest.raises(RuntimeError):
        watch_loop(
            [tmp_path],
            boom,
            max_rounds=2,
            sleep=_Sleeper({1: lambda: _write(target, "x: 2222")}),
        )
    assert attempts == [1]


def test_watch_rejects_json_format(capsys) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--watch", "--format", "json"])
    assert excinfo.value.code == 2


def test_watch_rejects_validate_combination(capsys) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--watch", "--validate"])
    assert excinfo.value.code == 2


# --------------------------------------------------------------------------- #
# locale 过滤
# --------------------------------------------------------------------------- #
def _make_locale_pack(root: Path, locale: str, text: str) -> Path:
    (root / "templates").mkdir(parents=True)
    (root / "lexicons").mkdir()
    _write(root / "pack.yaml", f"id: {locale}\nschema: 1\nlocale: {locale}\n")
    _write(root / "templates" / "t.yaml", f'templates:\n  - id: t.{locale}\n    text: "{text}"\n')
    _write(root / "lexicons" / "a.yaml", f"slot: A\nentries:\n  - {text}\n")
    return root


def test_locale_filters_packs(tmp_path: Path) -> None:
    content = tmp_path / "content"
    _make_locale_pack(content / "zh", "zh-CN", "中文")
    _make_locale_pack(content / "en", "en-US", "hello")

    zh = load_content([content], builtin=False, locale="zh-CN")
    assert [t.id for t in zh.templates] == ["t.zh-CN"]
    en = load_content([content], builtin=False, locale="en-US")
    assert [t.id for t in en.templates] == ["t.en-US"]


def test_locale_keeps_text_lexicons(tmp_path: Path) -> None:
    """文本词表没有语言属性，不该被 --locale 过滤掉。"""
    content = tmp_path / "content"
    _make_locale_pack(content / "en", "en-US", "hello")
    lists = tmp_path / "output"
    lists.mkdir()
    (lists / "备注.txt").write_text("随便写\n", encoding="utf-8")

    pack = load_content([content], output_dirs=[lists], builtin=False, locale="en-US")
    assert "备注" in pack.slots
    assert [t.id for t in pack.templates] == ["t.en-US"]


def test_locale_without_match_leaves_no_templates(tmp_path: Path) -> None:
    content = tmp_path / "content"
    _make_locale_pack(content / "en", "en-US", "hello")
    pack = load_content([content], builtin=False, locale="ja-JP")
    assert pack.templates == []
