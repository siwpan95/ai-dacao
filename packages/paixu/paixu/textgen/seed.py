#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""种子导入：把 write 的规范化段落变成**句子级**词条。

和 ``--grind`` 的区别是粒度与目的，不是重复造轮子：

| | `--grind`（粉碎机） | `--seed-from`（种子） |
|---|---|---|
| 切法 | 句内再切逗号/破折号，3–16 字 | 只按句末标点断，6–40 字 |
| 产物 | 碎片（可当任何槽位的词） | 完整句子（保留语序与语气） |
| 用途 | 提高熵、制造意外组合 | 保留 write 的「声音」，再让模板在句外做转折 |

为什么需要后者：write 的正文是**规范化写作的基准**，把句子切成 3–16 字的碎片，
基准就没了；但整段塞进词库又没法组合。句子级是中间那一档 ——
句子还是人写的，模板负责「接一句什么」。

**只增不减**：与库存去重，不覆盖、不删除；重复导入同一批素材只会新增 0 条。
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from ..normalize import strip_number_prefix
from . import splitter

SEED_SUFFIXES = {".txt", ".md", ".text"}
DEFAULT_SLOT = "种子"
MIN_CHARS = 6
MAX_CHARS = 40
MIN_HANZI_RATIO = 0.6
# 只剥句末标点与引号，**不剥括号**：剥了右括号会把「他说（停顿）」变成未配对而误杀。
TRIM = " \t\r\n，。；：、！？—…·“”\"'"

# 网页/对话转录的残渣：这些不是「写得不好」，是根本不是正文。
# 实测从 write 的参考资料里导入时，前几条全是「已思考（用时4秒」「本回答由AI生成」——
# 不挡掉，词库第一天就被这些占满，还因为频次高拿了最高权重。
BOILERPLATE = (
    re.compile(r"^[#>*+=|`~]"),                  # Markdown 标记开头
    re.compile(r"已思考[（(]用时"),               # 对话转录的思考提示
    re.compile(r"本回答由\s*AI\s*生成"),
    re.compile(r"内容仅供参考"),
    re.compile(r"搜索到\s*\d+\s*个网页"),
    re.compile(r"\*\*"),                            # Markdown 加粗残留
    re.compile(r"\]\(https?://"),                    # Markdown 链接
    re.compile(r"\|"),                              # 表格竖线（行首或行中都算）
    re.compile(r"^(https?://|www\.)"),
)
BRACKET_PAIRS = {
    "（": "）", "(": ")", "【": "】", "[": "]",
    "「": "」", "『": "』", "《": "》",
}


def _balanced(text: str) -> bool:
    """括号必须配对：``已思考（用时4秒`` 这种半截句子不该进词库。"""
    stack = []
    for char in text:
        if char in BRACKET_PAIRS:
            stack.append(BRACKET_PAIRS[char])
        elif char in BRACKET_PAIRS.values():
            if not stack or stack.pop() != char:
                return False
    return not stack


def collect_sentences(
    texts: Iterable[str],
    *,
    min_chars: int = MIN_CHARS,
    max_chars: int = MAX_CHARS,
    banned=None,
) -> Dict[str, int]:
    """按句末标点断句并过滤；返回「句子 → 出现次数」。"""
    counter: Dict[str, int] = {}
    for text in texts:
        for raw in splitter.split_sentences(text):
            # 素材可能是 paixu 自己的 output（带 "3. " 编号），先剥编号再判断长度
            sentence = "".join(strip_number_prefix(raw).split()).strip(TRIM)
            if not (min_chars <= len(sentence) <= max_chars):
                continue
            if "{" in sentence or "}" in sentence or "$" in sentence:
                continue  # 模板残留 / 引用语法，进词库只会制造嵌套错误
            if not _balanced(sentence):
                continue
            if any(pattern.search(sentence) for pattern in BOILERPLATE):
                continue
            if banned is not None and banned.hits(sentence):
                continue
            hanzi = len(splitter.HANZI.findall(sentence))
            if hanzi / len(sentence) < MIN_HANZI_RATIO:
                continue
            counter[sentence] = counter.get(sentence, 0) + 1
    return counter


