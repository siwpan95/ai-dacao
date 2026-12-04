"""质量端口：`peasy.quality.v1` 的六个方法。

两种实现必须**返回同一结构**：
- 进程内（`adapters/quality_inproc.py`）：热路径，默认；
- stdio 桥接（`adapters/quality_stdio.py`）：批量/离线，配置切换。

判定标准（施工清单 G3）：单条 < 5 ms 且 QPS > 10 走进程内；批量 > 1000 条或 > 30 s 允许桥接。
同一进程内不混用两种 transport 调同一方法。
"""
from __future__ import annotations

from typing import Any, Dict, Mapping, Optional, Protocol, Sequence, runtime_checkable


@runtime_checkable
class QualityPort(Protocol):
    @property
    def available(self) -> bool:
        """当前是否有可用模型。无模型时 classify 会抛 NoModelError。"""

    def classify(self, text: str, model: Optional[str] = None) -> Dict[str, Any]:
        """返回 {label, confidence, model_version}。"""

    def route(self, text: str, accept: Optional[float] = None,
              escalate: Optional[float] = None) -> Dict[str, Any]:
        """返回 {action, backend, ...}；无模型时降级 escalate。"""

    def review(self, rows: Optional[Sequence[Mapping[str, Any]]] = None,
               path: Optional[str] = None, per_item: bool = False) -> Dict[str, Any]:
        """批量评审；rows 与 path 二选一。"""

    def select(self, archive: str, out: str, min_confidence: float = 0.6) -> Dict[str, Any]:
        """按置信度分档选样，写 selected.jsonl。"""

    def train(self, dataset_ref: str, config: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        """训练候选模型并按验证集择优（本仓另有金标门否决，见 peasy_service）。"""

    def manifest(self) -> Dict[str, Any]:
        """模型清单：版本 / 标签 / tokenizer spec / 指标。"""
