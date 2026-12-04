"""服务白名单：配置树只写 id，实现类由本表解析（参照 allin registry）。"""
from __future__ import annotations

SERVICES = {
    "write": "stack.services.write_service:WriteService",
    "paixu": "stack.services.paixu_service:PaixuService",
    "peasy": "stack.services.peasy_service:PeasyService",
    "span": "stack.services.span_service:SpanService",
    "textpipe": "stack.services.textpipe_service:TextpipeService",
    "pipeline": "stack.services.pipeline_service:PipelineService",
    "evolve": "stack.services.evolve_service:EvolveService",
}


def resolve(service_id: str) -> str:
    if service_id not in SERVICES:
        raise KeyError(f"未登记的服务 id: {service_id}")
    return SERVICES[service_id]
