"""span 服务：统一坐标校验。"""
from __future__ import annotations

import os
from pathlib import Path

from cordis import Service

from paixu.textgen.span import check, count_cards
from paixu.textgen.tokenizer import get_tokenizer


class SpanService(Service):
    DEFAULT_TOKENS = "vendor/tokenizer/deepseek-r1-1.5b.json"

    def __init__(self, ctx, config=None):
        super().__init__(ctx, "span")
        base = Path(__file__).resolve().parents[2]
        raw = (os.environ.get("AI_DACAO_TOKENIZER")
               or (config or {}).get("tokens")
               or self.DEFAULT_TOKENS)
        path = Path(raw)
        self.tokens = str(path if path.is_absolute() else (base / path))

    def count_cards(self, root: str) -> int:
        return count_cards(root)

    def check_file(self, path: str) -> dict:
        text = Path(path).expanduser().read_text("utf-8-sig")
        tokenizer = get_tokenizer(self.tokens) if self.tokens and Path(self.tokens).is_file() else None
        return check(text, tokenizer)
