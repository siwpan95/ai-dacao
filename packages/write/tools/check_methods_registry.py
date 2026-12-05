"""METHODS.md 注册表门禁：引用的路径必须真实存在。

为什么需要：注册表一旦指向不存在的文件，比没有注册表更坏 ——
读者按图索骥扑空，久而久之没人再信它。本脚本把「文档与实现同步」
变成机械可检的 ERROR，而不是靠人自觉。

规则（宁严不宽）：
- 只认「以 .md/.py/.sh/.json 结尾、不含空格」的路径片段；
- 允许两种相对根：`packages/write/`（包内）与仓根（引用 `docs/` 等）；
- 代码块里以 `python `/`bash ` 开头的命令，先剥前缀再取路径；
- 允许显式豁免：路径后紧跟 `#registry-ignore` 的行跳过。

用法：
    python tools/check_methods_registry.py            # 人读
    python tools/check_methods_registry.py --json     # 机读
退出码：0 全在 / 1 有缺失 / 2 注册表不存在
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WRITE = os.path.dirname(HERE)          # packages/write
REPO = os.path.dirname(os.path.dirname(WRITE))  # 仓根
METHODS_DIR = os.path.join(REPO, "packages", "methods")  # 方法论库（2026-12-05 上提）

PATH_RE = re.compile(r"(?:[\w\u4e00-\u9fff.\-]+/)+[\w\u4e00-\u9fff.\-]+\.(?:md|py|sh|json)")
CMD_PREFIX = re.compile(r"^(?:python3?|bash|sh|node|npm run)\s+")


def normalize(fragment: str) -> str:
    return CMD_PREFIX.sub("", fragment.strip())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--registry", default=os.path.join(METHODS_DIR, "METHODS.md"))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if not os.path.isfile(args.registry):
        print(f"注册表不存在：{args.registry}", file=sys.stderr)
        return 2

    text = open(args.registry, encoding="utf-8").read()
    found: dict[str, bool] = {}
    for line in text.splitlines():
        if "#registry-ignore" in line:
            continue
        # 代码块里的行可能带命令前缀；先按整行找路径，再逐个归一化
        for m in PATH_RE.finditer(line):
            raw = normalize(m.group(0))
            if not raw or raw.endswith("//"):
                continue
            found[raw] = found.get(raw, False) or any(
                os.path.exists(os.path.join(base, raw)) for base in (METHODS_DIR, WRITE, REPO)
            )

    missing = sorted(p for p, ok in found.items() if not ok)
    payload = {
        "registry": args.registry,
        "referenced": len(found),
        "missing": missing,
        "ok": not missing,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"METHODS 注册表 · 引用路径 {len(found)} 个 · 缺失 {len(missing)} 个")
        for path in missing:
            print(f"  ERROR 找不到：{path}")
        print("结论：" + ("PASS" if not missing else "FAIL（文档指向不存在的文件）"))
    return 0 if not missing else 1


if __name__ == "__main__":
    raise SystemExit(main())
