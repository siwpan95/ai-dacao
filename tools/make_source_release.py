"""打「只含源码」的发布包：排除重资产（write 正文）与归档（bundles）。

为什么要这个脚本：`git tag` 是**整仓快照**，不认目录；但 release 附件可以只放源码。
本仓 149MB 里约 141MB 是 write 的作品内容，源码只有约 12MB ——
拿整仓发给别人，等于让别人下载一整套小说。

白名单原则：**能复现系统的最小集合**
  - 核心：app / adapters / ports / contracts / stack / main.py
  - 引擎：packages/paixu
  - 方法论：packages/methods（骨架/零件/母题/润色，含各自的 SKILL 与工具）
  - write 的**源码部分**：tools / PKM 骨架 / 配置（不含任何作品正文）
  - 数据与评测：data / eval（训练与金标，可复现）
  - 依赖与文档：vendor（词表）/ docs
  - 顶层元文件：README / LICENSE / CHANGELOG / pyproject / agent.contract.yml

排除：packages/write 的作品目录、审校报告、其他项目归档；bundles（旧仓回退包）；
      output（产物）；packages/peasy-ai（未跟踪）。

用法：
    python tools/make_source_release.py --dry-run
    python tools/make_source_release.py --tag v1.1.0 --out dist/
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

INCLUDE = [
    # 顶层元文件
    ".gitignore", "CHANGELOG.md", "HANDOFF.md", "LICENSE", "README.md",
    "THIRD_PARTY_NOTICES.md", "agent.contract.yml", "main.py", "pyproject.toml",
    # 核心
    "app", "adapters", "ports", "contracts", "stack",
    # 引擎与方法论
    "packages/paixu", "packages/methods",
    # write 的源码部分（**不含任何作品正文**）
    "packages/write/tools",
    # PKM 只带方法论级内容：原子笔记/登记表；不含 MOC/全库地图（那是作品目录结构）
    "packages/write/PKM/00-原子笔记", "packages/write/PKM/02-索引",
    "packages/write/PKM/README.md",
    "packages/write/package.json", "packages/write/package-lock.json",
    "packages/write/requirements.txt", "packages/write/cli.py",
    "packages/write/README.md", "packages/write/LICENSE",
    "packages/write/CHANGELOG.md", "packages/write/ABSORPTION.md",
    "packages/write/.gitignore", "packages/write/.gitattributes",
    # 数据与评测
    "data", "eval",
    # 依赖与文档
    "vendor", "docs",
]

EXCLUDED_NOTE = [
    "packages/write/<作品目录>  —— 正文/设定，重资产主体（约 100MB）",
    "packages/write/PKM/01-MOC  —— 作品内容地图（只含目录结构，但仍属内容元数据）",
    "packages/write/审校报告    —— 检查产物",
    "packages/write/output      —— 构建产物",
    "bundles/                   —— 旧仓 git bundle 回退源（46MB）",
    "packages/peasy-ai/         —— 未纳入本仓跟踪",
]


def tracked_count(ref: str, path: str) -> int:
    out = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", ref, "--", path],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    return len([x for x in out.stdout.splitlines() if x.strip()])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="HEAD", help="要打包的 ref（tag 或分支）")
    ap.add_argument("--out", default="dist", help="输出目录")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    missing = [p for p in INCLUDE if tracked_count(args.tag, p) == 0]
    if missing:
        print(f"白名单里有不存在的路径：{missing}", file=sys.stderr)
        return 2

    total_files = sum(tracked_count(args.tag, p) for p in INCLUDE)
    name = f"ai-dacao-src-{args.tag}.zip"
    out_dir = os.path.join(ROOT, args.out)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, name)
    if os.path.exists(out_path):
        os.remove(out_path)

    # `-c core.autocrlf=false`：本机 autocrlf=true 时 git archive 会把文本转 CRLF，
    # 解压后包内文件与仓库字节不一致 —— 模板包自检会因「含 CRLF + 字符数漂移」直接 FAIL。
    cmd = ["git", "-c", "core.autocrlf=false", "archive", "--format=zip",
           f"--prefix=ai-dacao-{args.tag}/",
           "-o", out_path, args.tag, "--"] + INCLUDE
    if not args.dry_run:
        res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                             encoding="utf-8", errors="replace")
        if res.returncode != 0:
            print(f"git archive 失败：{res.stderr.strip()}", file=sys.stderr)
            return 1

    size = os.path.getsize(out_path) if os.path.exists(out_path) else 0
    payload = {
        "tag": args.tag,
        "files": total_files,
        "zip": os.path.relpath(out_path, ROOT) if size else "(dry-run)",
        "size_mb": round(size / 1048576, 2) if size else None,
        "excluded": EXCLUDED_NOTE,
    }

    if args.json:
        print(__import__("json").dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"源码发布包 · ref={args.tag}")
    print(f"  纳入文件 {total_files} 个")
    if size:
        print(f"  产出 {payload['zip']}（{payload['size_mb']} MB）")
    else:
        print("  （dry-run：未写文件）")
    print("  已排除：")
    for line in EXCLUDED_NOTE:
        print(f"    - {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
