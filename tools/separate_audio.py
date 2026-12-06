#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""音频源分离（HTDemucs，离线缓存）→ 分轨 wav。

默认只做**探测与离线可用性校验**；给 ``--input`` 才真跑分离。

    python tools/separate_audio.py --check                 # 探测 HF 缓存里的 HTDemucs
    python tools/separate_audio.py --input in.wav --out-dir output/audio

依赖：demucs + torch + soundfile（本机 E:\\Python314 已具备；他机先装）。
缓存根走 HF_HOME（其下 hub/），**不烤盘符**；离线开关由调用方给
HF_HUB_OFFLINE=1，脚本自己不联网。输出落 output/（不进 git）。

来源标注：HF。分离结果仅作语料/听感预处理，不进训练台账。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "adefossez/HTDemucs"


def _load_cache(peasy_src: str):
    src = Path(peasy_src).expanduser().resolve()
    if not (src / "easy_ai" / "models" / "cache.py").is_file():
        print(f"找不到 easy_ai.models.cache：{src}（用 --peasy-src 指定）", file=sys.stderr)
        raise SystemExit(2)
    sys.path.insert(0, str(src))
    from easy_ai.models import cache  # noqa: E402

    return cache


def probe(cache_module, repo: str = REPO) -> dict:
    rows = [
        r.to_dict() for r in cache_module.discover()
        if r.repo.lower() == repo.lower() and r.kind == "audio_sep"
    ]
    ready = [r for r in rows if r["ready"]]
    return {
        "repo": repo, "source": "HF", "snapshots": len(rows),
        "ready": bool(ready), "path": ready[0]["path"] if ready else None,
        "size_bytes": sum(r["size_bytes"] for r in rows),
    }


def separate(src: Path, out_dir: Path) -> list[str]:
    try:
        import numpy as np
        import soundfile as sf
        import torch
        from demucs.apply import apply_model
        from demucs.pretrained import get_model
    except ImportError as exc:
        print(
            f"缺可选依赖 {exc.name}：pip install demucs torch soundfile numpy",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc

    model = get_model("htdemucs")  # huggingface_hub 走本地缓存（HF_HUB_OFFLINE=1 时纯离线）
    model.eval()
    audio, sample_rate = sf.read(src, dtype="float32", always_2d=True)
    if audio.shape[1] != 2:
        audio = np.repeat(audio, 2, axis=1)
    mix = torch.from_numpy(audio.T.copy())
    with torch.no_grad():
        stems = apply_model(model, mix[None], device="cpu", split=True)[0]
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, stem in zip(model.sources, stems):
        target = out_dir / f"{src.stem}_{name}.wav"
        sf.write(target, stem.T.cpu().numpy(), sample_rate)
        written.append(str(target))
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=None, help="待分离音频（wav/mp3）")
    parser.add_argument("--out-dir", default=str(ROOT / "output" / "audio"))
    parser.add_argument("--check", action="store_true", help="只探测缓存，不加载模型")
    parser.add_argument("--peasy-src", default=os.environ.get("PEASY_SRC") or str(ROOT.parent / "peasy-ai" / "src"))
    args = parser.parse_args()

    cache_module = _load_cache(args.peasy_src)
    report = probe(cache_module)
    if args.check:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    if not args.input:
        print("给 --input 才会真跑分离；--check 只看探测结果", file=sys.stderr)
        return 2
    if not report["ready"]:
        print(f"HTDemucs 缓存不就绪：{report}", file=sys.stderr)
        return 3
    source = Path(args.input).expanduser().resolve()
    if not source.is_file():
        print(f"音频不存在：{source}", file=sys.stderr)
        return 2
    written = separate(source, Path(args.out_dir).expanduser().resolve())
    print(json.dumps({"input": str(source), "files": written}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
