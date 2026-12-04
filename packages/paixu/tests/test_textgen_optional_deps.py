"""可选依赖纪律：没有 PyYAML，``paixu`` 排序照旧可用。

**测什么、为什么**：这是打包层面的老坑 —— 核心功能被一个可选依赖绑死，
用户只想排个名单却撞 ``ModuleNotFoundError: yaml``。所以立三条判据：
``import paixu`` 不连带导入 textgen；没有 PyYAML 时排序正常；
真要用 textgen 时给的是「装什么」而不是一句 traceback。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _run(code: str, *, extra_path: Path | None = None) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    if extra_path is not None:
        env["PYTHONPATH"] = str(extra_path)  # 优先级高于 site-packages
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _block_yaml(tmp_path: Path) -> Path:
    (tmp_path / "yaml.py").write_text(
        "raise ImportError('blocked by test')\n", encoding="utf-8"
    )
    return tmp_path


def test_import_paixu_does_not_pull_textgen() -> None:
    result = _run("import sys, paixu; print('paixu.textgen' in sys.modules)")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False"


def test_sorting_works_without_pyyaml(tmp_path: Path) -> None:
    result = _run(
        "from paixu import sort_lines; print('|'.join(sort_lines(['2. 李四', '1. 张三'])))",
        extra_path=_block_yaml(tmp_path),
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "2. 李四|1. 张三"  # li 在 zhang 前


def test_textgen_without_pyyaml_tells_you_what_to_install(tmp_path: Path) -> None:
    result = _run(
        "from paixu.textgen.cli import main\nraise SystemExit(main(['--no-output']))",
        extra_path=_block_yaml(tmp_path),
    )
    assert result.returncode == 1
    assert "paixu[textgen]" in result.stderr
    assert "Traceback" not in result.stderr


def test_text_list_lexicon_needs_no_yaml(tmp_path: Path) -> None:
    """纯文本词库这条路完全不碰 YAML —— 没装 PyYAML 也能用。"""
    lists = tmp_path / "lists"
    lists.mkdir()
    (lists / "收尾.txt").write_text("真香\n", encoding="utf-8")
    code = (
        "from pathlib import Path\n"
        "from paixu.textgen.loader import load_text_dir\n"
        f"pack = load_text_dir(Path({str(lists)!r}))\n"
        "print(pack.slots['收尾'].entries[0].text)\n"
    )
    result = _run(code, extra_path=_block_yaml(tmp_path))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "真香"


def test_json_pack_needs_no_yaml(tmp_path: Path) -> None:
    """整包用 JSON 是不装 PyYAML 的那条备选路线（pack.json + *.json）。"""
    pack = tmp_path / "pack"
    (pack / "lexicons").mkdir(parents=True)
    (pack / "templates").mkdir()
    (pack / "pack.json").write_text(
        '{"id": "jsonpack", "version": "1.0.0", "schema": 1}', encoding="utf-8"
    )
    (pack / "lexicons" / "c.json").write_text(
        '{"slot": "主角", "entries": [{"text": "打工人", "weight": 2}]}', encoding="utf-8"
    )
    (pack / "templates" / "t.json").write_text(
        '{"templates": [{"id": "t1", "text": "{主角}在场"}]}', encoding="utf-8"
    )
    code = (
        "from pathlib import Path\n"
        "from paixu.textgen import Renderer, load_content, validate\n"
        f"pack = load_content([Path({str(pack)!r})], builtin=False)\n"
        "validate(pack)\n"
        "print(Renderer(pack, seed=1).render())\n"
    )
    result = _run(code, extra_path=_block_yaml(tmp_path))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "打工人在场"
