#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pkm_cli.py —— PKM 索引器 · 统一命令行入口
================================================================================
子命令
------
  build     扫描全仓 → 重建索引缓存 + 图谱 + MOC
  search    全文检索（中文二元组切分，零三方依赖）
  links     查某文档的出链 / 入链
  graph     输出图谱统计（JSON）
  doctor    环境自检

退出码：0 正常 ／ 1 有问题 ／ 2 协议或参数故障
（与全仓检查器协议一致，便于进 CI 与闸门。）

作者：WorkBuddy ｜ 2026-11-13
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from graph import (  # noqa: E402
    build_graph, is_generated, load_genre_clusters, load_project_links,
    load_topic_dimensions, render_broken, render_genre_clusters, render_moc,
    render_orphans, render_project_moc, render_topic_map, replace_block,
    write_graph, write_text,
)
from indexer import build_index, search, write_index  # noqa: E402
from scanner import decode  # noqa: E402


def _root(args: list[str]) -> str:
    """仓根：优先 --root，其次第一个位置参数，最后取脚本上级目录。"""
    if "--root" in args:
        i = args.index("--root")
        if i + 1 < len(args):
            return os.path.abspath(args[i + 1])
    for a in args:
        if not a.startswith("-") and os.path.isdir(a):
            return os.path.abspath(a)
    return os.path.abspath(os.path.join(HERE, "..", ".."))


def _out(root: str, name: str) -> str:
    """产物落点：知识资产进 PKM/，**纯缓存 index.json 进 output/pkm/**。

    为什么分开（2026-12-05）：index.json 28MB、10 秒可重建、本就不入库；
    放在内容目录里会让「PKM 是纯内容知识库」这个口径名不副实。
    graph.json / MOC / 清单仍是入库知识资产，留在 PKM/。
    """
    if name == "index.json":
        target = os.path.join(root, "output", "pkm")
        os.makedirs(target, exist_ok=True)
        return os.path.join(target, name)
    return os.path.join(root, "PKM", name)


def cmd_build(args: list[str]) -> int:
    """
    重建全部产物。

    **两阶段（自举收敛）**
    ------------------
    项目级 MOC 是**自己也要被索引**的知识节点 —— 第一轮扫描时它还不存在，
    所以第一轮生成的 MOC 不会被计入图谱。必须再跑一轮才能收敛：

        第一轮：扫描 → 生成 MOC（MOC 尚不存在）
        第二轮：重扫（含 MOC）→ 重生成 MOC → 图谱/清单收敛

    故此处**固定跑两轮**并以第二轮结果为准 —— 保证「同一输入同一结果」，
    避免出现「跑一次和跑两次结果不同」的非确定性。
    """
    root = _root(args)
    print(f"[pkm] 仓根：{root}", file=sys.stderr)

    # ---------- 第一轮：生成项目 MOC（骨架） ----------
    g1 = build_graph(root)
    moc_count = _write_project_mocs(root, g1)
    print(f"[pkm] 项目 MOC（第一轮）：{moc_count} 份", file=sys.stderr)

    # ---------- 第二轮：重扫（含 MOC）→ 重生成 → 收敛 ----------
    g = build_graph(root)
    moc_count = _write_project_mocs(root, g)
    print(f"[pkm] 项目 MOC（第二轮，收敛）：{moc_count} 份", file=sys.stderr)

    # ---------- 跨项目 MOC 的登记表驱动区块（题材簇） ----------
    if _update_cross_moc(root, g):
        print("[pkm] 跨项目 MOC：题材簇区块已按登记表更新", file=sys.stderr)

    # ---------- 专题 MOC 的登记表驱动区块（全仓文档地图） ----------
    topic_n = _update_topic_mocs(root, g)
    if topic_n:
        print(f"[pkm] 专题 MOC：{topic_n} 份文档地图已按登记表更新", file=sys.stderr)

    gp, gsize = write_graph(g, _out(root, "graph.json"))
    print(f"[pkm] 图谱（入库）：{gp}（{gsize} 字节）", file=sys.stderr)

    mp, msize = write_text(render_moc(g), _out(root, "MOC-全库.md"))
    print(f"[pkm] MOC：{mp}（{msize} 字节）", file=sys.stderr)

    op, osize = write_text(render_orphans(g), _out(root, "孤立文档清单.md"))
    print(f"[pkm] 孤立清单：{op}（{osize} 字节）", file=sys.stderr)

    bp, bsize = write_text(render_broken(g), _out(root, "断链清单.md"))
    print(f"[pkm] 断链清单：{bp}（{bsize} 字节）", file=sys.stderr)

    # 索引放最后：此时 MOC 已就位，索引内容与图谱一致
    idx = build_index(root)
    ip, isize = write_index(idx, _out(root, "index.json"))
    print(f"[pkm] 索引缓存：{ip}（{isize} 字节）", file=sys.stderr)

    s = g["summary"]
    print(json.dumps({
        "ok": True,
        "docs": s["docs"],
        "links": s["total_links"],
        "broken": s["total_broken"],
        "knowledge_docs": s["knowledge_docs"],
        "knowledge_orphans": s["knowledge_orphans"],
        "knowledge_orphan_rate": s["knowledge_orphan_rate"],
        "narrative_orphans": s["narrative_orphans"],
        "frontmatter": s["frontmatter_docs"],
    }, ensure_ascii=False))
    return 0