def _read_sources(
    paths: Iterable[Path], exclude_dir: Path | None = None
) -> Tuple[List[Path], List[str]]:
    """读素材；跳过 ``exclude_dir``（词库自己），否则第二次导入会把自己的输出当素材。"""
    excluded = Path(exclude_dir).expanduser().resolve() if exclude_dir is not None else None
    files: List[Path] = []
    texts: List[str] = []
    for path in paths:
        if path.is_dir():
            for file in sorted(path.rglob("*")):
                if not file.is_file() or file.suffix.lower() not in SEED_SUFFIXES:
                    continue
                resolved = file.resolve()
                if excluded is not None and (resolved == excluded or excluded in resolved.parents):
                    continue
                files.append(file)
                texts.append(file.read_text("utf-8-sig", errors="ignore"))
        elif path.is_file() and path.suffix.lower() in SEED_SUFFIXES:
            resolved = path.resolve()
            if excluded is not None and (resolved == excluded or excluded in resolved.parents):
                continue
            files.append(path)
            texts.append(path.read_text("utf-8-sig", errors="ignore"))
    return files, texts


def collect_file_sentences(
    paths: Iterable[Path],
    *,
    min_chars: int = MIN_CHARS,
    max_chars: int = MAX_CHARS,
    banned=None,
) -> List[Dict[str, str]]:
    """按文件收集句子，带 ``group``（文件路径）—— 对比导出要用它做分组切分。"""
    files, texts = _read_sources(paths)
    seen = set()
    rows: List[Dict[str, str]] = []
    for file, text in zip(files, texts):
        for sentence in collect_sentences(
            [text], min_chars=min_chars, max_chars=max_chars, banned=banned
        ):
            if sentence in seen:
                continue
            seen.add(sentence)
            rows.append({"text": sentence, "group": str(file)})
    return rows


def _weight(freq: int, top: int) -> int:
    """与粉碎机同一套频次→权重映射（1..9），两个来源才可比。"""
    if top <= 1 or freq <= 1:
        return 1
    ratio = math.log(freq) / math.log(top)
    return max(1, min(9, round(ratio * 9)))


def import_seeds(
    paths: Iterable[Path],
    feed_dir: Path,
    slot: str = DEFAULT_SLOT,
    *,
    limit: int = 500,
    min_chars: int = MIN_CHARS,
    max_chars: int = MAX_CHARS,
    banned=None,
) -> Dict[str, Any]:
    """读 write 的正文目录，把合格句子并入 ``feed_dir/<slot>.txt``。"""
    feed_dir = Path(feed_dir)
    files, texts = _read_sources([Path(path).expanduser() for path in paths], feed_dir)
    target = feed_dir / f"{slot}.txt"
    existing = splitter.read_lexicon(target)
    counter = collect_sentences(
        texts, min_chars=min_chars, max_chars=max_chars, banned=banned
    )
    fresh = [(text, freq) for text, freq in counter.items() if text not in existing]
    fresh.sort(key=lambda item: (-item[1], item[0]))
    chosen = fresh[:limit]
    if chosen:
        top = max(freq for _text, freq in chosen)
        for text, freq in chosen:
            existing[text] = max(existing.get(text, 1), _weight(freq, top))
        splitter.write_lexicon(target, existing)
    return {
        "files": len(files),
        "chars": sum(len(text) for text in texts),
        "candidates": len(counter),
        "fresh": len(fresh),
        "added": len(chosen),
        "pending": max(0, len(fresh) - len(chosen)),
        "total": len(existing),
        "feed": str(target),
    }


def summarize(stats: Dict[str, Any]) -> List[str]:
    lines = [
        f"种子: {stats['files']} 个文件 / {stats['chars']:,} 字 → 候选 {stats['candidates']} 句，"
        f"新增 {stats['added']} 句，库存 {stats['total']} 句",
        f"落盘: {stats['feed']}",
    ]
    if stats["pending"]:
        lines.append(f"还有 {stats['pending']} 句没入库（调大 --seed-limit 或再跑一次）")
    if not stats["added"] and stats["candidates"]:
        lines.append("（没有新句子：库存已覆盖，或素材与已有种子重复）")
    return lines
