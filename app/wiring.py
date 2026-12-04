"""装配：按配置选实现。改 transport 只改这里，不改调用方。

优先级：环境变量 `AI_DACAO_QUALITY_TRANSPORT` > peasy 配置 `quality.transport` > 默认 in_process。
环境变量优先是为了「临时切一次不用改配置文件」——CI 与排障常用。
"""
from __future__ import annotations

import os
from typing import Any

from adapters import InProcQuality, StdioQuality
from ports import QualityPort


def transport_of(config: Any = None) -> str:
    value = os.environ.get("AI_DACAO_QUALITY_TRANSPORT")
    if not value and config is not None:
        try:
            value = config.get("quality.transport")
        except Exception:  # noqa: BLE001 - 传进来的不是 Config 就按默认
            value = None
    mode = (value or "in_process").strip().lower()
    return {"local": "in_process", "inproc": "in_process", "in-process": "in_process",
            "bridge": "stdio"}.get(mode, mode)


def build_quality(model_dir: str, config: Any = None, transport: str | None = None) -> QualityPort:
    # 优先级：环境变量（临时覆盖）> 显式参数（cordis.yml）> peasy 配置 > 默认
    mode = os.environ.get("AI_DACAO_QUALITY_TRANSPORT") or transport or transport_of(config)
    if mode == "stdio":
        timeout = 30.0
        if config is not None:
            try:
                timeout = float(config.get("quality.bridge.timeout_s", 30) or 30)
            except Exception:  # noqa: BLE001
                timeout = 30.0
        return StdioQuality(model_dir=model_dir, timeout_s=timeout)
    if mode != "in_process":
        raise ValueError(f"未知 quality.transport：{mode}（可用：in_process / stdio）")
    return InProcQuality(model_dir)
