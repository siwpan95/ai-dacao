"""write 资产扫描（v1.9）：模板包 / 零件库 / 润色包 → 机器可读产物。

**测什么、为什么**：零件卡是 Markdown 两列表，解析错一个字段不会报错，
只会让下游拿到半张卡。所以这里钉：卡片边界、尾竖线、硬门缺失、
以及润色包阈值到 style profile 的映射（映射错了，自检就评错东西）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from paixu.textgen import write_assets
from paixu.textgen.cli import main

yaml = pytest.importorskip("yaml", reason="profile 输出是 YAML")


def _tree(root: Path) -> Path:
    (root / "零件库").mkdir(parents=True)
    (root / "通用模板包").mkdir()
    polish = root / "某书" / "润色包"
    polish.mkdir(parents=True)
    (root / "零件库" / "02-制度型零件.md").write_text(
        "# 制度族\n\n"
        "## `WB-INST-0001` 记录即存在\n\n"
        "| 字段 | 填写 |\n|---|---|\n"
        "| 零件名 | 记录即存在 |\n"
        "| 抽象层 | **L2** |\n"
        "| 一句话定义 | 记录决定存在 |\n"
        "| 压力机制 | 不在册即办不了事 |\n"
        "| 行程激活差异 | 补录 / 划名 |\n"
        "| 可咬合零件 | `WB-INST-0002`、`WB-MECH-0004` |\n"
        "| rule | REQ: 位 ≤ 1 |\n"
        "\n---\n\n"
        "## `WB-INST-0003` 残缺卡\n\n"
        "| 字段 | 填写 |\n|---|---|\n"
        "| 零件名 | 残缺卡 |\n"
        "| 压力机制 |  |\n",
        encoding="utf-8",
    )
    (root / "通用模板包" / "05-文风卡与章节规范模板.md").write_text("# 05 · 文风卡\n\n平均句长 14 ~ 20 字。", encoding="utf-8")
    (root / "通用模板包" / "01-立项定位模板.md").write_text("# 01 · 立项\n\n内容", encoding="utf-8")
    (polish / "config.base.json").write_text(
        json.dumps(
            {
                "style": {"avg_sentence": 16, "long_ratio": 15},
                "quality": {"short8_min": 8.0, "semicolon_max": 65.0, "cv_min": 0.4},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return root


def test_parse_parts_fields_and_gates(tmp_path: Path) -> None:
    root = _tree(tmp_path / "write")
    result = write_assets.parse_parts(root / "零件库")
    assert len(result["records"]) == 2
    first = result["records"][0]
    assert first["id"] == "WB-INST-0001" and first["type"] == "制度"
    assert first["layer"] == "L2"                      # 去掉了 ** 与尾竖线
    assert first["one_liner"] == "记录决定存在"
    assert first["fits"] == ["WB-INST-0002", "WB-MECH-0004"]
    assert first["complete"] is True
    assert result["records"][1]["complete"] is False
    assert result["missing"] == [{"id": "WB-INST-0003", "missing": ["压力机制", "行程激活差异"]}]


def test_scan_templates_classifies_kinds(tmp_path: Path) -> None:
    root = _tree(tmp_path / "write")
    result = write_assets.scan_templates(root / "通用模板包")
    kinds = {item["file"]: item["kind"] for item in result["items"]}
    assert kinds["05-文风卡与章节规范模板.md"] == "文风卡"
    assert kinds["01-立项定位模板.md"] == "其他"
    assert result["count"] == 2


def test_polish_profile_mapping(tmp_path: Path) -> None:
    root = _tree(tmp_path / "write")
    config = next(root.rglob("config.base.json"))
    profile = write_assets.polish_to_profile(config)
    assert profile["constraints"]["avg_chars"] == {"min": 16.0}
    assert profile["constraints"]["long_share_25"]["min"] == 0.15
    assert profile["constraints"]["short_share_8"]["min"] == 0.08
    assert profile["constraints"]["semicolon_per_1000"] == {"max": 65.0}
    assert profile["constraints"]["cv"] == {"min": 0.4}


def test_write_assets_outputs(tmp_path: Path) -> None:
    root = _tree(tmp_path / "write")
    out = tmp_path / "assets"
    report = write_assets.write_assets(root, out)
    assert (out / "parts.jsonl").exists() and (out / "style-profile.yaml").exists()
    manifest = json.loads((out / "manifest.json").read_text("utf-8"))
    assert manifest["parts"] == 2 and manifest["polish"] == 1
    assert len((out / "parts.jsonl").read_text("utf-8").strip().splitlines()) == 2
    assert report["out"] == str(out)


def test_cli_write_scan_reports(tmp_path: Path, capsys) -> None:
    root = _tree(tmp_path / "write")
    assert main(["--write-scan", str(root)]) == 0
    out = capsys.readouterr().out
    assert "零件库: 2 张卡" in out and "模板包: 2 份" in out


def test_cli_write_out_requires_scan(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--write-out", str(tmp_path)])
    assert excinfo.value.code == 2


def test_cli_write_scan_rejects_missing_root(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--write-scan", str(tmp_path / "nope")])
    assert excinfo.value.code == 2
