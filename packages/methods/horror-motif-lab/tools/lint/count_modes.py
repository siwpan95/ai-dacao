"""统计三十二母题总表的 Mode / 轴 / 组分布。

用途：回答「母题库是不是偏 horror」——不靠印象，靠数表。
输出各 Mode 条数、各轴条数、以及「没有任何母题覆盖的品类缺口」提示。

用法：
    python tools/lint/count_modes.py
    python tools/lint/count_modes.py --json
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TABLE = os.path.join(ROOT, "docs", "15_三十二母题总表.md")

ROW = re.compile(r"^\|\s*(\d+)\s*\|\s*`([^`]+)`\s*\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--table", default=TABLE)
    args = ap.parse_args()

    if not os.path.isfile(args.table):
        print(f"找不到总表：{args.table}", file=sys.stderr)
        return 2

    rows = []
    for line in open(args.table, encoding="utf-8"):
        m = ROW.match(line)
        if not m:
            continue
        idx, mid, name, group, axis, layer, info, ei, mode, status = [x.strip() for x in m.groups()]
        if not mid or mid == "id":
            continue
        rows.append({
            "id": mid, "name": name, "group": group, "axis": axis,
            "layer": layer, "info": info, "mode": mode, "status": status,
        })

    if not rows:
        print("没解析到母题行（表格格式可能变了）", file=sys.stderr)
        return 2

    modes = collections.Counter(r["mode"] for r in rows)
    groups = collections.Counter(r["group"] for r in rows)
    layers = collections.Counter(r["layer"] for r in rows)

    # 「主 Mode」可能写成 horror→drama 这种迁移形式，取首段计入主类
    primary = collections.Counter(r["mode"].split("→")[0].strip() for r in rows)

    payload = {
        "total": len(rows),
        "modes_raw": dict(modes),
        "modes_primary": dict(primary),
        "groups": dict(sorted(groups.items())),
        "layers": dict(layers),
        "horror_share": round(primary.get("horror", 0) / len(rows), 3),
    }

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"母题总数 {len(rows)}")
        print("主 Mode 分布：", dict(primary.most_common()))
        print(f"horror 占比：{payload['horror_share']:.0%}")
        print("组分布：", dict(sorted(groups.items())))
        print("层分布：", dict(layers))
        print()
        # 品类矩阵要求的最小覆盖：关系 / 身份 两维
        axis_text = " ".join(r["axis"] for r in rows)
        for need in ("依赖", "归属", "合法性", "身份", "配不配", "属于哪"):
            hit = need in axis_text
            print(f"  {'✅' if hit else '❌'} 轴覆盖：{need}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
