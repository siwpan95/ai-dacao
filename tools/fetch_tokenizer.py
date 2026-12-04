#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""取一份带 merges 的词表（默认落 `output/tokenizer/`，不入库）。

为什么需要这个脚本：仓里的 `vendor/tokenizer/deepseek-r1-1.5b.json` 是 GGUF 头部导出，
**不含 merges**，BPE 只能拿 `-len(token)` 当合并优先级，退化成字符级：

| 词表 | 中文 | 英文 | 真实正文 |
|---|---|---|---|
| GGUF 导出（无 merges） | 1.29 token/字 | 0.93 token/字 | — |
| Qwen2 官方（151,387 条 merges） | 1.00 | **0.27** | **0.857** |

英文差 3.4 倍。要准确计数（或将来训模型）就得用带 merges 的词表。

    python tools/fetch_tokenizer.py                     # 下到 output/tokenizer/
    python tools/fetch_tokenizer.py --target vendor     # 下到 vendor/tokenizer/（体积 +4.7 MB，需确认）
    python tools/fetch_tokenizer.py --check              # 只校验已有文件

落点默认 `output/`：那里不进 git。放进 `vendor/` 会让仓体积 +4.7 MB 且涉及
Qwen2 的 Apache-2.0 分发声明，属于仓库结构变更，要单独确认后再说。
"""
from __future__ import annotations

import argparse
import hashlib
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
# Qwen2 官方 tokenizer.json：151,643 token + 151,387 条 merges，7.0 MB
URLS = [
    "https://hf-mirror.com/Qwen/Qwen2-1.5B/resolve/main/tokenizer.json",
    "https://huggingface.co/Qwen/Qwen2-1.5B/resolve/main/tokenizer.json",
]
SHA256 = "f7c9b2dba4a296b1aa76c16a34b8225c0c118978400d4bb66bff0902d702f5b8"


def download(target: pathlib.Path) -> int:
    target.parent.mkdir(parents=True, exist_ok=True)
    last = None
    for url in URLS:
        try:
            print(f"下载 {url}")
            # hf-mirror 对默认 python-urllib UA 返回 403，必须带浏览器 UA
            request = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
                "Accept": "*/*",
            })
            with urllib.request.urlopen(request, timeout=180) as response:
                target.write_bytes(response.read())
            break
        except Exception as exc:  # noqa: BLE001 - 换镜像重试
            last = exc
            print(f"  失败：{type(exc).__name__} {exc}")
    else:
        print(f"全部失败，最后一个：{last}", file=sys.stderr)
        return 2

    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    if digest != SHA256:
        print(f"哈希不符：期望 {SHA256[:12]}… 实际 {digest[:12]}…", file=sys.stderr)
        return 1
    print(f"OK  {target}  {target.stat().st_size:,} B  sha256 {digest[:12]}…")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=["output", "vendor"], default="output")
    parser.add_argument("--check", action="store_true", help="只校验已有文件")
    args = parser.parse_args()

    base = ROOT / ("vendor" if args.target == "vendor" else "output") / "tokenizer"
    target = base / "qwen2-1.5b-tokenizer.json"

    if args.check:
        if not target.is_file():
            print(f"不存在：{target}", file=sys.stderr)
            return 2
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        ok = digest == SHA256
        print(f"{target}  sha256 {digest[:12]}…  {'一致' if ok else '不一致'}")
        return 0 if ok else 1

    if args.target == "vendor":
        print("注意：写进 vendor/ 会让仓体积 +4.7 MB，且需在 THIRD_PARTY_NOTICES 里"
              "登记 Qwen2 的 Apache-2.0。默认应落 output/。")
    return download(target)


if __name__ == "__main__":
    raise SystemExit(main())