def _update_topic_mocs(root: str, graph: dict) -> int:
    """
    更新各专题 MOC 的「全仓文档地图」区块（由专题维度登记表驱动）。

    专题 MOC 含**人工叙事**（维度分析、Why、关联），不能整体生成；
    故用标记区间 `<!-- pkm:begin 文档地图 -->` 托管地图区块。

    若某维度尚无 MOC 文件，**不自动创建**（人工叙事必须人写），
    只在标准输出提示 —— 避免产出空壳 MOC。

    返回成功更新的份数。
    """
    dims = load_topic_dimensions(root)
    if not dims:
        return 0

    # 补集：非 Markdown 资源（工具脚本等）不在图谱节点里，
    # 但要能出现在专题地图的工具组。排除版本控制/依赖目录。
    SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv",
                 ".workbuddy", "审校报告"}
    EXTRA_EXT = (".py", ".sh", ".mjs", ".js", ".ts")
    extra_paths: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if fn.endswith(EXTRA_EXT):
                rel = os.path.relpath(os.path.join(dirpath, fn), root)
                extra_paths.append(rel.replace(os.sep, "/"))

    moc_dir = os.path.join(root, "PKM", "01-MOC")
    updated = 0
    for dim in dims:
        path = os.path.join(moc_dir, f"MOC-{dim['id']}.md")
        if not os.path.exists(path):
            print(f"[pkm] 提示：维度 {dim['id']} 尚无专题 MOC（{path}）",
                  file=sys.stderr)
            continue
        block = render_topic_map(dim, graph["nodes"], extra_paths)
        if not block:
            continue
        try:
            raw = open(path, "rb").read()
        except OSError:
            continue
        text = decode(raw)
        new_text = replace_block(text, "文档地图", block,
                                 fallback_anchor="## 关联")
        if new_text != text:
            write_text(new_text, path)
            updated += 1
    return updated


def _write_project_mocs(root: str, graph: dict) -> int:
    """为每个项目生成一份 MOC（LYT 枢纽节点），返回生成份数。"""
    moc_dir = os.path.join(root, "PKM", "01-MOC")
    os.makedirs(moc_dir, exist_ok=True)

    by_project: dict[str, list] = {}
    for n in graph["nodes"]:
        if n["project"] and n["project"] != "PKM":
            by_project.setdefault(n["project"], []).append(n)
        elif n["project"] == "PKM":
            # PKM 自身也要一份 MOC —— 否则它自己的产物（元数据清单、
            # 孤立清单、断链清单）会成为孤立节点。
            by_project.setdefault("PKM-知识连接层", []).append(n)

    # 项目级统计（MOC 头部用）—— **排除生成物**：
    # MOC 自身的字数会随内容变化，若计入则数值永不收敛（实测差 11 字）。
    proj_stats = {
        p: {"net_chars": sum(x.get("net_chars", 0) for x in v
                             if not is_generated(x["path"]))}
        for p, v in by_project.items()
    }

    count = 0
    proj_links = load_project_links(root)
    for proj, nodes in sorted(by_project.items()):
        text = render_project_moc(proj, nodes, proj_stats[proj], root=root,
                                  links=proj_links.get(proj, []))
        write_text(text, os.path.join(moc_dir, f"MOC-{proj}.md"))
        count += 1
    return count


