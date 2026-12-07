"""write 服务：资产索引 / 引用问答 / 校验。"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from cordis import Service

# write 已于 2026-12-07 解绑 submodule，独立成仓：不注册、不挂 .gitmodules，
# 仅靠约定相对位置 ../ai-dacao-write 自愈发现彼此（不烤盘符）。
WRITE_REPO_NAME = "ai-dacao-write"
WRITE_REPO_URL = "https://gitee.com/siwpan98/ai-dacao-write.git"


def _looks_like_write_repo(path: Path) -> bool:
    return (path / "PKM").is_dir() or (path / "package.json").is_file()


def locate_write_root(repo_root: Path, config_root: str | None = None) -> Path:
    """定位 write 独立仓。

    候选顺序：
      1. 显式配置（cordis.yml write.root）
      2. 环境变量 AI_DACAO_WRITE_PATH
      3. 约定相对位置 <repo>/../ai-dacao-write（正解）
      4. 旧 submodule 位置 <repo>/packages/write（回退，内容可能陈旧）
    全部落空时自愈：向约定位置从 origin clone 一次。
    """
    candidates: list[Path] = []
    if config_root:
        candidates.append(repo_root / config_root)
    env_root = os.environ.get("AI_DACAO_WRITE_PATH")
    if env_root:
        candidates.append(Path(env_root))
    canonical = repo_root.parent / WRITE_REPO_NAME
    candidates.append(canonical)
    candidates.append(repo_root / "packages" / "write")
    for c in candidates:
        if _looks_like_write_repo(c):
            return c.resolve()
    if shutil.which("git"):
        print(f"[write] ../{WRITE_REPO_NAME} 不存在，正在从 origin 自愈 clone …",
              file=sys.stderr)
        subprocess.run(["git", "clone", WRITE_REPO_URL, str(canonical)], check=False)
        if _looks_like_write_repo(canonical):
            return canonical.resolve()
    raise FileNotFoundError(
        f"write 独立仓未找到：期望相对路径 ../{WRITE_REPO_NAME}；"
        f"可设 AI_DACAO_WRITE_PATH 或手动 git clone {WRITE_REPO_URL}"
    )


class WriteService(Service):
    def __init__(self, ctx, config=None):
        super().__init__(ctx, "write")
        base = Path(__file__).resolve().parents[2]
        self.root = locate_write_root(base, (config or {}).get("root"))

    def summary(self) -> dict:
        # 索引缓存 2026-12-05 起落 output/pkm/（PKM/ 只放知识资产）；旧路径保留回退。
        # 2026-12-06：write 拆为 submodule 后，**全新 clone 既无缓存也无旧索引**
        # （output/ 被 ignore），此处不再抛 FileNotFoundError，而是返回空摘要并给提示。
        cache = self.root / "output" / "pkm" / "index.json"
        legacy = self.root / "PKM" / "index.json"
        for path in (cache, legacy):
            if path.is_file():
                return json.loads(path.read_text("utf-8")).get("summary", {})
        return {"docs": 0, "total_links": 0,
                "_hint": "索引未建立：在 write 独立仓（../ai-dacao-write）下跑 npm run pkm:build"}

    def kb(self, query: str) -> str:
        result = subprocess.run(
            [sys.executable, "tools/kb_ask.py", query],
            cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return result.stdout.strip()

    # 档位 → 检查器集合（与 write/tools/plugins/30-cli.mjs 的 LEVELS 同源）
    LEVELS = ("fast", "deep", "hygiene", "all")

    def _node(self) -> str:
        return shutil.which("node") or shutil.which("node.exe") or "node"

    def full_check(self, level: str = "fast") -> dict:
        """跑 write 工具链的检查。

        level：
          fast    内容门（默认，约 7.5 s），进 pipeline 的 gate
          deep    dse 叙事包三道门（约 11 s，node 启动占 3 s）
          hygiene 双端 git 同步（约 9 s）
          all     全量（约 21 s），CI 与手动检查用

        直接调 node 而不走 `npm run`：npm 只是壳，多一层进程与脚本解析，
        Windows 上实测多 0.6–1 s，且把「脚本名」变成第二处真理源。
        """
        if level not in self.LEVELS:
            raise ValueError(f"未知档位：{level}（可用：{'/'.join(self.LEVELS)}）")
        args = [self._node(), "tools/host.mjs", "check"]
        if level != "all":
            args += ["--level", level]
        result = subprocess.run(
            args, cwd=self.root, capture_output=True, text=True,
            encoding="utf-8", errors="replace",
        )
        output = (result.stdout or "") + (result.stderr or "")
        tail = output.strip().splitlines()[-3:]
        ok = result.returncode == 0 and "错误 0" in output and "PASS" in output
        return {"ok": ok, "level": level, "returncode": result.returncode, "tail": tail}

    def check_world(self) -> str:
        result = subprocess.run(
            [sys.executable, "tools/checkers/world_bible_check.py", "--human"],
            cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return result.stdout.strip()
