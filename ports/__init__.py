"""端口：能力接口，用 typing.Protocol 声明，不依赖任何实现。

为什么用 Protocol 而不是 ABC：实现类不必继承、不必 import 本模块，
适配 peasy / paixu / write 的现有类时零侵入。检查靠签名一致 + contract_smoke。
"""
from .quality import QualityPort
from .others import ContentPort, EvalPort, GeneratorPort, TracePort

__all__ = ["QualityPort", "GeneratorPort", "ContentPort", "EvalPort", "TracePort"]
