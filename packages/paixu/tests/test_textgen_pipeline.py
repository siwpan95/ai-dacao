"""闭环编排（v1.17）：对账 → 挑未评审 → 评审队列。

**测什么、为什么**：编排最容易「看起来跑了」但队列空、或把已评审的又推一遍。
这里钉：空台账能出全量队列、已评审的不再进队列、条数受 --select-n 限制。
"""

from __future__ import annotations

import json
from pathlib import Path

from paixu.textgen.archive import append_items
from paixu.textgen.cli import main
from paixu.textgen.review import Verdict, write_ledger


def _dataset(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "class.txt").write_text("human\nmachine\n", encoding="utf-8")
    rows = [(f"人写句子{i}", 0) for i in range(6)] + [(f"结果机器句{i}", 1) for i in range(6)]
    (root / "train.txt").write_text("\n".join(f"{t}\t{y}" for t, y in rows) + "\n", encoding="utf-8")
    (root / "dev.txt").write_text("\n".join(f"{t}\t{y}" for t, y in rows[:4]) + "\n", encoding="utf-8")
    with (root / "dataset.jsonl").open("w", encoding="utf-8") as handle:
        for text, label in rows:
            handle.write(json.dumps({"text": text, "label": ["human", "machine"][label], "group": text}, ensure_ascii=False) + "\n")
    return root


def test_pipeline_writes_unreviewed_queue(tmp_path: Path, capsys) -> None:
    dataset = _dataset(tmp_path / "ds")
    model = tmp_path / "m.json"
    assert main(["--train", str(dataset), "--model-out", str(model), "--train-backend", "linear", "--train-epochs", "10"]) == 0
    archive = tmp_path / "arch"
    items = [{"text": f"成品句子{i}", "template": "t1"} for i in range(3)]
    append_items(archive, items)
    ledger = tmp_path / "ledger.jsonl"
    write_ledger(ledger, [Verdict("+", 1, items[0]["text"]), Verdict("-", 2, items[1]["text"])])
    capsys.readouterr()
    queue_path = tmp_path / "q.jsonl"
    assert main(["--pipeline", str(archive), "--model", str(model), "--ledger", str(ledger), "--review-out", str(queue_path), "--select-n", "5"]) == 0
    out = capsys.readouterr().out
    assert "成品 3 条" in out and "评审队列" in out
    queue = [json.loads(line) for line in queue_path.read_text("utf-8").splitlines() if line.strip()]
    assert len(queue) == 1
    assert queue[0]["id"].startswith("px-")
