"""RaNER 中文实体抽取适配器（C2，2026-12-06）。

用途：从正文段落抽取人物 / 地点 / 组织等实体，喂 ai-dacao 设定管理（registry）。
零硬依赖：modelscope 惰性导入；缺依赖/未配置时 ``available=False``，
``extract()`` 返回空列表并附 note，不假装抽到东西。

参考模型：iic/nlp_raner_named-entity-recognition_chinese-base-finance
（ModelScope，Apache-2.0，StructBERT-CRF；金融垂类，小说域外效果需自测）。
"""
from __future__ import annotations

import os
from typing import Any, Dict, List

ENV_MODEL_DIR = "RANER_MODEL_DIR"


class RanerExtractor:
    transport = "modelscope_pipeline"

    def __init__(self, model_dir: str = "") -> None:
        self.model_dir = str(model_dir or os.environ.get(ENV_MODEL_DIR) or "").strip()
        self._pipeline: Any = None
        self._loaded = False

    @property
    def available(self) -> bool:
        return bool(self.model_dir) and os.path.isfile(
            os.path.join(self.model_dir, "configuration.json")
        ) or bool(self.model_dir) and os.path.isfile(
            os.path.join(self.model_dir, "config.json")
        )

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        if not self.available:
            return
        try:
            from modelscope.pipelines import pipeline
            from modelscope.utils.constant import Tasks
        except ImportError:
            return
        try:
            self._pipeline = pipeline(
                Tasks.named_entity_recognition, model=self.model_dir
            )
            self._loaded = True
        except Exception:
            return

    def extract(self, text: str) -> Dict[str, Any]:
        if not text:
            return {"entities": [], "available": self.available}
        self._ensure_loaded()
        if not self._loaded:
            return {
                "entities": [],
                "available": False,
                "note": f"modelscope/模型目录未就绪（{ENV_MODEL_DIR}）",
            }
        try:
            result = self._pipeline(text)
        except Exception as exc:
            return {"entities": [], "available": True, "note": f"推理失败：{exc}"}
        raw: List[Dict[str, Any]] = result.get("output", []) if isinstance(result, dict) else []
        entities = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            entities.append({
                "type": str(item.get("type", "")),
                "span": str(item.get("span", "")),
                "start": int(item.get("start", 0)),
                "end": int(item.get("end", 0)),
            })
        return {"entities": entities, "available": True,
                "model": os.path.basename(self.model_dir)}


__all__ = ["RanerExtractor", "ENV_MODEL_DIR"]