def _update_cross_moc(root: str, graph: dict) -> bool:
    """
    更新跨项目 MOC 的**登记表驱动区块**（题材簇）。

    跨项目 MOC 是**人工维护**的（大量叙事不能生成），
    但其中「题材簇」一节应由题材簇登记表驱动。
    故用标记区间 `<!-- pkm:begin 题材簇 -->` 托管这一节。

    返回是否发生了更新。
    """
    path = os.path.join(root, "PKM", "01-MOC", "MOC-跨项目知识网络.md")
    if not os.path.exists(path):
        return False

    try:
        raw = open(path, "rb").read()
    except OSError:
        return False
    text = decode(raw)

    # 项目名 → 项目 MOC 路径（给簇成员做导航链接）
    # **以文件是否真实存在为准** —— 指向不存在的 MOC 会变成断链。
    moc_dir = os.path.join(root, "PKM", "01-MOC")
    project_moc: dict[str, str] = {}
    for n in graph["nodes"]:
        p = n.get("project")
        if not p or p == "PKM":
            continue
        rel = f"PKM/01-MOC/MOC-{p}.md"
        if os.path.exists(os.path.join(root, rel.replace("/", os.sep))):
            project_moc[p] = rel

    clusters = load_genre_clusters(root)
    block = render_genre_clusters(clusters, project_moc) if clusters else \
        "## 四、题材簇（相邻但独立）\n\n> **尚未登记题材簇** —— 见 `PKM/02-索引/题材簇登记表.md`。"

    new_text = replace_block(text, "题材簇", block)
    if new_text == text:
        return False

    write_text(new_text, path)
    return True


def _positional(args: list[str], skip_values: set[str]) -> list[str]:
    """
    取出位置参数（排除选项及其取值）。

    `--limit 3` 里的 "3" 是 **--limit 的取值**，不是查询词 ——
    必须成对跳过，否则查询会变成 "战锤四神 3"，污染检索。
    """
    out: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in skip_values:
            i += 2          # 跳过选项与其取值
            continue
        if a.startswith("-"):
            i += 1
            continue
        out.append(a)
        i += 1
    return out


def _load_deprecated(root: str) -> dict:
    """读失效条目登记表（JSONL 旁挂），按文件路径聚合已作废段落。"""
    path = os.path.join(root, "PKM", "02-索引", "失效条目登记表.md")
    out: dict = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            s = line.strip()
            if not s.startswith("{"):
                continue
            try:
                o = json.loads(s)
            except ValueError:
                continue
            if o.get("status") != "deprecated":
                continue
            out.setdefault(o.get("file", ""), []).append({
                "section": o.get("section", ""),
                "claim": o.get("claim", ""),
                "superseded_by": o.get("superseded_by", []),
            })
    return out


def cmd_search(args: list[str]) -> int:
    """全文检索。"""
    root = _root(args)
    # 选项取值一律成对跳过
    query = " ".join(_positional(args, {"--query", "--project", "--type", "--limit", "--root"}))
    if not query and "--query" in args:
        query = args[args.index("--query") + 1]
    if not query:
        print("用法：pkm_cli.py search <关键词> [--root 路径]", file=sys.stderr)
        return 2

    idx_path = _out(root, "index.json")
    if not os.path.exists(idx_path):
        print(f"[pkm] 索引不存在，先跑 build：{idx_path}", file=sys.stderr)
        return 2
    with open(idx_path, encoding="utf-8-sig") as f:
        idx = json.load(f)

    project = ""
    if "--project" in args:
        project = args[args.index("--project") + 1]
    doc_type = ""
    if "--type" in args:
        doc_type = args[args.index("--type") + 1]
    limit = 20
    if "--limit" in args:
        try:
            limit = int(args[args.index("--limit") + 1])
        except ValueError:
            pass

    res = search(idx, query, limit=limit, project=project, doc_type=doc_type)
    # 失效段落提示（G-06）：只标注、不整篇降权 —— 作废的是段落/结论，
    # 同一资料包内其他结论仍有效，整篇降权会误伤。
    dep = _load_deprecated(root)
    warned = 0
    # 结构化输出（JSON Lines）——供 Cordis 侧稳定解析，
    # 不靠正则去猜人读格式的列宽
    for r in res:
        sections = dep.get(r["path"])
        if sections:
            r["deprecated_sections"] = sections
            r["note"] = "本文件含已作废段落，不可作为判据；见 PKM/02-索引/失效条目登记表.md"
            warned += 1
        print(json.dumps(r, ensure_ascii=False))
    print(f"命中 {len(res)} 条（查询：{query}）", file=sys.stderr)
    if warned:
        print(f"[pkm] 其中 {warned} 条含已作废段落，已标注 deprecated_sections", file=sys.stderr)
    return 0 if res else 1


