"""润色后端判据：提示词即内容、后端探测、失败一律降级。

**测什么、为什么**：接 LLM 最怕两件事 —— ① 一个包没装就让整条命令崩掉；
② 某一条调用失败把整批结果带走。这里钉住「脚本第一」的四档行为：
探测不到就换路 / 单条失败退原文 / 整个 AI 层不可用仍出脚本结果（退出码 0）/
只有 `--polish-strict` 才允许失败。模型调用全部用假后端挡在测试之外（CI 上不该有 Ollama）。
还有一条更基础的：不带 `--polish` 时，`paixu.textgen.llm` 连导入都不该发生。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from paixu.textgen.llm import (
    Backend,
    OllamaHttpBackend,
    PolishError,
    Prompt,
    clean_output,
    detect_backend,
    polish_items,
)
from paixu.textgen.models import Entry, Pack, SlotDef, Template
from paixu.textgen.validator import ContentError, validate

REPO_ROOT = Path(__file__).resolve().parents[1]


class _Fake(Backend):
    name = "fake"

    def __init__(self, fn) -> None:
        self.fn = fn
        self.calls: list = []

    def polish(self, prompt: Prompt, text: str, max_chars: int = 0):
        self.calls.append((text, max_chars))
        return self.fn(text, max_chars)


def _items(*texts: str) -> list:
    return [{"text": t, "template": "t1", "slots": {}} for t in texts]


# --------------------------------------------------------------------------- #
# 提示词与输出清理
# --------------------------------------------------------------------------- #
def test_prompt_renders_text_and_max_chars() -> None:
    prompt = Prompt(system="sys", user="改写到 {max_chars} 字内：{text}")
    assert prompt.render("原句", 30) == "改写到 30 字内：原句"


def test_prompt_raises_when_placeholder_missing() -> None:
    prompt = Prompt(system="", user="只写 {text} 和 {oops}")
    with pytest.raises(PolishError, match="提示词渲染失败"):
        prompt.render("原句", 30)


def test_clean_output_strips_wrapping_quotes_and_newlines() -> None:
    assert clean_output('好的，这是改写：\n“打工人又改了”。\n') == "好的，这是改写： “打工人又改了”。"


def test_clean_output_unwraps_quoted_sentence() -> None:
    assert clean_output("“打工人又改了”") == "打工人又改了"
    assert clean_output("「打工人又改了」") == "打工人又改了"


# --------------------------------------------------------------------------- #
# 后端探测
# --------------------------------------------------------------------------- #
def test_detect_backend_falls_back_to_http(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("paixu.textgen.llm._installed", lambda name: False)
    backend, note = detect_backend("auto")
    assert isinstance(backend, OllamaHttpBackend)
    assert "原生 Ollama" in note


def test_detect_backend_prefers_ollama_generator(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("paixu.textgen.llm._installed", lambda name: name == "ollama_generator")
    backend, note = detect_backend("auto")
    assert backend.name == "ollama_generator"
    assert "ollama_generator" in note


def test_detect_backend_honours_explicit_choice() -> None:
    backend, note = detect_backend("ollama", model="qwen2.5")
    assert isinstance(backend, OllamaHttpBackend)
    assert "指定" in note


# --------------------------------------------------------------------------- #
# 逐条润色与降级
# --------------------------------------------------------------------------- #
def test_polish_items_rewrites_text() -> None:
    backend = _Fake(lambda text, limit: f"[{text}]")
    items, failures = polish_items(_items("甲", "乙"), backend, Prompt("", "{text}"), max_chars=10)
    assert [item["text"] for item in items] == ["[甲]", "[乙]"]
    assert all(item["polished"] for item in items)
    assert failures == 0


def test_polish_items_falls_back_to_original_on_empty_result() -> None:
    backend = _Fake(lambda text, limit: "")
    items, failures = polish_items(_items("甲"), backend, Prompt("", "{text}"))
    assert items[0]["text"] == "甲"
    assert items[0]["polished"] is False
    assert failures == 1


def test_polish_items_degrades_on_exception() -> None:
    def boom(text, limit):
        raise RuntimeError("模型抽风")

    items, failures = polish_items(_items("甲"), _Fake(boom), Prompt("", "{text}"))
    assert items[0]["text"] == "甲"
    assert failures == 1


def test_polish_items_reuses_cache_for_duplicate_sentences() -> None:
    backend = _Fake(lambda text, limit: text + "!")
    items, _ = polish_items(_items("甲", "甲"), backend, Prompt("", "{text}"))
    assert len(backend.calls) == 1           # 第二次命中缓存，不再调模型
    assert [item["text"] for item in items] == ["甲!", "甲!"]


def test_polish_items_propagates_backend_unavailable() -> None:
    def unavailable(text, limit):
        raise PolishError("服务没起")

    with pytest.raises(PolishError):
        polish_items(_items("甲"), _Fake(unavailable), Prompt("", "{text}"))


# --------------------------------------------------------------------------- #
# 提示词校验
# --------------------------------------------------------------------------- #
def _pack_with_prompt(user: str) -> Pack:
    return Pack(
        id="t",
        templates=[Template(id="t1", text="{A}")],
        slots={"A": SlotDef("A", [Entry("甲")])},
        prompts={"p": {"system": "", "user": user}},
    )


def test_validate_accepts_good_prompt() -> None:
    validate(_pack_with_prompt("改写：{text}，不超过 {max_chars} 字"))


def test_validate_rejects_prompt_without_text() -> None:
    with pytest.raises(ContentError, match="必须包含"):
        validate(_pack_with_prompt("改写这句话"))


def test_validate_rejects_unknown_prompt_placeholder() -> None:
    with pytest.raises(ContentError, match="不支持的占位符"):
        validate(_pack_with_prompt("{text} {oops}"))


# --------------------------------------------------------------------------- #
# CLI 接线：脚本第一，AI 降级
# --------------------------------------------------------------------------- #
def _write_pack(tmp_path, with_prompts: bool = True):
    pack = tmp_path / "pack"
    (pack / "lexicons").mkdir(parents=True)
    (pack / "templates").mkdir()
    (pack / "pack.yaml").write_text("id: t\nschema: 1\n", encoding="utf-8")
    (pack / "templates" / "t.yaml").write_text(
        'templates:\n  - id: t1\n    text: "{A}"\n', encoding="utf-8"
    )
    (pack / "lexicons" / "a.yaml").write_text("slot: A\nentries:\n  - 原句\n", encoding="utf-8")
    if with_prompts:
        (pack / "prompts").mkdir()
        (pack / "prompts" / "p.yaml").write_text(
            "prompts:\n  polish:\n    system: s\n    user: \"改写：{text}\"\n", encoding="utf-8"
        )
    return pack


def test_cli_polish_uses_detected_backend(tmp_path, capsys, monkeypatch) -> None:
    from paixu.textgen import cli as cli_module

    monkeypatch.chdir(tmp_path)
    pack = _write_pack(tmp_path)
    backend = _Fake(lambda text, limit: "改好的句子")
    # 分支内 `from .llm import ...`，所以补丁要打在 llm 模块上
    monkeypatch.setattr("paixu.textgen.llm.detect_backend", lambda *a, **k: (backend, "测试注入"))

    code = cli_module.main(
        ["-n", "2", "--polish", "--content", str(pack), "--no-builtin", "--no-output"]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert out.splitlines() == ["改好的句子"] * 2


def test_cli_polish_degrades_to_script_output(tmp_path, capsys, monkeypatch) -> None:
    """AI 不可用不是失败：脚本输出照常，退出码仍是 0。"""
    from paixu.textgen import cli as cli_module

    monkeypatch.chdir(tmp_path)
    pack = _write_pack(tmp_path)

    def unavailable(*args, **kwargs):
        raise PolishError("连不上 Ollama")

    monkeypatch.setattr("paixu.textgen.llm.detect_backend", unavailable)
    code = cli_module.main(
        ["-n", "2", "--polish", "--content", str(pack), "--no-builtin", "--no-output"]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert captured.out.splitlines() == ["原句"] * 2   # 退回脚本结果
    assert "AI 层不可用" in captured.err


def test_cli_polish_degrades_when_prompt_missing(tmp_path, capsys, monkeypatch) -> None:
    from paixu.textgen import cli as cli_module

    monkeypatch.chdir(tmp_path)
    pack = _write_pack(tmp_path, with_prompts=False)
    monkeypatch.setattr(
        "paixu.textgen.llm.detect_backend", lambda *a, **k: (_Fake(lambda t, n: t), "注入")
    )
    code = cli_module.main(
        ["-n", "1", "--polish", "--content", str(pack), "--no-builtin", "--no-output"]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert captured.out.strip() == "原句"
    assert "没有提示词" in captured.err


def test_cli_polish_strict_fails_when_unavailable(tmp_path, capsys, monkeypatch) -> None:
    from paixu.textgen import cli as cli_module

    monkeypatch.chdir(tmp_path)
    pack = _write_pack(tmp_path)

    def unavailable(*args, **kwargs):
        raise PolishError("连不上 Ollama")

    monkeypatch.setattr("paixu.textgen.llm.detect_backend", unavailable)
    code = cli_module.main(
        ["-n", "1", "--polish-strict", "--content", str(pack), "--no-builtin", "--no-output"]
    )
    assert code == 1
    assert "polish-strict" in capsys.readouterr().err


def test_cli_json_reports_polish_status(tmp_path, capsys, monkeypatch) -> None:
    import json as jsonlib

    from paixu.textgen import cli as cli_module

    monkeypatch.chdir(tmp_path)
    pack = _write_pack(tmp_path)
    monkeypatch.setattr(
        "paixu.textgen.llm.detect_backend",
        lambda *a, **k: (_Fake(lambda text, limit: text + "！"), "注入"),
    )
    code = cli_module.main(
        ["-n", "2", "--polish", "--format", "json", "--content", str(pack), "--no-builtin", "--no-output"]
    )
    payload = jsonlib.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["polish"]["polished"] == 2
    assert payload["polish"]["backend"] == "fake"


def test_cli_constants_match_llm() -> None:
    """cli 为了不导入 AI 层而复制了默认值 —— 用这条守住漂移。"""
    from paixu.textgen import cli as cli_module
    from paixu.textgen import llm

    assert cli_module.POLISH_BACKENDS == llm.BACKENDS
    assert cli_module.POLISH_DEFAULT_MODEL == llm.DEFAULT_MODEL
    assert cli_module.POLISH_DEFAULT_HOST == llm.DEFAULT_HOST


def test_default_path_does_not_import_llm() -> None:
    """脚本第一：不带 --polish 时，AI 模块连导入都不该发生。"""
    import subprocess
    import sys

    code = (
        "import sys\n"
        "from paixu.textgen.cli import main\n"
        "main(['-n', '1', '--no-output', '-q'])\n"
        "print('LLM_IMPORTED', 'paixu.textgen.llm' in sys.modules)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    assert "LLM_IMPORTED False" in result.stdout
