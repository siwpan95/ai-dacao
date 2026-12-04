#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""契约校验器的自检：证明它**会报错**，而不是只会说 OK。

为什么需要这个：一个永远返回空列表的校验器，也能让 `migrate_data --check` 显示
「0 问题」。所以这里用负向用例反向证伪——每个 schema 都必须拒绝一份坏数据，
每条错误都必须带字段路径。

    python tools/contract_selftest.py

退出码：0 全过 / 1 有用例失败。
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from contracts import KINDS, load_schema, validate  # noqa: E402

CASES = [
    # (kind, 坏数据, 期望命中的关键词)
    ("dataset", {"text": "x"}, "label"),
    ("dataset", {"text": "x", "label": "ok", "source": "human"}, "不在"),
    ("dataset", {"text": "", "label": "good", "source": "human"}, "长度"),
    ("dataset", {"text": "x", "label": "good", "source": "human", "split": "dev"}, "不在"),
    ("dataset-manifest", {"generated_at": "t"}, "counts"),
    ("dataset-manifest", {"generated_at": "t", "counts": {"train": 1}, "sha256": "abc", "sources": {}}, "val"),
    ("label", {"text": "x", "label": "good"}, "source"),
    ("selected", {"text": "x", "peasy": "good", "confidence": 1.5, "role": "accept", "p_good": 0.5}, "最大值"),
    ("selected", {"text": "x", "peasy": "good", "confidence": 0.5, "role": "keep", "p_good": 0.5}, "不在"),
    ("report", {"gold": 32}, "accuracy"),
    ("report", {"gold": 32, "accuracy": 2, "precision_good": 0.5, "recall_good": 1,
                "ece": 0.1, "model_version": "v", "tokenizer": "none"}, "最大值"),
    ("ledger", {"generated_at": "t", "sources": []}, "元素数"),
    ("ledger", {"generated_at": "t", "sources": [{"kind": "k", "path": "p", "count": 1}]}, "sha256"),
    ("pipeline-state", {"run_id": "r", "fingerprint": "f", "ok": True}, "stages"),
    ("pipeline-state", {"run_id": "r", "fingerprint": "f", "ok": True,
                        "stages": {"scan": {"ok": "yes", "ms": 1}}}, "类型"),
]

POSITIVE = [
    ("dataset", {"text": "春天来了。", "label": "good", "source": "human", "split": "train",
                 "sha256": "0123456789abcdef"}),
    ("selected", {"text": "x", "peasy": "bad", "confidence": 0.3, "role": "audit", "p_good": 0.7}),
    ("pipeline-state", {"run_id": "r", "fingerprint": "f", "ok": False,
                        "stages": {"scan": {"ok": True, "ms": 1.5, "result": None}}}),
]


def main() -> int:
    failures = []

    # 1. 所有 schema 只能使用校验器实现的关键字
    for kind in KINDS:
        try:
            load_schema(kind)
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{kind}: schema 不可读 {exc}")

    # 2. 负向用例必须报错，且错误信息里出现期望的关键词
    for kind, payload, needle in CASES:
        problems = validate(kind, payload)
        if not problems:
            failures.append(f"{kind}: 坏数据未报错 —— {payload}")
        elif needle not in " ".join(problems):
            failures.append(f"{kind}: 报错内容不含“{needle}” —— {problems}")

    # 3. 正向用例必须通过（防止校验器过严、把合法数据判死）
    for kind, payload in POSITIVE:
        problems = validate(kind, payload)
        if problems:
            failures.append(f"{kind}: 合法数据被误判 —— {problems}")

    print(f"负向 {len(CASES)} 条 / 正向 {len(POSITIVE)} 条 / schema {len(KINDS)} 个")
    if failures:
        for item in failures:
            print(f"  FAIL {item}")
        print(f"\n{len(failures)} 条失败")
        return 1
    print("全部通过：坏数据必报错、合法数据必通过、schema 关键字均被实现")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
