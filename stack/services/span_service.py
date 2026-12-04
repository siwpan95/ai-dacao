"""span 服务：统一坐标校验。"""
from __future__ import annotations

import os
from pathlib import Path

from cordis import Service

from paixu.textgen.span import check, count_cards
from paixu.textgen.tokenizer import get_tokenizer


class SpanService(Service):
    def __init__(self, ctx, config=None):
        super().__init__(ctx, "span")
        self.tokens = os.environ.get("AI_DACAO_TOKENIZER") or (config or {}).get("tokens")

    def count_cards(self, root: str) -> int:
        return count_cards(root)

    def check_file(self, path: str) -> dict:
        text = Path(path).expanduser().read_text("utf-8-sig")
        tokenizer = get_tokenizer(self.tokens) if self.tokens and Path(self.tokens).is_file() else None
        return check(text, tokenizer)
