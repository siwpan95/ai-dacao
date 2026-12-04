#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 guji_puller 的古籍库抽词表，直接产出 textgen 能吃的加权词表。

链路：

    guji_puller/kanseki/library/*.md
        → 本工具（只统计词频，不落原文）
        → output/guji/<槽位>.txt（频次已折算成 1–9 的权重，并按拼音排好序）
        → paixu-textgen --output-dir output/guji

两条纪律：

1. **只读公有领域来源**。``manifest.json`` 里 ``license`` 为 ``public-domain-claim``
   或来源为公有领域的才读；``CC-BY-SA-4.0``（kanripo 的整理本）一律跳过 ——
   它的传染性会污染本仓的 MIT-0。跳过项会打印出来，不是静默忽略。
2. **不复制原文**。输出只有「词 + 权重」，没有句子。词频统计属于事实数据，
   但为了不留争议，输出目录仍在 ``.gitignore`` 的 ``output/`` 里。

为什么自己数 n-gram 而不上分词：不想为一个辅助脚本引 jieba，而且二/三字窗口
对「意象词」这种用途足够 —— 它要的是词的气质，不是语法正确。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Iterable, List

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from paixu import SortOptions, sort_lines  # noqa: E402  本仓工具，直接复用排序

# 可读许可：公有领域主张 / 明示公有领域
READABLE_LICENSES = {"public-domain-claim"}
# 拷贝左（传染性）与不明许可：只统计不读取，避免许可污染
SKIP_LICENSES = {"CC-BY-SA-4.0", "unknown", ""}
TEXT_SUFFIXES = {".md", ".txt"}

_HANZI = re.compile(r"[\u4e00-\u9fff]+")
# 数字字：无分词切出来的「二十/十二/元年」这类碎片，含数字就整条丢掉 ——
# 代价是误杀「一生」「万物」，但抽意象词时这种误杀比混进数字碎片划算。
_DIGIT_CHARS = set("一二三四五六七八九十百千万两")
# 尾字：叙述标记（曰/见/字/年/月/日）与虚字结尾，都不是意象词
_BAD_TAILS = set("曰见字年月日矣乎者也元")
# 虚字：出现在词首或词尾就丢掉这个词（「的一」「可以」「我们」这类）
_STOP_CHARS = set("的了在是我你他她它们和与就都也很不没这那个什么之而其所以及为着过把被让给从对向于")

# 叙述性功能词：词频很高但没有「意象」，混进词表只会让文案变成流水账。
# 这不是通用停用词表，只服务于「抽意象词」这一个用途 —— 宁可漏掉几个真词，
# 也不要把「出来/告诉/回来」塞进文案。
_STOP_WORDS = set(
    """
    出来 出去 进来 进去 回来 回去 过来 过去 起来 下来 上来
    告诉 说道 问道 笑道 听见 看见 知道 觉得 以爲 以为 不知
    一个 两个 三个 几个 这个 那个 这样 那样 这里 那里 这些 那些
    我们 你们 他们 她们 咱们 自己 别人 人家 众人 二人 三人
    什么 怎么 如何 为什么 如今 现在 当时 后来 从此 于是 因此
    只是 不过 所以 因为 但是 而且 虽然 如果 就是 还是 不是 没有
    可以 应该 已经 必须 不能 不曾 不曾 未曾 一面 一时 一日
    夫人 姑娘 奶奶 太太 老爷 先生 小姐 丫头 小厮 婆子
    并序 岁次 年岁次 月廿 故受 州刺 唐文 姐儿 老太 王夫 玉道 只见 已矣 缺一 缺一字
    """.split()
)


def load_manifest(library: Path) -> List[dict]:
    manifest = library.parent / "manifest.json"
    if not manifest.is_file():
        return []
    data = json.loads(manifest.read_text("utf-8"))
    return data.get("books", [])


def readable_books(library: Path) -> tuple[List[dict], List[str]]:
    """按许可分出可读与跳过两类，跳过的返回原因给人看。"""
    books = [b for b in load_manifest(library) if b.get("enabled", True)]
    readable, skipped = [], []
    for book in books:
        license_name = str(book.get("license", ""))
        if license_name in READABLE_LICENSES:
            readable.append(book)
        else:
            skipped.append(f"{book.get('title', book.get('id'))}（{license_name or '未标注'}）")
    return readable, skipped


def iter_texts(book_dir: Path) -> Iterable[str]:
    for path in sorted(book_dir.rglob("*")):
        if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES:
            try:
                yield path.read_text("utf-8-sig", errors="ignore")
            except OSError:
                continue


def count_words(texts: Iterable[str], sizes: tuple[int, ...] = (2, 3)) -> Counter:
    """统计连续汉字串里的 n-gram 词频。"""
    counter: Counter = Counter()
    for text in texts:
        for run in _HANZI.findall(text):
            for size in sizes:
                for start in range(len(run) - size + 1):
                    word = run[start : start + size]
                    if word[0] in _STOP_CHARS or word[-1] in _STOP_CHARS:
                        continue
                    if word in _STOP_WORDS:
                        continue
                    if _DIGIT_CHARS & set(word):
                        continue
                    if word[-1] in _BAD_TAILS:
                        continue
                    counter[word] += 1
    return counter


def balanced_pick(per_book: List[Counter], limit: int, min_freq: int) -> List[tuple[str, int]]:
    """每本书各出一些，再合并取总量。

    不分书直接合并的话，大部头（红楼梦 19MB）会把论语孟子全压下去，
    抽出来的「意象」就只是一本书的口语词。按书配额是这里最省事的公平。
    """
    quota = max(1, limit // max(1, len(per_book)) * 2)
    merged: Counter = Counter()
    for counter in per_book:
        for word, freq in counter.most_common(quota):
            if freq >= min_freq:
                merged[word] += freq
    return merged.most_common(limit)


def to_weight(freq: int, top: int) -> int:
    """频次 → 1–9 的权重。

    直接拿频次当权重会让分布极端（一个高频词压过其余全部），所以按对数压到
    1–9 档：既能体现常见程度，又不至于把组合空间变成单选题。
    """
    if top <= 1:
        return 1
    ratio = math.log(freq) / math.log(top) if freq > 1 else 0.0
    return max(1, min(9, round(ratio * 9)))


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="从 guji_puller 的古籍库抽加权词表（只统计词频，不落原文）"
    )
    parser.add_argument(
        "--library",
        default=os.environ.get("GUJI_LIBRARY", "../guji_puller/kanseki/library"),
        metavar="DIR",
        help="kanseki 书目目录（默认: ../guji_puller/kanseki/library，或环境变量 GUJI_LIBRARY）",
    )
    parser.add_argument("--out", default="output/guji", metavar="DIR", help="输出目录（默认: output/guji）")
    parser.add_argument("--slot", default="意象", metavar="NAME", help="槽位名，也是输出文件名（默认: 意象）")
    parser.add_argument("--limit", type=int, default=200, help="保留前多少个词（默认: 200）")
    parser.add_argument("--min-freq", type=int, default=5, help="最小词频（默认: 5）")
    parser.add_argument("--sizes", default="2,3", help="ngram 长度，逗号分隔（默认: 2,3）")
    args = parser.parse_args(argv)

    library = Path(args.library).expanduser()
    if not library.is_dir():
        print(f"找不到书目目录: {library}", file=sys.stderr)
        return 1

    readable, skipped = readable_books(library)
    if not readable:
        print("manifest 里没有可读的公有领域书目", file=sys.stderr)
        return 1
    for name in skipped:
        print(f"跳过（许可不适合并入 MIT 仓）: {name}", file=sys.stderr)

    texts: List[str] = []
    used: List[str] = []
    per_book: List[Counter] = []
    sizes = tuple(int(part) for part in args.sizes.split(",") if part.strip())
    for book in readable:
        book_dir = library / str(book.get("id"))
        if not book_dir.is_dir():
            continue
        book_texts = list(iter_texts(book_dir))
        if not book_texts:
            continue
        texts.extend(book_texts)
        used.append(str(book.get("title", book.get("id"))))
        per_book.append(count_words(book_texts, sizes))

    if not texts:
        print("可读书目里没有正文文件", file=sys.stderr)
        return 1

    picked = balanced_pick(per_book, args.limit, args.min_freq)
    since = max((freq for _word, freq in picked), default=1)
    if not picked:
        print("没有达到 --min-freq 的词，调低阈值试试", file=sys.stderr)
        return 1

    lines = [f"{to_weight(freq, since)}. {word}" for word, freq in picked]
    # 用 paixu 自己排一遍：同一批词表，输出顺序与手工跑 paixu 完全一致
    ordered = sort_lines(lines, SortOptions())

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{args.slot}.txt"
    target.write_text("\n".join(ordered) + "\n", encoding="utf-8")

    print(f"读了 {len(texts)} 个文件（{'、'.join(used)}）", file=sys.stderr)
    print(f"词表 {len(ordered)} 条 → {target}", file=sys.stderr)
    print(f"下一步: paixu-textgen --output-dir {out_dir}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
