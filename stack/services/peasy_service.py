"""peasy-ai 服务：分类后端状态与推理。"""
from __future__ import annotations

from cordis import Service
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packages" / "peasy-ai" / "src"))


class PeasyService(Service):
    def __init__(self, ctx, config=None):
        super().__init__(ctx, "peasy")

    def status(self) -> dict:
        try:
            from easy_ai.ai.neural import NeuralIntentClassifier

            return {"available": True, "backend": NeuralIntentClassifier.__name__}
        except Exception as exc:  # noqa: BLE001
            return {"available": False, "error": str(exc)[:160]}

    def predict(self, text: str, model_path: str) -> dict:
        from paixu.textgen.train import predict_texts

        return predict_texts(__import__("pathlib").Path(model_path), [text])[0]
