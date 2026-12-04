"""适配器：把具体实现包成端口。"""
from .quality_inproc import InProcQuality
from .quality_stdio import StdioQuality

__all__ = ["InProcQuality", "StdioQuality"]
