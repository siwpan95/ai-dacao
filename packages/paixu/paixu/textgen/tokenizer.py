#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tokenizer：GPT-2 字节 BPE 的 lexer / detokenizer，给自研 AI 与判官共用。

设计依据：
- 「什么是 token」：token 是模型输入的最小单位，切法由统计高频组合决定；
- govrule 调研指出「中文 1 字≈1 token」只是粗估，缺实测 —— 本模块提供 token_count。
- 词表由 `AI_DACAO_TOKENIZER` 环境变量或 `--tokens` 指定；不指定则不启用 token 计数。

支持两种词表格式（2026-12-05 加）：

| 格式 | 结构 | merges | 实测压缩率 |
|---|---|---|---|
| `hf`（HuggingFace `tokenizer.json`） | `model.vocab` + `model.merges` | 完整（Qwen2 为 151,387 条） | 正文 **0.887** token/字，英文 0.27/字 |
| `gguf`（GGUF 头部导出） | `tokenizer.tokens` + `tokenizer.scores` | **没有** | 中文 1.29/字、英文 0.93/字 |

GGUF 头部导出不含 merges，只能拿 `-len(token)` 当合并优先级（「越长越优先」），
等于把 BPE 退化成字符级：英文 0.93 token/字（真值 0.27，差 3.4 倍）。
要准确计数就得用 `hf` 格式的词表。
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


# 解析逻辑的版本号：改了 _parse 就 +1，让旧 pkl 缓存作废
PARSE_VERSION = 3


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
            # 解析逻辑改过就要作废缓存：pkl 只按源文件 mtime 校验，
            # 改代码不改文件时会继续用旧解析结果（实测：added_tokens 没进表，
            # decode eos 直接 IndexError，而源文件一直是好的）。
            if isinstance(data, dict) and data.get("parse_version") != PARSE_VERSION:
                data = None
        if data is None:
            raw = json.loads(source.read_text("utf-8"))
            data = self._parse(raw)
            try:
                cache.write_bytes(pickle.dumps(data, protocol=4))
            except OSError:
                pass
        self.style: str = data["style"]
        # 特殊 token（<|endoftext|> 等）参与训练但不出现在文本里，decode 时跳过
        self.specials = set(data.get("specials") or [])
        self.tokens: List[str] = data["tokens"]
        self.rank = {token: data["ranks"][index] for index, token in enumerate(self.tokens)}
        self.id_of = {token: index for index, token in enumerate(self.tokens)}
        self.b2u = bytes_to_unicode()

    @staticmethod
    def _parse(raw: dict) -> dict:
        """两种格式归一成 (tokens, ranks, style)。

        ranks 的语义是「这个 token 在合并序列里的序号，越小越先合并」：
        - hf：直接取 merges 的下标；
        - gguf：没有 merges，退化为 `-len(token)`（越长越优先）。
        """
        model = raw.get("model") if isinstance(raw, dict) else None
        if isinstance(model, dict) and isinstance(model.get("vocab"), dict):
            vocab = model["vocab"]
            # added_tokens（<|endoftext|> = 151643 等）不在 vocab 里，但 decode 需要；
            # 只按 vocab 建表会让采样到 eos 再还原时 IndexError
            added = raw.get("added_tokens") or []
            size = max([max(vocab.values())] + [int(a.get("id", -1)) for a in added]) + 1
            tokens = [None] * size
            for token, index in vocab.items():
                if 0 <= index < size:
                    tokens[index] = token
            for item in added:
                index = int(item.get("id", -1))
                if 0 <= index < size:
                    tokens[index] = str(item.get("content") or "")
            merged = [token if token is not None else "" for token in tokens]
            specials = [int(a.get("id", -1)) for a in added
                        if str(a.get("content") or "").startswith("<|")]
            ranks = [-len(token) for token in merged]
            for order, pair in enumerate(model.get("merges") or []):
                key = "".join(pair.split(" ")) if isinstance(pair, str) else "".join(pair)
                index = vocab.get(key)
                if index is not None:
                    ranks[index] = order
            return {"tokens": merged, "ranks": ranks, "specials": specials,
                    "style": "hf", "parse_version": PARSE_VERSION}

        payload = raw["tokenizer"]
        tokens = payload["tokens"]
        scores = payload.get("scores") or []
        ranks = scores if len(scores) == len(tokens) else [-len(token) for token in tokens]
        return {"tokens": tokens, "ranks": ranks, "specials": [],
                "style": "gguf", "parse_version": PARSE_VERSION}

    @lru_cache(maxsize=50000)
    def _encode_piece(self, piece: str) -> tuple[int, ...]:
        suffix = "</w>" if self.style == "gguf" else ""
        # 无 scores 的 GGUF 无法靠合并顺序拼出中文；词表里存在整字节串时直接取。
        if self.style == "gguf" and len(piece) == 1 and "一" <= piece <= "鿿":
            raw = "".join(self.b2u[byte] for byte in piece.encode("utf-8"))
            for candidate in (raw + "</w>", raw):
                if candidate in self.id_of:
                    return (self.id_of[candidate],)
        word = "".join(self.b2u[byte] for byte in piece.encode("utf-8")) + suffix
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
        # ⚠ 已知缺陷（2026-12-09 由 SOP 侧发现，此处**故意不改**）
        #
        # 下面的预分词正则里 `[^\s]` 把所有空白排除在外，于是：
        #   · count() 偏低——空白在 BPE 里是真实 token（byte-level 的 Ġ / Ċ），
        #     实测 SOP 的 input/poem.txt 151 字只算出 133 token；
        #   · encode → decode **不还原**（空白丢失），往返必失败。
        #
        # 下游修法是把正则补上 `\s+`（SOP 的 sop_bpe.py 已经这么做，往返通过）。
        # 但**本仓不能照抄**：span.py 的 token_spans 依赖「token 序列与 piece 对齐」，
        # 一旦空白进 token 流，坐标就会和文本片段错位。要修得同时改 span.py 的对齐逻辑，
        # 并重跑 tests。在那之前，这里的口径（不含空白）是自洽的——只是不能拿它
        # 去和模型的真实 token 数对齐。
        ids: List[int] = []
        for piece in re.findall(r" ?[A-Za-z]+| ?\d+|[\u4e00-\u9fff]|[^\s]", text):
            ids.extend(self._encode_piece(piece))
        return ids

    def decode(self, ids: Sequence[int]) -> str:
        u2b = {value: key for key, value in self.b2u.items()}
        # 特殊 token 不是字节序列，跳过（否则 bytes 解码会吞内容或抛错）
        joined = "".join(
            self.tokens[token_id] for token_id in ids
            if 0 <= token_id < len(self.tokens) and token_id not in self.specials
            and self.tokens[token_id] and all(c in u2b for c in self.tokens[token_id]))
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
