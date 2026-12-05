#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""契约冒烟：六个方法各打一次，两种 transport 都跑，断言返回字段齐。

    python tools/contract_smoke.py                      # 默认 in_process
    python tools/contract_smoke.py --transport both     # 进程内 + stdio，比对字段
    AI_DACAO_QUALITY_TRANSPORT=stdio python tools/contract_smoke.py

判定原则：
- **字段必须齐**，不比较具体数值（模型换了数值就变，字段漂移才是契约问题）；
- `train` 用不存在的数据集调用，**期望报错**——能报错说明端口签名对、异常传播对；
- 两种 transport 的字段集合必须完全相同，不同即失败。

退出码：0 全过 / 1 有失败。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.paths import quality_model_dir

MODEL_DIR = quality_model_dir(ROOT)

REQUIRED = {
    "manifest": {"schema", "model_version", "labels", "tokenizer"},
    "classify": {"label", "confidence", "model_version"},
    "route": {"action", "backend"},
    "review": {"samples", "counts"},
    "select": {"selected", "counts", "path"},
}


def _check(name: str, payload: dict, failures: list[str]) -> None:
    missing = REQUIRED[name] - set(payload)
    if missing:
        failures.append(f"{name}: 缺字段 {sorted(missing)}")


def run_one(transport: str) -> tuple[dict, list[str]]:
    import os

    from adapters import InProcQuality, StdioQuality

    failures: list[str] = []
    seen: dict[str, list[str]] = {}

    quality = (StdioQuality(model_dir=str(MODEL_DIR)) if transport == "stdio"
               else InProcQuality(model_dir=str(MODEL_DIR)))

    # manifest
    payload = quality.manifest()
    _check("manifest", payload, failures)
    seen["manifest"] = sorted(payload)

    # classify
    payload = quality.classify("春天来了，院子里的玉兰开得很安静。")
    _check("classify", payload, failures)
    seen["classify"] = sorted(payload)

    # route
    payload = quality.route("春天来了，院子里的玉兰开得很安静。")
    _check("route", payload, failures)
    seen["route"] = sorted(payload)

    # review
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "rows.jsonl"
        rows = [{"text": "春天来了，院子里的玉兰开得很安静。", "label": "good"},
                {"text": "春天院子玉兰开安静风过花瓣落石阶", "label": "bad"}]
        path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")

        payload = quality.review(path=str(path))
        _check("review", payload, failures)
        seen["review"] = sorted(payload)

        # select
        out = pathlib.Path(tmp) / "out"
        payload = quality.select(str(pathlib.Path(tmp)), str(out))
        _check("select", payload, failures)
        seen["select"] = sorted(payload)

    # train：期望报错（数据集不存在）
    try:
        quality.train(str(ROOT / "data" / "__missing__.jsonl"), {"epochs": 1})
        failures.append("train: 传不存在的数据集却成功返回")
    except Exception as exc:  # noqa: BLE001 - 期望异常
        seen["train"] = sorted({type(exc).__name__})

    quality.close()
    return seen, failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--transport", choices=("in_process", "stdio", "both"), default=None)
    args = parser.parse_args()

    # 依赖前置检查：缺 easy_ai 时给可操作提示，不要抛裸 Traceback。
    # 2026-12-05〔本机 @SIWPAN〕实测：E:/Python314 未装 peasy-ai 时，
    # 脚本直接 ModuleNotFoundError（堆栈停在 adapters/quality_inproc.py），
    # 看不出「装什么、装到哪」。契约冒烟本身没问题 —— 带上
    # PYTHONPATH=<peasy-ai>/src 即可全通过，所以这里只补提示，不改逻辑。
    try:
        import easy_ai  # noqa: F401
    except ModuleNotFoundError:
        print(
            "缺 easy_ai（peasy-ai 未装到当前解释器）。三种修法任选：\n"
            "  1) pip install -e <PEASY_SRC>            # 推荐，装完直接跑本脚本\n"
            "  2) pip install -e \".[peasy]\"             # 在仓根装 extra（拉 PyPI 版）\n"
            "  3) PYTHONPATH=<PEASY_SRC> python tools/contract_smoke.py   # 不装，临时挂路径\n"
            "其中 <PEASY_SRC> 是 peasy-ai 独立仓的 src 目录。",
            file=sys.stderr,
        )
        return 2

    targets = (["in_process", "stdio"] if args.transport == "both"
               else [args.transport] if args.transport else [None])
    results = {}
    all_failures: list[str] = []

    for target in targets:
        if target:
            import os

            os.environ["AI_DACAO_QUALITY_TRANSPORT"] = target
        # 通过 wiring 走一遍，验证「配置 → 实现」这条链，而不是直接 new 适配器
        from app.wiring import build_quality

        mode = build_quality(str(MODEL_DIR)).transport
        try:
            seen, failures = run_one(mode)
        except Exception as exc:  # noqa: BLE001
            all_failures.append(f"{mode}: 冒烟中断 {type(exc).__name__}: {exc}")
            continue
        results[mode] = seen
        all_failures.extend(f"{mode}/{item}" for item in failures)
        print(f"[{mode}] 六个方法：{', '.join(sorted(seen))}")

    if len(results) == 2 and "in_process" in results and "stdio" in results:
        for name in REQUIRED:
            left = results["in_process"].get(name)
            right = results["stdio"].get(name)
            if left != right:
                all_failures.append(f"{name}: 两种 transport 字段不一致 {left} vs {right}")

    if all_failures:
        for item in all_failures:
            print(f"  FAIL {item}")
        print(f"\n{len(all_failures)} 项失败")
        return 1
    print("\n全部通过：六个方法字段齐，两种 transport 一致")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
