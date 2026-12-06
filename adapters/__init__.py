"""适配器：把具体实现包成端口。"""
from .quality_inproc import InProcQuality
from .quality_stdio import StdioQuality
from .corrector_macbert import MacbertCorrector
from .ner_raner import RanerExtractor

__all__ = ["InProcQuality", "StdioQuality", "MacbertCorrector", "RanerExtractor"]
