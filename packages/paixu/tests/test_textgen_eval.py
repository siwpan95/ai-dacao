"""对比集自检（v1.7）：纯标准库的线性基线 + 分组交叉验证。

**测什么、为什么**：回归指标最怕两件事——不可复现、被单次切分骗。
所以这里钉：同 seed 结果一致；分组折不让同一组跨折；诊断能说出「靠哪些 2-gram 认出来的」；
CLI 能读 `dataset.jsonl` 并给出每折分数。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from paixu.textgen import eval as ev
from paixu.textgen.cli import main

HUMAN = ["春江潮水连海平", "海上明月共潮生", "江畔何人初见月", "江月何年初照人"]
MACHINE = ["结果甲方又改了一版", "结果产品经理又加两个字", "结果老板说这叫赋能", "结果库里没这个词"]


def _dataset(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    rows = []
    for index, text in enumerate(HUMAN):
        rows.append({"text": text, "label": "human", "group": f"file-{index}"})
    for index, text in enumerate(MACHINE):
        rows.append({"text": text, "label": "machine", "group": f"template-{index}"})
    with (root / "dataset.jsonl").open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return root


def test_train_and_predict_separable_toy() -> None:
    rows = [("春江潮水连海平", 0)] * 5 + [("结果甲方又改了一版", 1)] * 5
    model = ev.train(rows, epochs=40, seed=0)
    assert ev.predict(model, "海上明月共潮生")[0] == 0
    assert ev.predict(model, "结果产品经理又加两个字")[0] == 1


def test_group_folds_never_split_a_group(tmp_path: Path) -> None:
    root = _dataset(tmp_path / "ds")
    records = ev.load_records(root)
    folds = ev.group_folds(records, folds=2, seed=0)
    seen = {}
    for number, indices in enumerate(folds):
        for index in indices:
            seen.setdefault(records[index]["group"], set()).add(number)
    assert all(len(numbers) == 1 for numbers in seen.values())
    assert sum(len(indices) for indices in folds) == len(records)


def test_same_seed_is_reproducible(tmp_path: Path) -> None:
    root = _dataset(tmp_path / "ds")
    first = ev.evaluate(root, epochs=20, seed=7, folds=2)
    second = ev.evaluate(root, epochs=20, seed=7, folds=2)
    assert first["accuracy"] == second["accuracy"]
    assert first["per_fold"] == second["per_fold"]


def test_evaluate_reports_folds_and_explanations(tmp_path: Path) -> None:
    root = _dataset(tmp_path / "ds")
    report = ev.evaluate(root, epochs=30, seed=0, folds=2)
    assert report["accuracy"] == 1.0
    assert len(report["per_fold"]) == 2
    assert report["by_length"]
    assert any(gram in report["top_machine"] for gram in ("结果", "甲方", "又改"))


def test_evaluate_rejects_non_binary(tmp_path: Path) -> None:
    root = tmp_path / "ds"
    root.mkdir()
    rows = [{"text": "甲", "label": label, "group": label} for label in ("a", "b", "c")]
    with (root / "dataset.jsonl").open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with pytest.raises(ValueError):
        ev.evaluate(root)


def test_evaluate_rejects_missing_dataset(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        ev.evaluate(tmp_path)


def test_cli_eval_prints_report(tmp_path: Path, capsys) -> None:
    root = _dataset(tmp_path / "ds")
    assert main(["--eval-contrast", str(root), "--eval-epochs", "20", "--eval-folds", "2"]) == 0
    out = capsys.readouterr().out
    assert "对比集自检" in out and "交叉验证准确率" in out


def test_cli_eval_json(tmp_path: Path, capsys) -> None:
    root = _dataset(tmp_path / "ds")
    assert main(["--eval-contrast", str(root), "--format", "json", "--eval-epochs", "10"]) == 0
    payload = capsys.readouterr().out
    assert '"accuracy"' in payload and '"ok": true' in payload


def test_cli_rejects_missing_directory(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--eval-contrast", str(tmp_path / "nope")])
    assert excinfo.value.code == 2


def test_cli_rejects_epochs_without_mode() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--eval-epochs", "5"])
    assert excinfo.value.code == 2


def test_cli_rejects_folds_without_mode() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--eval-folds", "3"])
    assert excinfo.value.code == 2
