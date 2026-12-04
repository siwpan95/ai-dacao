"""拆分前提检查：artifact、contracts、gold 是否就位。"""
from __future__ import annotations
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
checks = {
    "data/train.jsonl": (ROOT / "data/train.jsonl").is_file(),
    "data/manifest.json": (ROOT / "data/manifest.json").is_file(),
    "eval/gold.jsonl": (ROOT / "eval/gold.jsonl").is_file(),
    "contracts": len(list((ROOT / "docs/split/contracts").glob("*.yml"))) == 3,
}
manifest = json.loads((ROOT / "data/manifest.json").read_text("utf-8")) if checks["data/manifest.json"] else {}
print(json.dumps({"checks": checks, "counts": manifest.get("counts"), "sha256": manifest.get("sha256")}, ensure_ascii=False))
sys.exit(0 if all(checks.values()) else 1)
