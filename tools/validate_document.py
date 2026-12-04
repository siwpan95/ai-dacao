#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""F5：Document 纯校验器 —— 只遍历 doc，不读原始文件。

### 为什么「只遍历 doc」

改契约时最难发现的是**层间错位**：L1 改了切分、L2 还按老边界给 span，
各自单测都过，拼起来全错。所以要有一道只认 Document 的检查 ——
它不关心文件从哪来、谁生成的，只问「这个 doc 自洽吗」。

### 四类断言（契约 1 的落地）

| 类 | 断言 |
|---|---|
| 层内 span 合法 | `0 <= start < end <= len(raw)` 且 `raw[start:end]` 非空 |
| 层间引用可解析 | L2 的每个 span 必须与某个 L1 token 的边界对齐 |
| L1→L2 投影可逆 | 从 span 反查 L1 单元必须唯一命中 |
| 必填字段齐全 | `raw` 非空；layer/provider/version 非空；token.pos ∈ 契约集 |

    python tools/validate_document.py                    # 校验产物里的样本
    python tools/validate_document.py --text "他推开门。"
    python tools/validate_document.py --json

退出码：0 全部自洽，1 有问题，2 数据不可用。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

from paixu.textpipe.labels import CHUNK_TAGS, POS_TAGS  # noqa: E402
from paixu.textpipe.provider import get_provider, run_provider  # noqa: E402
from paixu.textpipe.segment import build_document  # noqa: E402


def validate(document, *, require_layers: bool = True) -> list[str]:
    """返回问题列表；空列表表示自洽。"""
    problems: list[str] = []

    # ---- 必填字段 ----
    if not document.raw:
        problems.append("Document.raw 为空：span 没有坐标系")
    if not document.blocks:
        return problems          # 空文档不往下查，否则会误报

    # ---- 层内 span 合法 ----
    length = len(document.text)
    for key, artifact in document.layers.items():
        if not artifact.layer or not artifact.provider or not artifact.version:
            problems.append(f"{key}: layer/provider/version 有空的")
        for span in artifact.spans:
            if not (0 <= span.start < span.end <= length):
                problems.append(f"{key}: span 越界 [{span.start}:{span.end}] (len={length})")
            elif not document.text[span.start:span.end]:
                problems.append(f"{key}: span 切出空串 [{span.start}:{span.end}]")

    # ---- 层间引用可解析 + 投影可逆 ----
    # 不同层的约束不同，不能一刀切：
    #   L2.pos  与 L1 单元**一对一**（pos 打在 token 上）
    #   L2.chunk 是多 token 的跨度，只要求**边界落在 token 边界上**
    # 第一版把 chunk 也按一对一查，61 个文档全报错 —— 是校验器错，不是数据错。
    bounds = set()
    starts = set()
    ends = set()
    for sentence in document.sentences():
        for clause in sentence.clauses:
            for token in clause.tokens:
                bounds.add((token.start, token.end))
                starts.add(token.start)
                ends.add(token.end)

    if require_layers and not document.layers:
        problems.append("没有 layers：L2 结果未挂到 doc 上")
    for key, artifact in document.layers.items():
        for span in artifact.spans:
            if artifact.layer == "L2.pos":
                if (span.start, span.end) not in bounds:
                    problems.append(
                        f"{key}: pos span [{span.start}:{span.end}] 不是某个 L1 单元"
                        f"（投影不可逆）")
            else:
                if span.start not in starts or span.end not in ends:
                    problems.append(
                        f"{key}: chunk span [{span.start}:{span.end}] 边界未落在 L1 单元边界上")

    # ---- token.pos 合法性 ----
    for sentence in document.sentences():
        for clause in sentence.clauses:
            for token in clause.tokens or []:
                if token.text and token.pos not in POS_TAGS:
                    problems.append(f"token {token.text!r} 的 pos={token.pos!r} 不在契约集")
    for sentence in document.sentences():
        for chunk in sentence.chunks:
            if chunk.kind not in CHUNK_TAGS:
                problems.append(f"chunk {chunk.kind!r} 不在契约集")

    return problems


def validate_text(text: str, provider_name: str = "rule") -> dict:
    document = build_document(text)
    provider = get_provider(provider_name)
    stats = run_provider(document, provider)
    problems = validate(document)
    return {"text": text[:40], "provider": provider_name, "spans": stats["spans"],
            "ok": not problems, "problems": problems[:6]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--text", default=None, help="直接校验一段文本")
    parser.add_argument("--archive", default=None, help="校验产物目录里最新一批")
    parser.add_argument("--provider", default="rule")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.text is not None:
        results = [validate_text(args.text, args.provider)]
    else:
        archive = pathlib.Path(args.archive) if args.archive else ROOT / "output" / "pipeline" / "archive"
        files = sorted(archive.glob("*.jsonl"))[-1:] if archive.is_dir() else []
        if not files:
            print(f"没有产物可校验：{archive}", file=sys.stderr)
            return 2
        rows = [json.loads(line) for line in files[0].read_text("utf-8").splitlines()
                if line.strip()]
        if not rows:
            print("产物为空", file=sys.stderr)
            return 2
        results = [validate_text(row.get("text", ""), args.provider) for row in rows]

    failed = [item for item in results if not item["ok"]]
    if args.json:
        print(json.dumps({"rows": len(results), "failed": len(failed),
                          "results": results}, ensure_ascii=False, indent=1))
    else:
        print(f"校验 {len(results)} 个 Document")
        for item in results:
            mark = "OK  " if item["ok"] else "FAIL"
            print(f"  {mark} span {item['spans']:>3}  {item['text'][:34]!r}")
            for problem in item["problems"]:
                print(f"       {problem}")
        print(f"\n{len(results) - len(failed)} 自洽 / {len(failed)} 有问题")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
