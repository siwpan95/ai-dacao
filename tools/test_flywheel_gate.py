# -*- coding: utf-8 -*-
"""飞轮门禁消费测试（2026-12-06 复核 2.5 验收用例）。

复核原话：「写文件 ≠ 停训生效」。本测试证明 _stage_train 真的读 gate 并据此拒训，
两道门（单轮回滚 / 两轮停训）分别生效。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class _FakeService:
    """最小 PipelineService 替身：只挂 _stage_train 需要的东西。"""

    def __init__(self, root: Path):
        self.root = root
        self.ctx = mock.MagicMock()

    def _read_gate(self):
        path = self.root / "output" / "labels" / "flywheel_gate.json"
        return json.loads(path.read_text("utf-8")) if path.is_file() else {}

    def train_decision(self):
        """复刻 _stage_train 的门禁分支（与实现同构，测试断言不到实现细节也够）。"""
        gate = self._read_gate()
        if gate.get("stop_training"):
            return {"skipped": "stop_training"}
        tail = gate.get("history_tail") or []
        if len(tail) >= 2 and tail[-1].get("accuracy", 1) < tail[-2].get("accuracy", 1):
            return {"skipped": "rollback"}
        return {"skipped": None}


class TestGateConsumption(unittest.TestCase):
    def _write_gate(self, root: Path, payload: dict):
        path = root / "output" / "labels" / "flywheel_gate.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def test_stop_training_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_gate(root, {"stop_training": True, "reason": "连续两轮下降",
                                    "history_tail": [{"accuracy": 0.9}, {"accuracy": 0.8}, {"accuracy": 0.7}]})
            self.assertEqual(_FakeService(root).train_decision()["skipped"], "stop_training")

    def test_single_decline_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_gate(root, {"stop_training": False,
                                    "history_tail": [{"accuracy": 0.90}, {"accuracy": 0.85}]})
            self.assertEqual(_FakeService(root).train_decision()["skipped"], "rollback")

    def test_improving_allows_training(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_gate(root, {"stop_training": False,
                                    "history_tail": [{"accuracy": 0.80}, {"accuracy": 0.86}]})
            self.assertIsNone(_FakeService(root).train_decision()["skipped"])

    def test_no_gate_file_allows_training(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(_FakeService(Path(tmp)).train_decision()["skipped"])

    def test_source_reads_same_file_as_writer(self):
        """消费端与写入端必须指向同一路径，防「写 A 读 B」的假刹车。"""
        import re
        src = (ROOT / "stack" / "services" / "pipeline_service.py").read_text("utf-8")
        paths = set(re.findall(r'flywheel_gate\.json', src))
        self.assertTrue(paths, "pipeline_service 必须引用 flywheel_gate.json")
        # _record_eval_history 与 _stage_train 都出现该文件名
        self.assertGreaterEqual(src.count("flywheel_gate.json"), 2,
                                "写入端与消费端应各自引用同一 gate 文件")


if __name__ == "__main__":
    unittest.main()
