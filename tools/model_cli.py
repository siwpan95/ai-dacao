#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""仓内已训练模型的命令行入口（外部进程可调用，只读、不改权重）。

两类模型分开服务，不混成"一个模型"：

| 子命令 | 模型 | 口径 |
|---|---|---|
| `classify` / `route` / `manifest` | quality 质量判定模型（判别式，金标门晋级） | 真实可用，JSON 稳定输出 |
| `generate` | `output/lm/` 的 0.5M smoke 语言模型 | **强制标 smoke，production_ready=false** |

    # 单条 / 批量（stdin 一行一条文本）
    python tools/model_cli.py classify --text "这段写得通顺。"
    printf '%s\n' '第一段' '第二段' | python tools/model_cli.py route

    # JSON 行协议（stdin 每行 {"text": "...", "id": 任意}）
    printf '%s\n' '{"id":1,"text":"..."}' | python tools/model_cli.py classify --jsonl

    # 语言模型（smoke，明确标注）；委托 tools/sample_lm.py，不复制采样逻辑
    python tools/model_cli.py generate --prompt "他推开门" --tokens 20

设计纪律：
- 模型目录走 `app.paths.quality_model_dir()` / `AI_DACAO_QUALITY_MODEL_DIR`，不烤盘符；
- peasy 实现从 `--peasy-src` / `PEASY_SRC` / 同级仓解析，和仓里其它工具同口径；
- 结构化输出一律 JSON（dict 的 repr 不是稳定协议，外部脚本消费会出错）；
- 既有链路不重写：LM 采样委托 `tools/sample_lm.py`，发现词表错配等硬断言复用它的实现。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.paths import quality_model_dir  # noqa: E402

SMOKE_WARNING = (
    "SMOKE MODEL：output/lm/ 是 CPU 流程验证产物（0.5M 参数、未过金标门），"
    "输出只可用于流程演示，不得作为生成质量结论或对外服务。"
)


def resolve_peasy_src(explicit: str | None) -> Path | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env = os.environ.get("PEASY_SRC")
    if env:
        candidates.insert(0, Path(env).expanduser())
    candidates.append(ROOT.parent / "peasy-ai" / "src")  # 同级放置即可，不写死盘符
    for path in candidates:
        if (path / "easy_ai" / "quality" / "facade.py").is_file():
            return path.resolve()
    return None


def make_service(peasy_src: str | None) -> Any:
    src = resolve_peasy_src(peasy_src)
    if src is None:
        print(
            "找不到 peasy-ai quality 实现：用 --peasy-src 指向独立仓 src 或设 PEASY_SRC",
            file=sys.stderr,
        )
        raise SystemExit(2)
    sys.path.insert(0, str(src))
    from easy_ai.quality.facade import QualityService  # noqa: E402

    model_dir = quality_model_dir()
    if not (model_dir / "current.pkl").is_file():
        print(
            f"没有可用质量模型：{model_dir}\n"
            "先跑 python tools/train_quality_local.py，或设 AI_DACAO_QUALITY_MODEL_DIR",
            file=sys.stderr,
        )
        raise SystemExit(3)
    service = QualityService(model_dir=str(model_dir))
    if not service.available:
        print(f"质量模型未就绪（词表/哈希不符？）：{model_dir}", file=sys.stderr)
        raise SystemExit(3)
    return service


