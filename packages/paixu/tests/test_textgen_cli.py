"""CLI 判据：退出码、stdout/stderr 分流、以及「output/ 自动并入词库」这条默认行为。

**测什么、为什么**：``paixu-textgen`` 的价值一半在命令行契约上 ——
``| jq`` 能拿到结构化结果、失败时退出码能让脚本停住。默认行为那几条
（``./content`` 与 ``./output`` 存在就自动加载）最容易在重构里被悄悄改掉，
所以每条都用 ``monkeypatch.chdir`` 钉在临时目录里验。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from paixu.textgen.cli import main

yaml = pytest.importorskip("yaml", reason="内容包是 YAML，需要 PyYAML")


def _make_pack(root: Path, *, priority: int = 0, endings: str = "甲\n") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pack.yaml").write_text(
        f"id: test\nversion: 1.0.0\nschema: 1\npriority: {priority}\n", encoding="utf-8"
    )
    (root / "lexicons").mkdir(exist_ok=True)
    (root / "templates").mkdir(exist_ok=True)
    (root / "templates" / "t.yaml").write_text(
        "templates:\n  - id: t.only\n    text: \"{主角}+{收尾}\"\n", encoding="utf-8"
    )
    (root / "lexicons" / "c.yaml").write_text(
        "slot: 主角\nentries:\n  - 打工人\n", encoding="utf-8"
    )
    (root / "lexicons" / "e.yaml").write_text(
        f"slot: 收尾\nentries:\n  - {endings}\n", encoding="utf-8"
    )
    return root


def _run(argv, capsys):
    code = main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_renders_requested_count(tmp_path: Path, capsys) -> None:
    pack = _make_pack(tmp_path / "pack")
    code, out, _ = _run(["-n", "3", "--seed", "1", "--content", str(pack), "--no-builtin", "--no-output"], capsys)
    assert code == 0
    assert out.splitlines() == ["打工人+甲"] * 3


def test_json_format_carries_template_and_slots(tmp_path: Path, capsys) -> None:
    pack = _make_pack(tmp_path / "pack")
    code, out, _ = _run(
        ["-n", "1", "--content", str(pack), "--no-builtin", "--no-output", "--format", "json"], capsys
    )
    assert code == 0
    payload = json.loads(out)
    assert payload["ok"] is True
    assert payload["items"][0]["template"] == "t.only"
    assert payload["items"][0]["slots"] == {"主角": "打工人", "收尾": "甲"}


def test_ndjson_is_one_object_per_line(tmp_path: Path, capsys) -> None:
    pack = _make_pack(tmp_path / "pack")
    code, out, _ = _run(
        ["-n", "2", "--content", str(pack), "--no-builtin", "--no-output", "--format", "ndjson"], capsys
    )
    assert code == 0
    lines = out.strip().splitlines()
    assert len(lines) == 2
    assert all(json.loads(line)["text"] == "打工人+甲" for line in lines)


def test_list_works_even_without_templates(tmp_path: Path, capsys, monkeypatch) -> None:
    """--list 是诊断命令：只有词表没有模板时也该能看清单，不该直接失败。"""
    monkeypatch.chdir(tmp_path)  # 别让仓库根的 ./content 混进来
    lists = tmp_path / "output"
    lists.mkdir()
    (lists / "主角.txt").write_text("2. 打工人\n", encoding="utf-8")
    code, out, _ = _run(["--list", "--no-builtin"], capsys)
    assert code == 0
    assert "主角: 1 条" in out


def test_render_without_templates_exits_1(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    lists = tmp_path / "output"
    lists.mkdir()
    (lists / "主角.txt").write_text("打工人\n", encoding="utf-8")
    code, out, err = _run(["--no-builtin"], capsys)
    assert code == 1
    assert "没有任何模板" in err
    assert out == ""


def test_with_filters_entries_by_tag(tmp_path: Path, capsys, monkeypatch) -> None:
    """--with 是词条级过滤，和模板级 --tag 分开：只留带标签的词条。"""
    monkeypatch.chdir(tmp_path)
    pack = tmp_path / "pack"
    (pack / "lexicons").mkdir(parents=True)
    (pack / "templates").mkdir()
    (pack / "pack.yaml").write_text("id: t\nschema: 1\n", encoding="utf-8")
    (pack / "templates" / "t.yaml").write_text(
        'templates:\n  - id: t1\n    text: "{A}"\n', encoding="utf-8"
    )
    (pack / "lexicons" / "a.yaml").write_text(
        "slot: A\nentries:\n  - text: 甲\n  - text: 乙\n    tags: [meme]\n", encoding="utf-8"
    )
    code, out, _ = _run(
        ["--content", str(pack), "--no-builtin", "--no-output", "-n", "3", "--with", "meme"], capsys
    )
    assert code == 0
    assert out.splitlines() == ["乙"] * 3


def test_with_leaving_a_slot_empty_exits_1(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    pack = tmp_path / "pack"
    (pack / "lexicons").mkdir(parents=True)
    (pack / "templates").mkdir()
    (pack / "pack.yaml").write_text("id: t\nschema: 1\n", encoding="utf-8")
    (pack / "templates" / "t.yaml").write_text(
        'templates:\n  - id: t1\n    text: "{A}{B}"\n', encoding="utf-8"
    )
    (pack / "lexicons" / "a.yaml").write_text(
        "slot: A\nentries:\n  - text: 甲\n    tags: [meme]\n", encoding="utf-8"
    )
    (pack / "lexicons" / "b.yaml").write_text(
        "slot: B\nentries:\n  - text: 乙\n", encoding="utf-8"
    )
    code, _, err = _run(
        ["--content", str(pack), "--no-builtin", "--no-output", "--with", "meme"], capsys
    )
    assert code == 1
    assert "B" in err and "没有词条" in err


def test_list_shows_entry_references(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    pack = tmp_path / "pack"
    (pack / "lexicons").mkdir(parents=True)
    (pack / "templates").mkdir()
    (pack / "pack.yaml").write_text("id: t\nschema: 1\n", encoding="utf-8")
    (pack / "templates" / "t.yaml").write_text(
        'templates:\n  - id: t1\n    text: "{A}{B}"\n', encoding="utf-8"
    )
    (pack / "lexicons" / "a.yaml").write_text("slot: A\nentries:\n  - 甲\n", encoding="utf-8")
    (pack / "lexicons" / "b.yaml").write_text(
        "slot: B\nentries:\n  - ${A}又来了\n", encoding="utf-8"
    )
    code, out, _ = _run(["--list", "--content", str(pack), "--no-builtin", "--no-output"], capsys)
    assert code == 0
    assert "词条引用:" in out
    assert "B → A" in out


def test_ban_hit_fails_validation(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    pack = _make_pack(tmp_path / "pack", endings="鸽鸽的蛋")
    words = tmp_path / "ban.txt"
    words.write_text("鸽鸽\n", encoding="utf-8")
    code, out, err = _run(
        ["--validate", "--ban", str(words), "--content", str(pack), "--no-builtin", "--no-output"],
        capsys,
    )
    assert code == 1
    assert "禁词" in err
    assert out == ""


def test_ban_filters_rendered_text_and_warns(tmp_path: Path, capsys, monkeypatch) -> None:
    """禁词只在拼接后出现时，静态审核放过、渲染期丢弃。"""
    monkeypatch.chdir(tmp_path)
    pack = _make_pack(tmp_path / "pack")
    words = tmp_path / "ban.txt"
    words.write_text("打工人+甲\n", encoding="utf-8")  # 只有拼起来才命中
    code, out, err = _run(
        ["-n", "3", "--ban", str(words), "--content", str(pack), "--no-builtin", "--no-output"],
        capsys,
    )
    assert code == 0
    assert out == ""              # 唯一组合被丢弃，给不出正文
    assert "禁词丢弃" in err


def test_stats_text_goes_to_stderr(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    pack = _make_pack(tmp_path / "pack")
    code, out, err = _run(
        ["-n", "4", "--stats", "--content", str(pack), "--no-builtin", "--no-output"], capsys
    )
    assert code == 0
    assert len(out.splitlines()) == 4          # 正文不受污染
    assert "分布（指纹" in err and "期望" in err


def test_stats_in_json_payload(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    pack = _make_pack(tmp_path / "pack")
    code, out, _ = _run(
        ["-n", "3", "--stats", "--format", "json", "--content", str(pack), "--no-builtin", "--no-output"],
        capsys,
    )
    assert code == 0
    payload = json.loads(out)
    assert payload["stats"]["draws"] == 3
    assert len(payload["stats"]["fingerprint"]) == 12


def test_strict_ban_exits_1(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    pack = _make_pack(tmp_path / "pack")
    words = tmp_path / "ban.txt"
    words.write_text("打工人+甲\n", encoding="utf-8")
    code, _, err = _run(
        ["-n", "2", "--ban", str(words), "--strict", "--content", str(pack), "--no-builtin", "--no-output"],
        capsys,
    )
    assert code == 1
    assert "命中禁词" in err


def test_validate_only_checks_and_stays_quiet_on_stdout(tmp_path: Path, capsys) -> None:
    pack = _make_pack(tmp_path / "pack")
    code, out, _ = _run(["--validate", "--content", str(pack), "--no-builtin", "--no-output"], capsys)
    assert code == 0
    assert out == ""


def test_broken_pack_exits_1_and_reports_on_stderr(tmp_path: Path, capsys) -> None:
    pack = _make_pack(tmp_path / "pack")
    (pack / "templates" / "t.yaml").write_text(
        "templates:\n  - id: t.only\n    text: \"{不存在}\"\n", encoding="utf-8"
    )
    code, out, err = _run(["--content", str(pack), "--no-builtin", "--no-output"], capsys)
    assert code == 1
    assert "不存在" in err
    assert out == ""


def test_broken_pack_still_emits_json_envelope(tmp_path: Path, capsys) -> None:
    pack = _make_pack(tmp_path / "pack")
    (pack / "templates" / "t.yaml").write_text("templates:\n  - id: t\n    text: \"{缺}\"\n", encoding="utf-8")
    code, out, _ = _run(
        ["--content", str(pack), "--no-builtin", "--no-output", "--format", "json"], capsys
    )
    assert code == 1
    assert json.loads(out)["ok"] is False


def test_missing_content_dir_is_a_usage_error(capsys) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--content", "definitely-not-here", "--no-output"])
    assert excinfo.value.code == 2


def test_list_reports_loaded_content(tmp_path: Path, capsys) -> None:
    pack = _make_pack(tmp_path / "pack")
    code, out, _ = _run(["--list", "--content", str(pack), "--no-builtin", "--no-output"], capsys)
    assert code == 0
    assert "槽位:" in out and "主角: 1 条" in out


def test_default_content_and_output_dirs_are_picked_up(tmp_path: Path, capsys, monkeypatch) -> None:
    """默认行为：cwd 下的 ./content 与 ./output 存在就自动并入。"""
    monkeypatch.chdir(tmp_path)
    _make_pack(tmp_path / "content" / "user")
    lists = tmp_path / "output"
    lists.mkdir()
    (lists / "收尾.txt").write_text("7. 我自己的收尾\n", encoding="utf-8")

    code, out, err = _run(["--list", "--no-builtin"], capsys)
    assert code == 0
    assert "收尾: 2 条" in out  # 用户包的 1 条 + output 的 1 条


def test_no_output_ignores_paixu_output_dir(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    _make_pack(tmp_path / "content" / "user")
    lists = tmp_path / "output"
    lists.mkdir()
    (lists / "收尾.txt").write_text("我自己的收尾\n", encoding="utf-8")

    code, out, _ = _run(["--list", "--no-builtin", "--no-output"], capsys)
    assert code == 0
    assert "收尾: 1 条" in out


def test_tag_without_match_exits_1(tmp_path: Path, capsys) -> None:
    pack = _make_pack(tmp_path / "pack")
    code, _, err = _run(
        ["--tag", "nope", "--content", str(pack), "--no-builtin", "--no-output"], capsys
    )
    assert code == 1
    assert "nope" in err


def test_unique_warns_when_space_is_exhausted(tmp_path: Path, capsys) -> None:
    pack = _make_pack(tmp_path / "pack")
    code, out, err = _run(
        ["-n", "5", "--unique", "--content", str(pack), "--no-builtin", "--no-output"], capsys
    )
    assert code == 0
    assert len(out.splitlines()) == 1  # 只有一个组合，给不出 5 条
    assert "组合空间不足" in err


def test_quiet_suppresses_warnings(tmp_path: Path, capsys) -> None:
    pack = _make_pack(tmp_path / "pack")
    code, _, err = _run(
        ["-n", "5", "--unique", "--quiet", "--content", str(pack), "--no-builtin", "--no-output"], capsys
    )
    assert code == 0
    assert err == ""
