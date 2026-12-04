#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GGUF 拆解：从 ollama blob 导出元数据 / tokenizer / 张量清单（不加载权重）。

    python tools/gguf_extract.py --blob F:/ollamamodels/blobs/sha256-... \
        --out C:/.../tokenizer.json

只解析容器头与 KV：tokenizer 正好是「自研 AI 能直接吃」的部分；
权重与 transformer 架构耦合，不做格式幻想（完整推理另论）。
"""
from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path
from typing import Any, Dict, List

TYPES = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 10: "<Q", 11: "<q", 12: "<d"}


class Reader:
    def __init__(self, handle) -> None:
        self.f = handle

    def u32(self) -> int:
        return struct.unpack("<I", self.f.read(4))[0]

    def u64(self) -> int:
        return struct.unpack("<Q", self.f.read(8))[0]

    def string(self) -> str:
        return self.f.read(self.u64()).decode("utf-8", "ignore")

    def value(self, kind: int) -> Any:
        if kind in TYPES:
            fmt = TYPES[kind]
            return struct.unpack(fmt, self.f.read(struct.calcsize(fmt)))[0]
        if kind == 7:
            return bool(self.f.read(1)[0])
        if kind == 8:
            return self.string()
        if kind == 9:
            elem = self.u32()
            count = self.u64()
            if elem == 8:
                return [self.string() for _ in range(count)]
            size = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 10: 8, 11: 8, 12: 8}.get(elem, 1)
            return [struct.unpack(TYPES[elem], self.f.read(size))[0] for _ in range(min(count, 1_000_000))]
        raise ValueError(f"未知 GGUF 类型 {kind}")


def extract(blob: Path) -> Dict[str, Any]:
    with blob.open("rb") as handle:
        reader = Reader(handle)
        magic = handle.read(4)
        if magic != b"GGUF":
            raise ValueError(f"不是 GGUF: {magic!r}")
        version, tensor_count, kv_count = struct.unpack("<IQQ", handle.read(20))
        meta: Dict[str, Any] = {}
        for _ in range(kv_count):
            key = reader.string()
            meta[key] = reader.value(reader.u32())
        tensors = []
        for _ in range(tensor_count):
            name = reader.string()
            dims = [reader.u64() for _ in range(reader.u32())]
            kind = reader.u32()
            offset = reader.u64()
            tensors.append({"name": name, "dims": dims, "type": kind, "offset": offset})
    return {
        "source": str(blob),
        "version": version,
        "tensor_count": tensor_count,
        "meta": {key: value for key, value in meta.items() if not isinstance(value, list)},
        "tokenizer": {
            "model": meta.get("tokenizer.ggml.model"),
            "tokens": meta.get("tokenizer.ggml.tokens", []),
            "scores": meta.get("tokenizer.ggml.scores", []),
        },
        "tensors": tensors,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--blob", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    data = extract(Path(args.blob).expanduser())
    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"GGUF v{data['version']} · tensors {data['tensor_count']} · "
          f"tokens {len(data['tokenizer']['tokens'])} · {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
