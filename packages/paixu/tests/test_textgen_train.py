"""训练 / 推理 / 主动挑选（v1.11）：把环的模型段接上。

**测什么、为什么**：这段最容易「看起来跑通但全是假的」——
模型没训练（numpy 缺失）、输出混进日志、挑选排序反了。
所以这里钉：模型卡有 CV 指标、predict 输出是纯 jsonl、select 按不确定性降序。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from paixu.textgen import train
from paixu.textgen.cli import main

pytest.importorskip("easy_ai", reason="训练走 peasy-ai，未安装则跳过")
pytest.importorskip("numpy", reason="peasy-ai 的 MLP 需要 numpy")

HUMAN = ["春江潮水连海平", "海上明月共潮生", "江畔何人初见月", "江月何年初照人"]
MACHINE = ["结果甲方又改了一版", "结果产品经理又加两个字", "结果老板说这叫赋能", "结果库里没这个词"]


def _dataset(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    classes = ["human", "machine"]
    (root / "class.txt").write_text("\n".join(classes) + "\n", encoding="utf-8")
    rows = []
    for index, text in enumerate(HUMAN * 4):
        rows.append((text + ("。" if index % 2 else ""), 0, f"file-{index % 4}"))
    for index, text in enumerate(MACHINE * 4):
        rows.append((text + ("。" if index % 2 else ""), 1, f"template-{index % 4}"))
    train_rows = rows[:28]
    dev_rows = rows[28:32]
    for name, subset in (("train", train_rows), ("dev", dev_rows), ("test", dev_rows)):
        (root / f"{name}.txt").write_text(
            "\n".join(f"{text}\t{label}" for text, label, _group in subset) + "\n", encoding="utf-8"
        )
    with (root / "dataset.jsonl").open("w", encoding="utf-8") as handle:
        for text, label, group in rows:
            handle.write(json.dumps({"text": text, "label": classes[label], "group": group}, ensure_ascii=False) + "\n")
    return root


def test_read_texts_supports_txt_jsonl_and_dir(tmp_path: Path) -> None:
    txt = tmp_path / "a.txt"
    txt.write_text("第一句\n第二句\n", encoding="utf-8")
    assert train.read_texts(txt) == ["第一句", "第二句"]
    js = tmp_path / "a.jsonl"
    js.write_text(json.dumps({"text": "甲"}, ensure_ascii=False) + "\n", encoding="utf-8")
    assert train.read_texts(js) == ["甲"]
    dataset = _dataset(tmp_path / "ds")
    assert len(train.read_texts(dataset)) == 32


def test_train_writes_model_and_card(tmp_path: Path, capsys) -> None:
    dataset = _dataset(tmp_path / "ds")
    model = tmp_path / "m" / "contrast.json"
    assert main(["--train", str(dataset), "--model-out", str(model), "--train-epochs", "20"]) == 0
    assert model.exists() and (tmp_path / "m" / "contrast_weights.json").exists()
    card = json.loads((tmp_path / "m" / "contrast-card.json").read_text("utf-8"))
    assert card["labels"] == ["human", "machine"]
    assert card["cv_accuracy"] is not None and 0.0 <= card["cv_accuracy"] <= 1.0
    assert "5 折分组 CV" in capsys.readouterr().out


def test_predict_outputs_clean_jsonl(tmp_path: Path, capsys) -> None:
    dataset = _dataset(tmp_path / "ds")
    model = tmp_path / "m" / "contrast.json"
    main(["--train", str(dataset), "--model-out", str(model), "--train-epochs", "20"])
    capsys.readouterr()
    target = tmp_path / "in.txt"
    target.write_text("春江潮水连海平\n结果甲方又改了一版\n", encoding="utf-8")
    assert main(["--predict", str(target), "--model", str(model)]) == 0
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    rows = [json.loads(line) for line in lines]
    assert len(rows) == 2
    assert all({"text", "label", "confidence"} <= set(row) for row in rows)


def test_select_sorted_by_uncertainty(tmp_path: Path, capsys) -> None:
    dataset = _dataset(tmp_path / "ds")
    model = tmp_path / "m" / "contrast.json"
    main(["--train", str(dataset), "--model-out", str(model), "--train-epochs", "20"])
    capsys.readouterr()
    assert main(["--select", str(dataset), "--model", str(model), "--select-n", "3"]) == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert len(rows) == 3
    assert rows[0]["uncertainty"] >= rows[-1]["uncertainty"]


def test_cli_train_requires_model_out() -> None:
    assert main(["--train", "whatever"]) == 2


def test_cli_predict_requires_model(tmp_path: Path) -> None:
    assert main(["--predict", str(tmp_path)]) == 2


def test_cli_rejects_two_train_modes(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--train", str(tmp_path), "--predict", str(tmp_path)])
    assert excinfo.value.code == 2


def test_absorb_adds_label_and_skips_duplicates(tmp_path: Path) -> None:
    dataset = _dataset(tmp_path / "ds")
    existing_text = json.loads((dataset / "dataset.jsonl").read_text("utf-8").splitlines()[0])["text"]
    labels = tmp_path / "labels.jsonl"
    labels.write_text(
        "\n".join(
            [
                json.dumps({"text": "人工审过的新句子", "label": "human"}, ensure_ascii=False),
                json.dumps({"text": existing_text, "label": "human"}, ensure_ascii=False),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    before = (dataset / "train.txt").read_text("utf-8").count(existing_text + "	")
    assert main(["--absorb", str(dataset), "--labels", str(labels)]) == 0
    classes = (dataset / "class.txt").read_text("utf-8").split()
    assert "human" in classes
    train_lines = (dataset / "train.txt").read_text("utf-8").splitlines()
    assert any("人工审过的新句子" in line for line in train_lines)
    after = (dataset / "train.txt").read_text("utf-8").count(existing_text + "\t")
    assert after == before


def test_card_has_classification_report(tmp_path: Path) -> None:
    dataset = _dataset(tmp_path / "ds")
    model = tmp_path / "m" / "contrast.json"
    assert main(["--train", str(dataset), "--model-out", str(model), "--train-epochs", "20"]) == 0
    card = json.loads((tmp_path / "m" / "contrast-card.json").read_text("utf-8"))
    assert card["cv_macro_f1"] is not None
    assert set(card["per_class"]) == {"human", "machine"}
    assert card["data_fingerprint"].startswith("ds-")
    for label, row in card["confusion"].items():
        assert set(row) == {"human", "machine"}


def test_promotion_rejects_worse_cv(tmp_path: Path) -> None:
    model = tmp_path / "m.json"
    model.write_text("{}", encoding="utf-8")
    first = {"cv_accuracy": 0.9, "model": str(model)}
    assert train._promote(model, first)["promoted"] is True
    assert (tmp_path / "latest-card.json").exists()
    second = {"cv_accuracy": 0.7, "model": str(model)}
    assert train._promote(model, second)["promoted"] is False
    assert json.loads((tmp_path / "latest-card.json").read_text("utf-8"))["cv_accuracy"] == 0.9