def cmd_links(args: list[str]) -> int:
    """查某文档的出链 / 入链。"""
    root = _root(args)
    target = ""
    pos = _positional(args, {"--root"})
    if pos:
        target = pos[0]
    if not target:
        print("用法：pkm_cli.py links <文档路径>", file=sys.stderr)
        return 2

    gpath = _out(root, "graph.json")
    if not os.path.exists(gpath):
        print(f"[pkm] 图谱不存在，先跑 build：{gpath}", file=sys.stderr)
        return 2
    with open(gpath, encoding="utf-8-sig") as f:
        g = json.load(f)

    # 支持传 basename 匹配
    node = None
    for n in g["nodes"]:
        if n["path"] == target or n["path"].endswith(target):
            node = n
            break
    if node is None:
        print(f"[pkm] 找不到文档：{target}", file=sys.stderr)
        return 1

    print(f"# {node['title']}")
    print(f"路径：{node['path']}")
    print(f"类型：{node['type']} ／ 项目：{node['project']} ／ 角色：{node['role']}")
    print(f"净字数：{node['net_chars']}")
    print(f"\n出链（{len(node['out'])}）：")
    for o in node["out"]:
        print(f"  → {o}")
    print(f"\n入链（{len(node['in'])}）：")
    for i in node["in"]:
        print(f"  ← {i}")
    if node["broken"]:
        print(f"\n断链（{len(node['broken'])}）：")
        for b in node["broken"]:
            print(f"  ✗ {b}")
    return 0


def cmd_graph(args: list[str]) -> int:
    """输出图谱统计。"""
    root = _root(args)
    gpath = _out(root, "graph.json")
    if not os.path.exists(gpath):
        print(f"[pkm] 图谱不存在，先跑 build：{gpath}", file=sys.stderr)
        return 2
    with open(gpath, encoding="utf-8-sig") as f:
        g = json.load(f)
    print(json.dumps(g["summary"], ensure_ascii=False, indent=1))
    return 0


def cmd_doctor(args: list[str]) -> int:
    """环境自检。"""
    root = _root(args)
    bad = 0
    print(f"仓根：{root}")
    print(f"Python：{sys.executable}")
    if not os.path.isdir(root):
        print("  ✗ 仓根不存在")
        bad += 1
    for name in ("index.json", "graph.json", "MOC-全库.md"):
        p = _out(root, name)
        exists = os.path.exists(p)
        size = os.path.getsize(p) if exists else 0
        print(f"  {'✓' if exists else '✗'} {name}（{size} 字节）")
        if not exists:
            bad += 1
    print(f"环境自检：{'全部正常' if not bad else f'{bad} 项异常'}")
    return 1 if bad else 0


COMMANDS = {
    "build": cmd_build,
    "search": cmd_search,
    "links": cmd_links,
    "graph": cmd_graph,
    "doctor": cmd_doctor,
}


def main(argv: list[str]) -> int:
    if not argv:
        print("用法：pkm_cli.py <build|search|links|graph|doctor> [参数]", file=sys.stderr)
        return 2
    cmd = argv[0]
    fn = COMMANDS.get(cmd)
    if not fn:
        print(f"未知命令：{cmd}（可用：{' / '.join(COMMANDS)}）", file=sys.stderr)
        return 2
    try:
        return fn(argv[1:])
    except Exception as exc:  # noqa: BLE001
        print(f"[pkm] 执行异常：{type(exc).__name__}: {exc}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
