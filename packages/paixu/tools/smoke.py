#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""paixu 冒烟测试：一条命令跑完「生成 → 数据 → 训练 → 推理 → 挑样 → 回填 → 指纹 → 评审」。

只走 CLI，不 import 内部函数 —— 冒烟要验的是用户看得见的那层。
退出码非 0 即失败；每步打印 PASS。

    python tools/smoke.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="paixu-smoke-"))
PY = sys.executable


def run(*args: str) -> str:
    result = subprocess.run(
        [PY, "-m", "paixu.textgen", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise AssertionError(f"命令失败: {' '.join(args)}\n{result.stderr[-800:]}")
    return result.stdout


def check(name: str, condition: bool, detail: str = "") -> None:
    if not condition:
        raise AssertionError(f"{name} 失败 {detail}")
    print(f"PASS {name}")


def main() -> int:
    sample = TMP / "sample.txt"
    out = run("-n", "30", "--seed", "1", "--unique")
    sample.write_text(out, encoding="utf-8")
    check("generate", len(out.splitlines()) == 30)

    dataset = TMP / "ds"
    run("-n", "60", "--seed", "2", "--unique", "--export-dataset", str(dataset))
    check("export-dataset", (dataset / "class.txt").is_file() and (dataset / "train.txt").is_file())

    model = TMP / "m.json"
    run("--train", str(dataset), "--model-out", str(model), "--train-backend", "textcnn", "--train-epochs", "4")
    card = json.loads((TMP / "m-card.json").read_text("utf-8"))
    check("train-textcnn", card["backend"] == "paixu/textcnn" and card["cv_accuracy"] is not None)

    predicted = [json.loads(line) for line in run("--predict", str(sample), "--model", str(model)).splitlines() if line]
    check("predict", len(predicted) == 30 and {"text", "label", "confidence"} <= set(predicted[0]))

    selected = [json.loads(line) for line in run("--select", str(dataset), "--model", str(model), "--select-n", "5").splitlines() if line]
    check("select", len(selected) == 5 and selected[0]["uncertainty"] >= selected[-1]["uncertainty"])

    labels = TMP / "labels.jsonl"
    labels.write_text(json.dumps({"text": predicted[0]["text"], "label": "human"}, ensure_ascii=False) + "\n", encoding="utf-8")
    before = len((dataset / "train.txt").read_text("utf-8").splitlines())
    run("--absorb", str(dataset), "--labels", str(labels))
    after = len((dataset / "train.txt").read_text("utf-8").splitlines())
    check("absorb", after == before + 1)

    fps = TMP / "fps"
    run("--fingerprint-build", "smoke", "--fingerprint-from", str(sample), "--fingerprint-dir", str(fps))
    compared = run("--fingerprint-compare", str(sample), "--fingerprint", "smoke", "--fingerprint-dir", str(fps))
    check("fingerprint", "加权距离" in compared and (fps / "smoke.yaml").is_file())

    sel = TMP / "sel.txt"
    run("--select-style", str(sample), "--fingerprint", "smoke", "--fingerprint-dir", str(fps), "-n", "10", "--select-out", str(sel))
    check("select-style", len(sel.read_text("utf-8").splitlines()) == 10)

    archive = TMP / "arch"
    run("-n", "8", "--seed", "3", "--archive", str(archive))
    review = TMP / "review.md"
    run("-n", "4", "--seed", "4", "--review", str(review))
    text = review.read_text("utf-8")
    review.write_text(text.replace("[ ] 1.", "[+] 1.", 1).replace("[ ] 2.", "[-] 2.", 1), encoding="utf-8")
    ledger = TMP / "ledger.jsonl"
    run("--apply", str(review), "--ledger", str(ledger), "--weights", str(TMP / "weights.yaml"))
    status = run("--review-status", str(archive), "--ledger", str(ledger))
    check("review-ledger", "已评审" in status and ledger.is_file())

    queue = TMP / "queue.jsonl"
    run("--pipeline", str(archive), "--model", str(model), "--ledger", str(ledger), "--review-out", str(queue), "--select-n", "3")
    check("pipeline", queue.is_file() and len(queue.read_text("utf-8").splitlines()) <= 3)

    print(f"\nSMOKE OK · {TMP}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
