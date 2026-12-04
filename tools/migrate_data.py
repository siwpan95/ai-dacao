#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据契约的检查与迁移。

    python tools/migrate_data.py --check     # 只报问题，不改文件
    python tools/migrate_data.py --apply     # 能补的补，不能补的说清楚

设计取舍：**不做「猜默认值」的迁移**。
现有 7 类文件实测全部通过校验，没有字段缺失；将来真缺字段时，
`--apply` 只补能从其它字段**无损推导**的值（例如 manifest.sha256 可由文件重算），
推不出来的就报「需人工决定」，而不是塞一个看起来合理的假值。
伪造默认值比报错危险：它会让契约检查永远通过，而数据其实是错的。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from contracts import KINDS, validate_file  # noqa: E402

# kind -> 路径（相对仓根）；顺序即报告顺序
TARGETS = {
    "dataset": "data/train.jsonl",
    "dataset-manifest": "data/manifest.json",
    "label": "output/labels/quality.jsonl",
    "selected": "output/pipeline/selected.jsonl",
    "ledger": "data/ledger.json",
    "pipeline-state": "output/pipeline/state.json",
}

OPTIONAL = {
    "report": "output/eval",  # 目录，按需扫
}


def _count(path: pathlib.Path) -> int:
    if not path.is_file():
        return 0
    if path.suffix == ".jsonl":
        return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    return 1


def check() -> int:
    total = 0
    print(f"{'契约':<20}{'文件':<42}{'条数':>6}{'问题':>6}")
    for kind, rel in TARGETS.items():
        path = ROOT / rel
        if not path.is_file():
            print(f"{kind:<20}{rel:<42}{'-':>6}{'缺失':>6}")
            total += 1
            continue
        problems = validate_file(kind, path, limit=5)
        total += len(problems)
        flag = "OK" if not problems else str(len(problems))
        print(f"{kind:<20}{rel:<42}{_count(path):>6}{flag:>6}")
        for item in problems[:3]:
            print(f"    {item}")

    report_dir = ROOT / OPTIONAL["report"]
    reports = sorted(report_dir.glob("*.json")) if report_dir.is_dir() else []
    for path in reports:
        problems = validate_file("report", path, limit=3)
        total += len(problems)
        print(f"{'report':<20}{str(path.relative_to(ROOT)):<42}{1:>6}{('OK' if not problems else len(problems)):>6}")
        for item in problems[:3]:
            print(f"    {item}")
    if not reports:
        print(f"{'report':<20}{'(暂无落盘报告)':<42}{0:>6}{'-':>6}")

    print(f"\n合计问题 {total} 条")
    return 0 if total == 0 else 1


def apply() -> int:
    """只做无损补齐：目前唯一可推导的是 dataset-manifest 的 sha256 与 counts。"""
    changed = 0
    manifest_path = ROOT / TARGETS["dataset-manifest"]
    data_path = ROOT / TARGETS["dataset"]
    if data_path.is_file() and manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        rows = [json.loads(line) for line in data_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        expect_sha = hashlib.sha256(data_path.read_bytes()).hexdigest()[:16]
        expect_counts = {split: sum(r.get("split") == split for r in rows) for split in ("train", "val", "test")}
        if manifest.get("sha256") != expect_sha or manifest.get("counts") != expect_counts:
            backup = manifest_path.with_suffix(".json.bak")
            backup.write_bytes(manifest_path.read_bytes())
            manifest["sha256"] = expect_sha
            manifest["counts"] = expect_counts
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"已更新 {manifest_path.name}（备份 {backup.name}）")
            changed += 1

    problems = 0
    for kind, rel in TARGETS.items():
        path = ROOT / rel
        if not path.is_file():
            continue
        issues = [p for p in validate_file(kind, path, limit=5)]
        if issues:
            problems += len(issues)
            print(f"[需人工决定] {rel}：{issues[0]}")
    if problems:
        print(f"\n{problems} 条问题无法自动迁移 —— 需要明确默认值或改数据，脚本不猜。")
        return 1
    print(f"\n迁移完成：改动 {changed} 个文件；其余契约已满足。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    return check() if args.check else apply()


if __name__ == "__main__":
    raise SystemExit(main())
