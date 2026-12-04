"""span 服务：统一坐标校验。"""
from __future__ import annotations

import os
from pathlib import Path

from cordis import Service

from paixu.textgen.span import check, count_cards
from paixu.textgen.tokenizer import get_tokenizer


class SpanService(Service):
    """按优先级挑词表：环境变量 > 配置 > hf 词表 > GGUF 导出。

    **hf 优先**：GGUF 头部导出不含 merges，BPE 会退化成字符级
    （实测中文 1.29 token/字、英文 0.93；真值 1.00 / 0.27）。
    hf 词表默认落在 `output/`（不入库，`tools/fetch_tokenizer.py` 可取），
    所以还要留 GGUF 兜底 —— 干净 checkout 上至少能算，只是偏大。
    """

    # 顺序即优先级；取第一个存在的
    TOKENIZER_CANDIDATES = (
        "output/tokenizer/qwen2-1.5b-tokenizer.json",
        "vendor/tokenizer/deepseek-r1-1.5b.json",
    )

    def __init__(self, ctx, config=None):
        super().__init__(ctx, "span")
        base = Path(__file__).resolve().parents[2]
        raw = (os.environ.get("AI_DACAO_TOKENIZER")
               or (config or {}).get("tokens"))
        if raw:
            path = Path(raw)
            self.tokens = str(path if path.is_absolute() else (base / path))
            self.source = "explicit"
        else:
            self.tokens, self.source = "", "none"
            for candidate in self.TOKENIZER_CANDIDATES:
                target = base / candidate
                if target.is_file():
                    self.tokens = str(target)
                    self.source = "hf" if "qwen2" in candidate else "gguf"
                    break

    def count_cards(self, root: str) -> int:
        return count_cards(root)

    def check_file(self, path: str) -> dict:
        text = Path(path).expanduser().read_text("utf-8-sig")
        tokenizer = get_tokenizer(self.tokens) if self.tokens and Path(self.tokens).is_file() else None
        result = check(text, tokenizer)
        if isinstance(result, dict):
            # 报出用的是哪份词表：gguf 的数字偏大 30%，不标出来会被当准值用
            result["tokenizer_source"] = self.source
        return result
