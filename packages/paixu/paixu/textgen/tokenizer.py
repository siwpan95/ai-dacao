#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tokenizer：从 GGUF 导出的词表做 GPT-2 字节 BPE，给自研 AI 用。

设计依据：
- 「什么是 token」：token 是模型输入的最小单位，切法由统计高频组合决定；
- govrule 调研指出「中文 1 字≈1 token」只是粗估，缺实测 —— 本模块提供 token_count。
- 词表由 `AI_DACAO_TOKENIZER` 环境变量或 `--tokens` 指定（GGUF v3 导出，151,936 token）；
  不指定则不启用 token 计数，只走 AST 校验。
"""
from __future__ import annotations

import argparse
import json
import pickle
import re
from functools import lru_cache
from pathlib import Path
from typing import List, Sequence


def bytes_to_unicode() -> dict[int, str]:
    bs = list(range(33, 127)) + list(range(161, 173)) + list(range(174, 256))
    cs = bs[:]
    n = 0
    for byte in range(256):
        if byte not in bs:
            bs.append(byte)
            cs.append(256 + n)
            n += 1
    return dict(zip(bs, (chr(code) for code in cs)))


@lru_cache(maxsize=8)
def get_tokenizer(path: str) -> "Tokenizer":
    return Tokenizer(path)


class Tokenizer:
    def __init__(self, path: str | Path) -> None:
        source = Path(path).expanduser()
        self.path = str(source)
        cache = source.with_suffix(source.suffix + ".pkl")
        data = None
        if cache.is_file() and cache.stat().st_mtime >= source.stat().st_mtime:
            try:
                data = pickle.loads(cache.read_bytes())
            except (OSError, pickle.PickleError, EOFError):
                data = None
        if data is None:
            payload = json.loads(source.read_text("utf-8"))["tokenizer"]
            tokens = payload["tokens"]
            scores = payload.get("scores") or []
            ranks = scores if len(scores) == len(tokens) else [-len(token) for token in tokens]
            data = {"tokens": tokens, "ranks": ranks}
            try:
                cache.write_bytes(pickle.dumps(data, protocol=4))
            except OSError:
                pass
        self.tokens: List[str] = data["tokens"]
        self.rank = {token: data["ranks"][index] for index, token in enumerate(self.tokens)}
        self.id_of = {token: index for index, token in enumerate(self.tokens)}
        self.b2u = bytes_to_unicode()

    @lru_cache(maxsize=50000)
    def _encode_piece(self, piece: str) -> tuple[int, ...]:
        # 无 scores 的 GGUF 无法靠合并顺序拼出中文；词表里存在整字节串时直接取。
        if len(piece) == 1 and "一" <= piece <= "鿿":
            raw = "".join(self.b2u[byte] for byte in piece.encode("utf-8"))
            for candidate in (raw + "</w>", raw):
                if candidate in self.id_of:
                    return (self.id_of[candidate],)
        word = "".join(self.b2u[byte] for byte in piece.encode("utf-8")) + "</w>"
        parts = list(word)
        while len(parts) > 1:
            # 用「按位置顺序扫描 + 严格小于」取代对 set 取 min：
            # set 的迭代顺序随 PYTHONHASHSEED 变化，rank 并列时（缺 rank 的合并对
            # 一律是 1<<60）会挑到不同的合并对，导致同一文本的 token 序列跨进程不一致，
            # 进而让置信度与 ECE 抖动。BPE 的标准规则是按出现顺序取最靠前的最小 rank。
            best = None
            best_rank = 1 << 60
            for index in range(len(parts) - 1):
                pair = (parts[index], parts[index + 1])
                rank = self.rank.get("".join(pair), 1 << 60)
                if rank < best_rank:
                    best_rank, best = rank, pair
            if best is None:
                break
            merged = "".join(best)
            if merged not in self.id_of:
                break
            result = []
            cursor = 0
            while cursor < len(parts):
                if cursor < len(parts) - 1 and (parts[cursor], parts[cursor + 1]) == best:
                    result.append(merged)
                    cursor += 2
                else:
                    result.append(parts[cursor])
                    cursor += 1
            parts = result
        return tuple(self.id_of[part] for part in parts if part in self.id_of)

    def encode(self, text: str) -> List[int]:
        ids: List[int] = []
        for piece in re.findall(r" ?[A-Za-z]+| ?\d+|[\u4e00-\u9fff]|[^\s]", text):
            ids.extend(self._encode_piece(piece))
        return ids

    def decode(self, ids: Sequence[int]) -> str:
        u2b = {value: key for key, value in self.b2u.items()}
        joined = "".join(self.tokens[token_id] for token_id in ids)
        joined = joined.replace("</w>", " ")
        raw = [u2b[char] for char in joined if char in u2b]
        return bytes(raw).decode("utf-8", "ignore")

    def count(self, text: str) -> int:
        return len(self.encode(text))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tokens", required=True)
    parser.add_argument("--text", default=None)
    parser.add_argument("--file", default=None)
    args = parser.parse_args()
    tokenizer = Tokenizer(args.tokens)
    texts = [args.text] if args.text else (
        Path(args.file).expanduser().read_text("utf-8").splitlines() if args.file else []
    )
    total = 0
    for text in texts:
        ids = tokenizer.encode(text)
        total += len(ids)
        print(f"{len(ids):>5} tokens / {len(text):>5} chars  {text[:60]}")
    if len(texts) > 1:
        print(f"total {total} tokens")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
