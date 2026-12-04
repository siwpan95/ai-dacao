"""TextCNN 后端（v1.15）：字符卷积分类器，纯 numpy。

**测什么、为什么**：CNN 最容易出「形状对但学不动」的错 —— 池化索引错位、
embedding 梯度没累加，训练 loss 照降、准确率不动。这里用可分玩具数据钉住
「能学会」，再钉模型存取与 CLI 三件套（train/predict/select）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

np = pytest.importorskip("numpy", reason="TextCNN 需要 numpy")

from paixu.textgen import textcnn  # noqa: E402
from paixu.textgen.cli import main  # noqa: E402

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
            handle.write(
                json.dumps({"text": text, "label": ["human", "machine"][label], "group": group}, ensure_ascii=False)
                + "\n"
            )
    return root


def test_fit_learns_separable_data() -> None:
    model = textcnn.fit(HUMAN * 4 + MACHINE * 4, [0] * 16 + [1] * 16, 2, epochs=8, seed=0)
    assert textcnn.predict(model, "春江潮水连海平")[0] == 0
    assert textcnn.predict(model, "结果甲方又改了一版")[0] == 1


def test_save_load_roundtrip(tmp_path: Path) -> None:
    model = textcnn.fit(HUMAN * 4 + MACHINE * 4, [0] * 16 + [1] * 16, 2, epochs=6, seed=1)
    path = textcnn.save(model, tmp_path / "m.json")
    loaded = textcnn.load(path)
    sample = "结果甲方又改了一版"
    assert textcnn.predict(loaded, sample)[0] == textcnn.predict(model, sample)[0]
    assert np.allclose(textcnn.predict_proba(loaded, sample), textcnn.predict_proba(model, sample))
    assert textcnn.predict_proba(loaded, "春江潮水连海平").shape == (2,)


def test_cli_train_textcnn_and_predict(tmp_path: Path, capsys) -> None:
    dataset = _dataset(tmp_path / "ds")
    model = tmp_path / "m" / "tcnn.json"
    assert main(["--train", str(dataset), "--model-out", str(model), "--train-backend", "textcnn", "--train-epochs", "3"]) == 0
    card = json.loads((tmp_path / "m" / "tcnn-card.json").read_text("utf-8"))
    assert card["backend"] == "paixu/textcnn"
    assert card["cv_macro_f1"] is not None
    capsys.readouterr()
    target = tmp_path / "in.txt"
    target.write_text("春江潮水连海平\n结果产品经理又加两个字\n", encoding="utf-8")
    assert main(["--predict", str(target), "--model", str(model)]) == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert {row["label"] for row in rows} == {"human", "machine"}


def test_cli_select_with_textcnn(tmp_path: Path, capsys) -> None:
    dataset = _dataset(tmp_path / "ds")
    model = tmp_path / "m" / "tcnn.json"
    main(["--train", str(dataset), "--model-out", str(model), "--train-backend", "textcnn", "--train-epochs", "3"])
    capsys.readouterr()
    assert main(["--select", str(dataset), "--model", str(model), "--select-n", "2"]) == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert len(rows) == 2 and rows[0]["uncertainty"] >= rows[-1]["uncertainty"]
