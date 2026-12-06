#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PDF → 训练语料 jsonl（缓存模型可用性探测 + 诚实降级）。

三种后端（按优先级）：

1. ``pdfkit``：ModelScope 的 PDF-Extract-Kit-1.0 快照。默认**不启用**——本机
   〔@SIWPAN 2026-12-06〕该缓存有 43 个 `.incomplete` 残留，启用会读到半个模型。
   只有快照 ready 且显式 ``--backend pdfkit`` 时才允许，缺件即报错退出。
2. ``pymupdf``：PDF 自带文本层，零模型、快。默认后端。
3. ``ocr``：留给后续接 OCR 模型；当前未实现，显式指定即报错，不静默假装。

    python tools/extract_pdf_corpus.py --input <PDF> --out output/corpus/x.jsonl
    python tools/extract_pdf_corpus.py --input <PDF> --peasy-src ../peasy-ai/src --check-cache

输出每行一个 page：``{"doc": ..., "page": n, "text": ..., "backend": ..., "source": ...}``。
默认落 ``output/``（不进 git）。来源标注只写 HF / ModelScope 二选一。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# PDF-Extract-Kit 的 repo id（ModelScope）； detector 只认这个
PDFKIT_REPO = "OpenDataLab/PDF-Extract-Kit-1.0"


def _load_cache(peasy_src: str):
    src = Path(peasy_src).expanduser().resolve()
    if not (src / "easy_ai" / "models" / "cache.py").is_file():
        print(f"找不到 easy_ai.models.cache：{src}（用 --peasy-src 指定）", file=sys.stderr)
        raise SystemExit(2)
    sys.path.insert(0, str(src))
    from easy_ai.models import cache  # noqa: E402

    return cache


def probe_pdfkit(cache_module, repo: str = PDFKIT_REPO) -> dict:
    """探测 PDF-Extract-Kit 快照状态，返回机器可读报告（不下载）。"""
    rows = [
        r.to_dict() for r in cache_module.discover()
        if r.repo.lower() == repo.lower() and r.kind == "pdf_bundle"
    ]
    ready = [r for r in rows if r["ready"]]
    return {
        "repo": repo,
        "source": "ModelScope",
        "snapshots": len(rows),
        "ready": bool(ready),
        "path": ready[0]["path"] if ready else None,
        "incomplete": sum(len(r["incomplete"]) for r in rows),
        "size_bytes": sum(r["size_bytes"] for r in rows),
    }


def extract_pymupdf(path: Path, doc_id: str) -> list[dict]:
    try:
        import pymupdf
    except ImportError as exc:
        print("pymupdf 未安装：pip install pymupdf（或用仓内 python 环境）", file=sys.stderr)
        raise SystemExit(2) from exc
    document = pymupdf.open(path)
    out = []
    try:
        for number, page in enumerate(document, start=1):
            out.append({
                "doc": doc_id,
                "page": number,
                "text": page.get_text().strip(),
                "backend": "pymupdf",
                "source": "local_pdf",
            })
    finally:
        document.close()
    return out


def extract_pdfkit(path: Path, doc_id: str, model_dir: str) -> list[dict]:
    """保留接口但默认不跑：需要完整快照 + 额外依赖，缺一即明确报错。"""
    raise SystemExit(
        "--backend pdfkit 尚未接入推理：缓存快照只登记了可用性与路径，"
        "版面/OCR 的 Python 依赖未纳入本仓。请用默认 pymupdf 后端；"
        f"就绪快照={model_dir}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="PDF 路径")
    parser.add_argument("--out", default=None, help="输出 jsonl（默认 stdout；建议落 output/）")
    parser.add_argument("--doc-id", default=None, help="语料 doc 标识（默认文件名）")
    parser.add_argument("--backend", choices=["auto", "pymupdf", "pdfkit", "ocr"], default="auto")
    parser.add_argument("--peasy-src", default=os.environ.get("PEASY_SRC") or str(ROOT.parent / "peasy-ai" / "src"))
    parser.add_argument("--check-cache", action="store_true", help="只输出模型缓存探测结果")
    parser.add_argument("--min-chars", type=int, default=0, help="过滤文本长度低于该值的页")
    args = parser.parse_args()

    cache_module = _load_cache(args.peasy_src)
    report = probe_pdfkit(cache_module)
    if args.check_cache:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    source = Path(args.input).expanduser().resolve()
    if not source.is_file():
        print(f"PDF 不存在：{source}", file=sys.stderr)
        return 2

    doc_id = args.doc_id or source.stem
    backend = args.backend
    if backend == "auto":
        backend = "pdfkit" if report["ready"] else "pymupdf"
    if backend == "pdfkit":
        if not report["ready"]:
            print(
                f"pdfkit 后端 requested 但缓存不就绪：{report['incomplete']} 个 .incomplete 残留。"
                "请补齐缓存或改用 --backend pymupdf。",
                file=sys.stderr,
            )
            return 3
        rows = extract_pdfkit(source, doc_id, report["path"])
    elif backend == "ocr":
        print("ocr 后端未实现（当前仓不提供 OCR 推理）；用 pymupdf 或先补 PDF-Extract-Kit。", file=sys.stderr)
        return 3
    else:
        rows = extract_pymupdf(source, doc_id)

    kept = [r for r in rows if len(r["text"]) >= args.min_chars]
    payload = "\n".join(json.dumps(r, ensure_ascii=False) for r in kept)
    if args.out:
        target = Path(args.out).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(payload + ("\n" if payload else ""), encoding="utf-8")
        print(f"{target}  pages={len(kept)}  backend={backend}  pdfkit_ready={report['ready']}")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
