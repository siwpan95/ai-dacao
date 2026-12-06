"""其余四个端口：本轮只要「接口存在 + 现有实现满足」，不做双实现。

写出来是为了让 `pipeline` 依赖接口而不是具体服务，将来换实现（比如把 write
的检查器搬到独立进程）时不必改调用方。
"""
from __future__ import annotations

from typing import Any, Dict, List, Protocol, runtime_checkable


@runtime_checkable
class GeneratorPort(Protocol):
    def generate(self, n: int = 10, seed: int = 1, archive: str | None = None) -> str:
        """生成 n 条文本；archive 给定时同时落盘。返回最后一条或摘要行。"""


@runtime_checkable
class ContentPort(Protocol):
    def summary(self) -> Dict[str, Any]:
        """内容库规模（文档数、链接数）。"""

    def scan(self) -> str:
        """资产扫描摘要（首行用于 pipeline 记录）。"""

    def check_world(self) -> str:
        """世界观 SSOT 校验的人读输出。"""

    def full_check(self, level: str = "fast") -> Dict[str, Any]:
        """工具链检查。level: fast / deep / hygiene / all。"""


@runtime_checkable
class EvalPort(Protocol):
    def run(self, dataset: str, baseline: str | None = None) -> Dict[str, Any]:
        """跑评测，返回指标；baseline 给定时做回归比较。"""


@runtime_checkable
class TracePort(Protocol):
    def span(self, name: str, kind: str = "step", **attrs: Any) -> Any:
        """开一个 span（上下文管理器）。"""


@runtime_checkable
class CorrectorPort(Protocol):
    def correct(self, text: str) -> Dict[str, Any]:
        """中文错别字审校：返回 corrected / changes / available（C1，2026-12-06）。"""
