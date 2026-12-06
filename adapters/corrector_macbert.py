"""MacBERT4CSC 中文错别字审校适配器（C1，2026-12-06）。

口径：

- 零硬依赖：``transformers``/``torch`` 惰性导入；缺依赖时 ``available=False``，
  ``correct()`` 返回结构化降级结果，不炸 pipeline（与 quality_inproc 同纪律）；
- 模型路径不烤盘符：env ``MACBERT_CORRECT_DIR`` 或构造参数；
- 只改“原字→候选字”的等长替换（MacBERT 字级 CSC 的能力边界），
  不偷偷做增删改之外的改写；每处变更带置信度。

参考模型：Macadam/macbert4mdcspell_v2（ModelScope，Apache-2.0）。
"""
from __future__ import annotations

import os
from typing import Any, Dict, List

ENV_MODEL_DIR = "MACBERT_CORRECT_DIR"


class MacbertCorrector:
    transport = "macbert4csc"

    def __init__(self, model_dir: str = "", threshold: float = 0.7) -> None:
        self.model_dir = str(model_dir or os.environ.get(ENV_MODEL_DIR) or "").strip()
        self.threshold = float(threshold)
        self._tokenizer: Any = None
        self._model: Any = None
        self._loaded = False

    @property
    def available(self) -> bool:
        return bool(self.model_dir) and os.path.isfile(
            os.path.join(self.model_dir, "config.json")
        )

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        if not self.available:
            return
        try:
            import torch
            from transformers import AutoModelForMaskedLM, AutoTokenizer
        except ImportError:
            return
        self._tokenizer = AutoTokenizer.from_pretrained(self.model_dir)
        self._model = AutoModelForMaskedLM.from_pretrained(self.model_dir)
        self._model.eval()
        self._loaded = True

    def correct(self, text: str) -> Dict[str, Any]:
        if not text:
            return {"corrected": text, "changes": [], "available": self.available}
        self._ensure_loaded()
        if not self._loaded:
            return {
                "corrected": text,
                "changes": [],
                "available": False,
                "note": f"缺 transformers/torch 或模型目录未就绪（{ENV_MODEL_DIR}）",
            }

        import torch

        tok, model = self._tokenizer, self._model
        encoded = tok(text, return_tensors="pt")
        with torch.no_grad():
            logits = model(**encoded).logits[0]
        probs = torch.softmax(logits, dim=-1)
        best_ids = logits.argmax(dim=-1).tolist()
        best_scores = probs.max(dim=-1).values.tolist()

        # 去掉 [CLS]/[SEP]，按字位逐字比对（中文 BERT 为字级 token）
        ids = encoded["input_ids"][0].tolist()
        changes: List[Dict[str, Any]] = []
        corrected_chars: List[str] = []
        src_len = len(text)
        out_pos = 0
        for i in range(1, len(ids) - 1):
            orig_id = ids[i]
            pred_id = best_ids[i]
            src_char = tok.convert_ids_to_tokens(orig_id)
            pred_char = tok.convert_ids_to_tokens(pred_id)
            if src_char.startswith("##"):
                src_char = src_char[2:]
            if pred_char.startswith("##"):
                pred_char = pred_char[2:]
            if out_pos >= src_len:
                break
            # 原字保持不变，或置信度低于阈值 → 保留原文（防过纠）
            if pred_id == orig_id or best_scores[i] < self.threshold or pred_char in ("[PAD]", "[UNK]", "[MASK]"):
                corrected_chars.append(text[out_pos])
            else:
                changes.append({
                    "start": out_pos,
                    "end": out_pos + 1,
                    "orig": text[out_pos],
                    "fixed": pred_char,
                    "confidence": round(float(best_scores[i]), 4),
                })
                corrected_chars.append(pred_char)
            out_pos += 1
        while out_pos < src_len:
            corrected_chars.append(text[out_pos])
            out_pos += 1

        return {
            "corrected": "".join(corrected_chars),
            "changes": changes,
            "available": True,
            "model": os.path.basename(self.model_dir),
        }

    def close(self) -> None:
        self._model = None
        self._loaded = False


__all__ = ["MacbertCorrector", "ENV_MODEL_DIR"]