def _emit(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


def cmd_quality(args: argparse.Namespace) -> int:
    service = make_service(args.peasy_src)
    if args.command == "manifest":
        # QualityService.manifest() 只从 meta.json 取字段，dataset_sha256 / metrics
        # 在仓内独立的 manifest.json 里。外部调用方要的是完整清单，优先读磁盘文件。
        disk = quality_model_dir() / "manifest.json"
        manifest = (
            json.loads(disk.read_text(encoding="utf-8"))
            if disk.is_file() else dict(service.manifest())
        )
        manifest["model_dir"] = str(quality_model_dir())
        manifest["source"] = "quality_model"
        manifest["loaded_version"] = service.version
        _emit(manifest)
        return 0

    if args.text is not None:
        texts = [args.text]
    elif args.jsonl:
        texts = []
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                _emit({"error": "INVALID_JSON", "detail": str(exc), "line": line[:120]})
                return 2
            if not isinstance(row, dict) or not isinstance(row.get("text"), str):
                _emit({"error": "MISSING_TEXT", "line": line[:120]})
                return 2
            texts.append((row.get("id"), row["text"]))
    else:
        texts = [line.rstrip("\n") for line in sys.stdin if line.strip()]

    for index, item in enumerate(texts):
        if isinstance(item, tuple):
            ident, text = item
        else:
            ident, text = index, item
        if args.command == "classify":
            result = service.classify(text)
        else:
            result = service.route(
                text, accept=args.accept, escalate=args.escalate
            )
        row: dict[str, Any] = {"id": ident, "text": text, "source": "quality_model"}
        row.update(result)
        _emit(row)
    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    candidates: list[Path] = []
    if args.checkpoint:
        candidates.append(Path(args.checkpoint).expanduser())
    if os.environ.get("AI_DACAO_LM_CHECKPOINT"):
        candidates.insert(0, Path(os.environ["AI_DACAO_LM_CHECKPOINT"]).expanduser())
    candidates += sorted((ROOT / "output" / "lm").glob("*/gpt-*.pt"))
    checkpoint = next((p.resolve() for p in candidates if p.is_file()), None)
    if checkpoint is None:
        print(
            "找不到 LM checkpoint：跑过 tools/train_lm.py 了吗？"
            "也可用 --checkpoint / AI_DACAO_LM_CHECKPOINT 指定",
            file=sys.stderr,
        )
        return 3

    # 委托现成采样脚本：词表哈希断言、id 映射、eos 处理都已在那里，复制只会漂移。
    command = [
        sys.executable, str(ROOT / "tools" / "sample_lm.py"),
        "--checkpoint", str(checkpoint),
        "--prompt", args.prompt,
        "--count", str(args.count),
        "--tokens", str(args.tokens),
        "--temperature", str(args.temperature),
        "--top-k", str(args.top_k),
        "--seed", str(args.seed),
        "--json",
    ]
    env = dict(os.environ)
    env.setdefault("PYTHONPATH", str(ROOT / "packages" / "paixu"))
    done = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True)
    if done.returncode != 0:
        sys.stderr.write(done.stderr)
        return done.returncode
    try:
        rows = json.loads(done.stdout)
    except json.JSONDecodeError:
        print(f"sample_lm.py 输出不是 JSON：{done.stdout[:200]}", file=sys.stderr)
        return 4

    payload = {
        "status": "smoke",
        "production_ready": False,
        "warning": SMOKE_WARNING,
        "model": {
            "checkpoint": str(checkpoint),
            "family": "char-gpt",
            "params": "0.5M",
            "gold_gate": "not_applicable",
        },
        "samples": rows,
    }
    _emit(payload)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    manifest = sub.add_parser("manifest", help="质量模型清单（版本/指标/词表口径）")
    manifest.add_argument("--peasy-src", default=None, help="peasy-ai 的 src 目录（默认同级仓 / PEASY_SRC）")
    classify = sub.add_parser("classify", help="质量判定：good/bad + 置信度")
    route = sub.add_parser("route", help="路由判定：fast_accept / escalate / reject")
    for child in (classify, route):
        child.add_argument("--text", default=None, help="单条文本；不给则从 stdin 逐行读")
        child.add_argument("--jsonl", action="store_true", help="stdin 每行 JSON：{\"id\":..,\"text\":..}")
        child.add_argument("--peasy-src", default=None, help="peasy-ai 的 src 目录（默认同级仓 / PEASY_SRC）")
    route.add_argument("--accept", type=float, default=None, help="覆盖 accept 阈值")
    route.add_argument("--escalate", type=float, default=None, help="覆盖 escalate 阈值")
    generate = sub.add_parser("generate", help="LM 续写（smoke，输出强制标注）")
    generate.add_argument("--prompt", default="")
    generate.add_argument("--count", type=int, default=1)
    generate.add_argument("--tokens", type=int, default=60)
    generate.add_argument("--temperature", type=float, default=0.9)
    generate.add_argument("--top-k", type=int, default=40)
    generate.add_argument("--seed", type=int, default=7)
    generate.add_argument("--checkpoint", default=None, help="默认自动发现 output/lm/*/gpt-*.pt")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "generate":
        return cmd_generate(args)
    return cmd_quality(args)


if __name__ == "__main__":
    raise SystemExit(main())
