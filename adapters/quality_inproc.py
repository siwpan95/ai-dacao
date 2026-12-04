"""进程内质量适配器：包 `easy_ai.quality.QualityService`。

为什么还要包一层：让 peasy_service 与 pipeline 只依赖 `QualityPort`，
不直接 import `easy_ai.quality`。这样「换 transport」是改一个工厂函数，
而不是改调用点——后者才是耦合真正藏身的地方。
"""
from __future__ import annotations

from typing import Any, Dict, Mapping, Optional, Sequence


class InProcQuality:
    transport = "in_process"

    def __init__(self, model_dir: str) -> None:
        from easy_ai.quality import QualityService

        self.model_dir = str(model_dir)
        self._service = QualityService(model_dir=self.model_dir)

    @property
    def available(self) -> bool:
        return bool(self._service.available)

    def classify(self, text: str, model: Optional[str] = None) -> Dict[str, Any]:
        return self._service.classify(text, model=model)

    def route(self, text: str, accept: Optional[float] = None,
              escalate: Optional[float] = None) -> Dict[str, Any]:
        return self._service.route(text, accept, escalate)

    def review(self, rows: Optional[Sequence[Mapping[str, Any]]] = None,
               path: Optional[str] = None, per_item: bool = False) -> Dict[str, Any]:
        return self._service.review(rows=rows, path=path, per_item=per_item)

    def select(self, archive: str, out: str, min_confidence: float = 0.6) -> Dict[str, Any]:
        return self._service.select(archive, out, min_confidence)

    def train(self, dataset_ref: str, config: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        return self._service.train(dataset_ref, config)

    def manifest(self) -> Dict[str, Any]:
        return self._service.manifest()

    def close(self) -> None:
        pass
