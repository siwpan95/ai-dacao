"""selected 的多文件读写。

template 与 skeleton 两种生成模式各自产出、各自分档，所以 `selected.jsonl`
不能只有一个 —— 后跑的模式会把前一个的证据覆盖掉（实测：跑一次 template，
20 条骨架证据全没了，`adjusted_shapes` 又回到 0）。

约定：
- `selected.jsonl`            template 模式的产物（保持旧名，兼容脚本）
- `selected-skeleton.jsonl`   skeleton 模式的产物
- 下游（adopt / feedback / evolve / audit）读**并集**，按 id 去重
"""
from __future__ import annotations

import json
from pathlib import Path

ROLE_RANK = {"accept": 3, "top": 2, "audit": 1, "negative": 0}


def paths(out: Path) -> list[Path]:
    """out 下所有 selected 文件。只扫第一层，staging 子目录里的不算。"""
    return sorted(Path(out).glob("selected*.jsonl"))


def path_for(out: Path, mode: str) -> Path:
    """某种模式该写哪个文件。template 用旧名，其余加后缀。"""
    out = Path(out)
    return out / ("selected.jsonl" if mode == "template" else f"selected-{mode}.jsonl")


def load(out: Path) -> list[dict]:
    """读并集并按 id 去重，保留角色优先级最高的一条（同级取 ts 最新）。"""
    best: dict[str, dict] = {}
    anonymous: list[dict] = []
    for path in paths(out):
        for line in path.read_text("utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            key = str(row.get("id") or "")
            if not key:
                anonymous.append(row)
                continue
            current = best.get(key)
            if current is None:
                best[key] = row
                continue
            rank = (ROLE_RANK.get(str(row.get("role")), -1), str(row.get("ts") or ""))
            old = (ROLE_RANK.get(str(current.get("role")), -1), str(current.get("ts") or ""))
            if rank > old:
                best[key] = row
    return list(best.values()) + anonymous


def save(out: Path, mode: str, rows: list[dict]) -> Path:
    target = path_for(out, mode)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )
    return target


def update(out: Path, item_id: str, **changes) -> dict:
    """在并集里找 id，只改**它所在文件**的那一行，其余不动。

    不能统一写 `selected.jsonl`：那条记录可能在 `selected-skeleton.jsonl` 里，
    写到另一个文件等于复制出一条重复记录，而原记录还停在旧角色。
    """
    for path in paths(out):
        lines = [line for line in path.read_text("utf-8").splitlines() if line.strip()]
        hit = None
        rewritten = []
        for line in lines:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                rewritten.append(line)
                continue
            if str(row.get("id") or "") == item_id:
                row.update(changes)
                hit = row
            rewritten.append(json.dumps(row, ensure_ascii=False))
        if hit is not None:
            path.write_text("\n".join(rewritten) + "\n", encoding="utf-8")
            return {"found": True, "path": str(path), "row": hit}
    return {"found": False}
