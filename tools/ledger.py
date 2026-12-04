"""数据台账：记录训练/金标来源与指纹。"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def main() -> int:
    sources = []
    labels = ROOT / "output" / "labels" / "quality.jsonl"
    if labels.is_file():
        rows = [json.loads(line) for line in labels.read_text("utf-8").splitlines() if line.strip()]
        sources.append({"kind": "human_feedback", "path": str(labels.relative_to(ROOT)),
                        "count": len(rows), "sha256": digest(labels)})
    machine = ROOT / "output" / "dacao-gen.txt"
    if machine.is_file():
        sources.append({"kind": "machine_generated", "path": str(machine.relative_to(ROOT)),
                        "count": len(machine.read_text("utf-8").splitlines()), "sha256": digest(machine)})
    prose = []
    for path in (ROOT / "packages" / "write").rglob("*.md"):
        if "正文" in path.parts:
            prose.append(path)
    sources.append({"kind": "human_prose", "path": "packages/write/**/正文",
                    "count": len(prose), "sha256": digest(prose[0]) if prose else ""})
    gold = ROOT / "eval" / "gold.jsonl"
    if gold.is_file():
        sources.append({"kind": "gold", "path": "eval/gold.jsonl",
                        "count": len(gold.read_text("utf-8").splitlines()), "sha256": digest(gold)})
    ledger = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "sources": sources}

    # 写前过契约：台账是「数据从哪来、什么许可」的唯一凭据，字段漂移比缺数据更麻烦。
    import sys as _sys

    if str(ROOT) not in _sys.path:
        _sys.path.insert(0, str(ROOT))
    from contracts import guard

    guard("ledger", ledger)

    target = ROOT / "data" / "ledger.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(ledger, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
