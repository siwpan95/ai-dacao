"""构建「非同源」金标 good 候选：文本必须不在训练语料里出现过。

背景（交接文档 §四 #1）：现有金标 good 全部与训练语料同源（每本取 N 条），
0.848 是「同分布上限」，不是真实泛化。要回答「真实泛化多少」，good 必须
来自训练语料**之外**。

训练语料的定义复用 `build_lm_corpus.narrative_files`：路径含「正文」且
`is_narrative_name` 的 .md。因此本脚本的候选来自**非「正文」路径**的人写文本
（说明文/设定/大纲/灵感），并做两件事：
1. 机械筛：长度 20–120、有句末标点、排除 Markdown 结构行；
2. 重叠过滤：候选的任一 8-gram 若在训练语料（括号清洗后）中出现，整句丢弃。

注意口径：这是**跨文体**非同源，不是「同文体留出」。
同文体留出做不到——质量模型训练数据没有 doc_id，无法按文件精确留出。

用法：
    python tools/build_gold_nonshared.py --limit 40
    python tools/build_gold_nonshared.py --finalize   # 合并 bad 成完整金标（需先人工删行）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITE = ROOT / "packages" / "write"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

SENT_END = re.compile(r"[。！？]")
CJK = re.compile(r"[\u4e00-\u9fff]")
BAD_PREFIX = ("#", "-", "*", "|", ">", "`", "!", "[", "(", "（", "=>")
MD_LINK = re.compile(r"\[[^\]]*\]\([^)]*\)|https?://|```")

# 工程文档排除：出现这些词基本是说明书/审计，不是叙事文本。
ENGINEERING = ("退出码", "脚本", "函数", "配置", "接口", "字段", "schema", "校验",
               "CLI", "依赖", "编译", "部署", "断言", "回归", "仓库", "提交")
# 叙事性：有对话引号，或两个以上叙事动作词。
DIALOGUE = re.compile(r"[「」“”『』]")
NARRATIVE_VERBS = ("说", "看", "走", "拿", "放", "推", "拉", "笑", "站", "坐",
                   "转身", "伸手", "抬头", "低头", "问", "答", "望", "捏", "握")


def strip_wrapping_brackets(line: str) -> str:
    s = line.strip()
    if not s.startswith("（") or not s.endswith("）"):
        return line
    parts = re.findall(r"（([^（）]*)）", s)
    if not parts:
        return line
    if sum(len(part) + 2 for part in parts) != len(s):
        return line
    return "".join(parts)


def train_corpus_hashes(ngram: int = 8) -> set[int]:
    """训练语料的 8-gram 哈希集合。用 64 位 int 控制内存。"""
    from build_lm_corpus import narrative_files
    from textfilters import is_narrative_name  # noqa: F401

    hashes: set[int] = set()
    files = narrative_files(WRITE)
    for path in files:
        try:
            text = path.read_text("utf-8-sig", errors="ignore")
        except OSError:
            continue
        text = "\n".join(strip_wrapping_brackets(line) for line in text.splitlines())
        text = re.sub(r"\s+", "", text)
        for i in range(max(0, len(text) - ngram + 1)):
            gram = text[i:i + ngram]
            if len(gram) == ngram:
                hashes.add(hash(gram) & 0xFFFFFFFFFFFFFFFF)
    return hashes


def candidate_sentences(text: str) -> list[str]:
    out = []
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block or block.startswith(BAD_PREFIX) or MD_LINK.search(block):
            continue
        if block.count("\n") > 0:
            continue
        if not 20 <= len(block) <= 120:
            continue
        if not SENT_END.search(block):
            continue
        cjk = len(CJK.findall(block))
        if cjk / max(1, len(block)) < 0.7:
            continue
        if re.match(r"^第\d+[章节卷]", block):
            continue
        if sum(block.count(w) for w in ENGINEERING) >= 1:
            continue
        if "**" in block or block.count("：") >= 2:
            continue
        verb_hits = sum(1 for w in NARRATIVE_VERBS if w in block)
        if not DIALOGUE.search(block) and verb_hits < 3:
            continue
        out.append(block)
    return out


def has_overlap(sentence: str, hashes: set[int], ngram: int = 8) -> bool:
    text = re.sub(r"\s+", "", sentence)
    if len(text) < ngram:
        return False
    for i in range(len(text) - ngram + 1):
        if (hash(text[i:i + ngram]) & 0xFFFFFFFFFFFFFFFF) in hashes:
            return True
    return False


SKIP_DIRS = {"node_modules", ".git", "PKM", "审校报告", ".workbuddy", "docs"}
# 只从「作品目录」取：方法论/工程文档即便含叙事动词也是说明书，会污染 good 口径。
WORK_DIRS = {"二十一世纪奇门遁甲", "Tserena", "格物录", "点子库", "其他项目归档",
             "创造主们的战争", "十三叩_U-1990", "战锤42拔智齿", "无敌不是他人路",
             "未名骨", "综网废柴逆命", "蜀山之撼天凡蚁登天路漫漫", "逆鳞", "霜语",
             "华夏克苏鲁", "廓者未名夜", "小说", "证伪实验-钢铁之梦", "horror-motif-lab"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "eval" / "gold.nonshared.jsonl"))
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--max-per-file", type=int, default=3)
    ap.add_argument("--ngram", type=int, default=8)
    ap.add_argument("--finalize", action="store_true",
                    help="把候选 good 与 v3 的 bad 合并成完整金标（先人工删行）")
    args = ap.parse_args()

    out = Path(args.out)

    if args.finalize:
        good = [json.loads(l) for l in out.read_text("utf-8").splitlines() if l.strip()]
        bad_src = [json.loads(l) for l in (ROOT / "eval" / "gold.v3.jsonl").read_text("utf-8").splitlines() if l.strip()]
        bad = [r for r in bad_src if r["label"] == "bad"]
        merged = []
        for i, row in enumerate(good, 1):
            merged.append({"id": f"ns-g{i:03d}", "text": row["text"], "label": "good",
                           "source": "nonshared." + row.get("source", "unknown"), "split": "gold"})
        for i, row in enumerate(bad, 1):
            merged.append({"id": f"ns-b{i:03d}", "text": row["text"], "label": "bad",
                           "source": row["source"], "split": "gold"})
        target = ROOT / "eval" / "gold.nonshared.final.jsonl"
        target.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in merged) + "\n", encoding="utf-8")
        print(json.dumps({"final": str(target), "good": len(good), "bad": len(bad)}, ensure_ascii=False))
        return 0

    print("[1/3] 构建训练语料 8-gram 哈希…", file=sys.stderr)
    hashes = train_corpus_hashes(args.ngram)
    print(f"      训练语料 n-gram 数：{len(hashes)}", file=sys.stderr)

    print("[2/3] 扫描非正文候选…", file=sys.stderr)
    files = [p for p in WRITE.rglob("*.md")
             if not any(part in SKIP_DIRS for part in p.parts)
             and "正文" not in "".join(p.parts)
             and not any(part.startswith("正文") for part in p.parts)
             and any(part in WORK_DIRS for part in p.parts)]
    kept, dropped_overlap, dropped_md = [], 0, 0
    for path in sorted(files):
        try:
            text = path.read_text("utf-8-sig", errors="ignore")
        except OSError:
            continue
        picked = 0
        for sent in candidate_sentences(text):
            if picked >= args.max_per_file:
                break
            if has_overlap(sent, hashes, args.ngram):
                dropped_overlap += 1
                continue
            rel = path.relative_to(WRITE).as_posix()
            kept.append({"text": sent, "source": rel.split("/")[0],
                         "file": rel, "sha256": hashlib.sha256(sent.encode()).hexdigest()[:16]})
            picked += 1

    # 全局去重，再截断
    seen, unique = set(), []
    for row in kept:
        if row["sha256"] in seen:
            continue
        seen.add(row["sha256"])
        unique.append(row)
    unique = unique[: args.limit]

    print("[3/3] 写候选…", file=sys.stderr)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in unique) + "\n", encoding="utf-8")

    report = {
        "out": str(out),
        "kept": len(unique),
        "dropped_overlap": dropped_overlap,
        "source_dist": dict(Counter(r["source"] for r in unique).most_common(12)),
        "ngram": args.ngram,
        "note": "候选为跨文体非同源；需人工删除不合格行后 --finalize。",
    }
    report_path = ROOT / "docs" / "GOLD-NONSHARED-REPORT.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
