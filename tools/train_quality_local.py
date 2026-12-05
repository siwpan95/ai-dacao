"""训练 ai-dacao 的本地质量判定模型，并按金标门决定晋级。

实现走 peasy-ai 的 `peasy.quality.v1`（QualityService.train），数据构造留在本仓：
`tools/build_quality_aug.py` 生成的合成负样本与本仓 data/train.jsonl 合并。

用法：
    python tools/train_quality_local.py --peasy-src <PEASY_SRC>
    python tools/train_quality_local.py --peasy-src <PEASY_SRC> --no-promote

<PEASY_SRC> 是 peasy-ai 独立仓的 src 目录（他机自己克隆后传路径）。
本机可省略：脚本会依次尝试同级 repos/peasy-ai/src 与 PYTHONPATH。
模型落在 app.paths.quality_model_dir()（canonical: output/models/peasy）。
"""
from __future__ import annotations

import argparse
import os
import hashlib
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.paths import quality_model_dir  # noqa: E402


def resolve_peasy_src(explicit: str | None) -> Path | None:
    candidates = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    candidates += [
        ROOT.parent / "peasy-ai" / "src",   # 平级放置即可，不写死盘符
    ]
    env = os.environ.get("PEASY_SRC")
    if env:
        candidates.insert(0, Path(env).expanduser())
    for path in candidates:
        if (path / "easy_ai" / "quality" / "facade.py").is_file():
            return path.resolve()
    return None


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(p) -> str:
    """写结果文件时用仓内相对路径，避免把本机盘符写进跨机 json。"""
    try:
        return Path(p).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--peasy-src", default=None, help="peasy-ai 独立仓的 src 目录")
    ap.add_argument("--dataset", default=str(ROOT / "data" / "quality" / "train_aug.jsonl"))
    ap.add_argument("--gold", default=str(ROOT / "eval" / "gold.jsonl"))
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--modes", default="char,hybrid")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--promote-threshold", type=float, default=0.75)
    ap.add_argument("--no-promote", action="store_true")
    args = ap.parse_args()

    peasy_src = resolve_peasy_src(args.peasy_src)
    if peasy_src is None:
        print("找不到 peasy-ai quality 实现：请 --peasy-src 指向独立仓的 src", file=sys.stderr)
        return 2
    sys.path.insert(0, str(peasy_src))

    import numpy as np
    from easy_ai.quality.facade import QualityService  # noqa: E402
    from easy_ai.packs.quality.model_store import load_version, promote  # noqa: E402

    random.seed(args.seed)
    np.random.seed(args.seed)

    dataset = Path(args.dataset).resolve()
    gold_path = Path(args.gold).resolve()
    model_dir = quality_model_dir(ROOT)
    model_dir.mkdir(parents=True, exist_ok=True)

    service = QualityService(model_dir=str(model_dir), tokenizer_spec={"kind": "char"})
    started = time.time()
    result = service.train(str(dataset), {
        "epochs": args.epochs,
        "modes": tuple(m.strip() for m in args.modes.split(",") if m.strip()),
        "seed": args.seed,
        "promote": "never",
    })
    version = result["version"]
    # peasy-ai 的 save(promote=False) 刻意不写 meta.json（候选不得改现役元数据）；
    # 晋级后由调用方把本次训练状态补进 meta，避免 P3/P0 字段丢失。
    training_state = {key: result["metrics"].get(key) for key in
                      ("checkpoint", "ln_v", "final_loss", "loss_ratio", "learned")}
    model = load_version(model_dir, version)
    if model is None:
        print(f"候选模型落盘失败：{model_dir / 'versions' / f'peasy-{version}.pkl'}", file=sys.stderr)
        return 3

    gold_rows = [json.loads(l) for l in gold_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    golds = [r["label"] for r in gold_rows]
    preds = [model.classify(r["text"])[0] for r in gold_rows]
    accuracy = round(sum(g == p for g, p in zip(golds, preds)) / len(golds), 4)

    promoted = False
    if not args.no_promote and accuracy >= args.promote_threshold:
        promoted = bool(promote(model_dir, version))
        if promoted:
            meta_path = model_dir / "meta.json"
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta.update(training_state)
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    report = {
        "dataset": rel(dataset),
        "dataset_sha256": sha256(dataset),
        "gold": rel(gold_path),
        "gold_sha256": sha256(gold_path),
        "gold_accuracy": accuracy,
        "gold_n": len(golds),
        "candidates": result["metrics"]["candidates"],
        "version": version,
        "promoted": promoted,
        "model_dir": rel(model_dir),
        "seconds": round(time.time() - started, 2),
        "peasy_src": rel(peasy_src) if str(peasy_src).startswith(str(ROOT)) else "<peasy-ai>/src",
        "seed": args.seed,
    }
    out = ROOT / "docs" / "QUALITY-MODEL-RESULT.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
