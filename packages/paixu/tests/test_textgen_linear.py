"""零依赖后端（v1.14）：字符 2-gram + 逻辑回归。

**测什么、为什么**：linear 是后端抽象的试金石 —— 它必须在不装 easy_ai/numpy 的机器上
跑通 train/predict/select，且与 MLP 共用同一套模型卡字段。这里钉三件事：
训练能分开玩具数据、CLI 能选后端、模型卡有分类报告。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from paixu.textgen import linear
from paixu.textgen.cli import main

HUMAN = ["春江潮水连海平", "海上明月共潮生", "江畔何人初见月", "江月何年初照人"]
MACHINE = ["结果甲方又改了一版", "结果产品经理又加两个字", "结果老板说这叫赋能", "结果库里没这个词"]


def _dataset(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "class.txt").write_text("human\nmachine\n", encoding="utf-8")
    rows = [(text + "。", 0, f"file-{i}") for i, text in enumerate(HUMAN * 4)]
    rows += [(text + "！", 1, f"template-{i}") for i, text in enumerate(MACHINE * 4)]
    (root / "train.txt").write_text(
        "\n".join(f"{text}\t{label}" for text, label, _group in rows[:28]) + "\n", encoding="utf-8"
    )
    (root / "dev.txt").write_text(
        "\n".join(f"{text}\t{label}" for text, label, _group in rows[28:32]) + "\n", encoding="utf-8"
    )
    with (root / "dataset.jsonl").open("w", encoding="utf-8") as handle:
        for text, label, group in rows:
            handle.write(json.dumps({"text": text, "label": ["human", "machine"][label], "group": group}, ensure_ascii=False) + "\n")
    return root


def test_fit_separates_toy_data() -> None:
    model = linear.fit(HUMAN * 3 + MACHINE * 3, [0] * 12 + [1] * 12, epochs=40, seed=0)
    assert linear.predict(model, "春江潮水连海平")[0] == 0
    assert linear.predict(model, "结果甲方又改了一版")[0] == 1


def test_fit_requires_two_classes() -> None:
    with pytest.raises(ValueError):
        linear.fit(["只有一类"], [0], epochs=1)


def test_save_load_roundtrip(tmp_path: Path) -> None:
    model = linear.fit(HUMAN * 3 + MACHINE * 3, [0] * 12 + [1] * 12, epochs=30, seed=1)
    path = linear.save(model, tmp_path / "m.json", ["human", "machine"])
    loaded = linear.load(path)
    assert linear.predict(loaded, "结果老板说这叫赋能")[0] == 1


def test_cli_train_linear_and_predict(tmp_path: Path, capsys) -> None:
    dataset = _dataset(tmp_path / "ds")
    model = tmp_path / "m" / "lin.json"
    assert main(["--train", str(dataset), "--model-out", str(model), "--train-backend", "linear", "--train-epochs", "30"]) == 0
    card = json.loads((tmp_path / "m" / "lin-card.json").read_text("utf-8"))
    assert card["backend"] == "paixu/linear"
    assert card["cv_macro_f1"] is not None
    capsys.readouterr()
    target = tmp_path / "in.txt"
    target.write_text("春江潮水连海平\n结果产品经理又加两个字\n", encoding="utf-8")
    assert main(["--predict", str(target), "--model", str(model)]) == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert {row["label"] for row in rows} == {"human", "machine"}


def test_cli_select_with_linear(tmp_path: Path, capsys) -> None:
    dataset = _dataset(tmp_path / "ds")
    model = tmp_path / "m" / "lin.json"
    main(["--train", str(dataset), "--model-out", str(model), "--train-backend", "linear", "--train-epochs", "30"])
    capsys.readouterr()
    assert main(["--select", str(dataset), "--model", str(model), "--select-n", "2"]) == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert len(rows) == 2 and rows[0]["uncertainty"] >= rows[-1]["uncertainty"]


def test_cli_rejects_backend_without_train() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--train-backend", "linear"])
    assert excinfo.value.code == 2


def test_multiclass_ovr() -> None:
    texts = ["甲甲甲", "乙乙乙", "丙丙丙"] * 4
    labels = [0, 1, 2] * 4
    model = linear.fit_multiclass(texts, labels, 3, epochs=40, seed=0)
    assert linear.predict_multiclass(model, "甲甲甲")[0] == 0
    assert linear.predict_multiclass(model, "丙丙丙")[0] == 2
