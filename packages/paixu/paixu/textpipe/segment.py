"""L1 切分：章 → 段 → 句 → 子句。

与现有实现的关系（不重复造）：
- 章题识别沿用 `通用润色包/tools/extract.py` 的三种写法（`# 第 N 章` / `第N章` / `第 N 章`）；
- 段切分从 `skeleton_gen.load_paragraphs` 的 `\\n\\s*\\n` 提上来，成为公共实现；
- 句切分是新增的：原实现只有段，句与子句靠 `re.split` 各写一遍，收尾引号处理不一致。

**句切分的关键是收尾引号**：`他推开门。」` 是一句，不是两句。
按标点裸切会把 `」` 甩到下一句，对白的归属就丢了。
"""
from __future__ import annotations

import re

from .types import Block, Clause, Document, Sentence, Token

SENT_END = "。！？…"
CLOSERS = "」』”’）"
CHAPTER_PATTERNS = (
    re.compile(r"^#\s*第\s*([0-9]+)\s*章"),
    re.compile(r"^第\s*([0-9]+)\s*章"),
)

BLOCK_SPLIT = re.compile(r"\n\s*\n")
CLAUSE_SPLIT = re.compile(r"[，；：]")


def chapter_of(line: str) -> int | None:
    """识别章题行，返回章号；不是章题返回 None。"""
    text = line.strip()
    if len(text) > 60:      # 长句里出现「第 N 章」通常是叙述，不是标题
        return None
    for pattern in CHAPTER_PATTERNS:
        match = pattern.match(text)
        if match:
            try:
                return int(match.group(1))
            except ValueError:
                return None
    return None


def split_blocks(text: str) -> list[str]:
    return [block for block in BLOCK_SPLIT.split(text) if block.strip()]


def split_sentences(text: str) -> list[str]:
    """按句末标点切，并把收尾引号/括号吸进前一句。"""
    sentences: list[str] = []
    start = 0
    cursor = 0
    length = len(text)
    while cursor < length:
        char = text[cursor]
        if char not in SENT_END:
            cursor += 1
            continue
        end = cursor + 1
        while end < length and text[end] in SENT_END:      # …… / ！？
            end += 1
        while end < length and text[end] in CLOSERS:       # 」』”）
            end += 1
        sentences.append(text[start:end])
        start = end
        cursor = end
    if start < length:
        sentences.append(text[start:])
    return [item for item in sentences if item.strip()]


def tokenize(text: str, mode: str = "char") -> list[Token]:
    """词切分。默认字级（零依赖）；`jieba` 可选，未装时明确报错。

    字级就够用：骨架统计的是「分句长度」，不需要词边界；
    词性/短语块也按字归类（见 annotate.RuleAnnotator）。
    """
    if mode == "char":
        return [Token(text=char, start=index, end=index + 1)
                for index, char in enumerate(text)]
    if mode == "jieba":
        try:
            import jieba
        except ImportError as exc:
            raise RuntimeError("word=jieba 需要 pip install jieba（MIT，可随仓）") from exc
        tokens, cursor = [], 0
        for word in jieba.cut(text):
            tokens.append(Token(text=word, start=cursor, end=cursor + len(word)))
            cursor += len(word)
        return tokens
    if mode == "bpe":
        raise RuntimeError(
            "word=bpe 只用于模型输入，不用于文本结构；"
            "结构性切分用 char 或 jieba（见 docs/FRAMEWORK-V3.md）")
    raise KeyError(f"未知切分模式：{mode}（char / jieba / bpe）")


def split_clauses(sentence: str) -> list[str]:
    return [item for item in CLAUSE_SPLIT.split(sentence) if item.strip()]


def build_block(text: str, offset: int = 0, line_filter=None, clause_filter=None) -> Block:
    """一个自然段 → Block。整段在对白引号内时标 dialogue。"""
    sentences = []
    cursor = offset
    for raw in split_sentences(text):
        stripped = raw.strip()
        quote = stripped[:1] in "「‘“\"'" and stripped[-1:] in "」’”:："
        # clause_filter 是可选的下限筛：旧实现要求「≥4 字且括号配对」，
        # 那是过滤器不是切分器。做成参数后，两种口径可以共用同一条切分链。
        pieces = split_clauses(stripped)
        if clause_filter is not None:
            pieces = [piece for piece in pieces if clause_filter(piece)]
        clauses = [
            Clause(text=piece, start=cursor, end=cursor + len(piece))
            for piece in pieces
        ]
        sentences.append(Sentence(text=stripped, clauses=clauses, quote=quote,
                                  start=cursor, end=cursor + len(stripped)))
        cursor += len(raw)
    kind = "dialogue" if sentences and all(item.quote for item in sentences) else "prose"
    # 正文判定放在这里而不是硬编码：切分是通用的（施工规格也要切），
    # 「哪些算叙事」由调用方的 line_filter 决定。不传就全留。
    if line_filter is not None:
        kept = [item for item in sentences if line_filter(item.text)]
        if not kept:
            return Block(sentences=[], kind="meta", start=offset, end=offset + len(text))
        sentences = kept
    return Block(sentences=sentences, kind=kind, start=offset, end=offset + len(text))


def build_document(text: str, path: str = "", meta: dict | None = None,
                   line_filter=None, clause_filter=None) -> Document:
    """组装 Document。

    line_filter(line) -> bool：传了就只保留通过的句子，整块被滤掉的直接丢掉。
    语料构建应传 `textfilters.is_narrative_line`；通用切分不传。
    """
    blocks = []
    cursor = 0
    for raw in split_blocks(text):
        position = text.find(raw, cursor)
        if position < 0:
            position = cursor
        block = build_block(raw, position, line_filter, clause_filter)
        if line_filter is not None and not block.sentences:
            cursor = position + len(raw)
            continue
        # 章题行单独标 meta，不参与骨架统计（否则「第 25 章」会被当成句子）
        if len(block.sentences) == 1 and chapter_of(block.sentences[0].text) is not None:
            block.kind = "meta"
        blocks.append(block)
        cursor = position + len(raw)
    return Document(blocks=blocks, path=path, meta=meta or {})
