"""stdio 桥接适配器：包 `easy_ai.quality.open_client(transport="stdio")`。

用途：批量/离线任务（> 1000 条或 > 30 s），以及「宿主与判分器不同进程」的部署形态。
热路径不用它——每句走一次 IPC 不划算。

model_dir 通过子进程环境变量传给 `easy_ai quality serve`：
peasy 的 Config 支持 `PEASY__QUALITY__MODEL_DIR` 覆盖，实测有效。
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Mapping, Optional, Sequence


class StdioQuality:
    transport = "stdio"

    def __init__(self, model_dir: str | None = None, command: Optional[list] = None,
                 timeout_s: float = 30.0) -> None:
        from easy_ai.quality import open_client

        env = dict(os.environ)
        if model_dir:
            env["PEASY__QUALITY__MODEL_DIR"] = str(model_dir)
        env.setdefault("PYTHONIOENCODING", "utf-8")
        self.model_dir = str(model_dir) if model_dir else ""
        self._client = open_client(
            transport="stdio",
            command=command or [sys.executable, "-m", "easy_ai", "quality", "serve"],
            env=env,
            timeout_s=timeout_s,
        )
        self._manifest: Optional[Dict[str, Any]] = None
        self._probed = False

    @property
    def available(self) -> bool:
        # 桥接端没有 available 属性：用 manifest 探测一次并缓存。
        # 失败不抛，交给 classify 抛原来的 NoModelError（异常类型与进程内一致）。
        if not self._probed:
            self._probed = True
            try:
                self._manifest = self._client.manifest()
            except Exception:  # noqa: BLE001 - 探测失败等价于「无模型」
                self._manifest = None
        return self._manifest is not None

    def classify(self, text: str, model: Optional[str] = None) -> Dict[str, Any]:
        return self._client.classify(text, model=model)

    def route(self, text: str, accept: Optional[float] = None,
              escalate: Optional[float] = None) -> Dict[str, Any]:
        return self._client.route(text, accept=accept, escalate=escalate)

    def review(self, rows: Optional[Sequence[Mapping[str, Any]]] = None,
               path: Optional[str] = None, per_item: bool = False) -> Dict[str, Any]:
        return self._client.review(rows=rows, path=path, per_item=per_item)

    def select(self, archive: str, out: str, min_confidence: float = 0.6) -> Dict[str, Any]:
        return self._client.select(archive, out, min_confidence=min_confidence)

    def train(self, dataset_ref: str, config: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        return self._client.train(dataset_ref, config=config)

    def manifest(self) -> Dict[str, Any]:
        if self._manifest is not None:
            return self._manifest
        return self._client.manifest()

    def close(self) -> None:
        try:
            self._client.close()
        except Exception:  # noqa: BLE001 - 关子进程失败不该影响主流程
            pass
