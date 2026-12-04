"""L1 切分：章 → 段 → 句 → 子句。

与现有实现的关系（不重复造）：
- 章题识别沿用 `通用润色包/tools/extract.py` 的三种写法（`# 第 N 章` / `第N章` / `第 N 章`）；
- 段切分从 `skeleton_gen.load_paragraphs` 的 `\\n\\s*\\n` 提上来，成为公共实现；
- 句切分是新增的：原实现只有段，句与子句靠 `re.split` 各写一遍，收尾引号处理不一致。

两条硬约束：

1. **句切分要吸收收尾引号**：`他推开门。」` 是一句，不是两句。按标点裸切会把 `」`
   甩到下一句，对白的归属就丢了。
2. **所有 span 都是全局偏移**：`doc.text[start:end] == 单元.text` 必须成立。
   上一版里一个句子的多个子句共用同一个 `start`，导致 span 无法投影 ——
   L2 的 chunk 一旦按这种偏移给坐标，整条链就都错位。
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


# ---------------------------------------------------------------------------
# 带 span 的切分：所有返回的 (text, start, end) 都是相对 base 的全局偏移
# ---------------------------------------------------------------------------

def _trim(raw: str, base: int, start: int, end: int) -> tuple[str, int, int]:
    """去掉首尾空白，并相应调整偏移。"""
    stripped = raw.strip()
    if not stripped:
        return "", start, start
    lead = len(raw) - len(raw.lstrip())
    trail = len(raw) - len(raw.rstrip())
    return stripped, base + start + lead, base + end - trail


def split_sentences_spans(text: str, base: int = 0) -> list[tuple[str, int, int]]:
    spans: list[tuple[str, int, int]] = []
    start = 0
    cursor = 0
    length = len(text)
    while cursor < length:
        if text[cursor] not in SENT_END:
            cursor += 1
            continue
        end = cursor + 1
        while end < length and text[end] in SENT_END:      # …… / ！？
            end += 1
        while end < length and text[end] in CLOSERS:       # 」』”）
            end += 1
        trimmed = _trim(text[start:end], base, start, end)
        if trimmed[0]:
            spans.append(trimmed)
        start = end
        cursor = end
    if start < length:
        trimmed = _trim(text[start:], base, start, length)
        if trimmed[0]:
            spans.append(trimmed)
    return spans


def split_clauses_spans(sentence: str, base: int = 0) -> list[tuple[str, int, int]]:
    spans: list[tuple[str, int, int]] = []
    start = 0
    for match in CLAUSE_SPLIT.finditer(sentence):
        trimmed = _trim(sentence[start:match.start()], base, start, match.start())
        if trimmed[0]:
            spans.append(trimmed)
        start = match.end()
    trimmed = _trim(sentence[start:], base, start, len(sentence))
    if trimmed[0]:
        spans.append(trimmed)
    return spans


# ---------------------------------------------------------------------------
# 不带 span 的便捷版（测试与旧调用方用）
# ---------------------------------------------------------------------------

def split_sentences(text: str) -> list[str]:
    """按句末标点切，并把收尾引号/括号吸进前一句。"""
    return [item[0] for item in split_sentences_spans(text)]


def split_clauses(sentence: str) -> list[str]:
    return [item[0] for item in split_clauses_spans(sentence)]


def tokenize(text: str, mode: str = "char", base: int = 0) -> list[Token]:
    """词切分。默认字级（零依赖）；`jieba` 可选，未装时明确报错。

    `base` 是这段文本在文档中的起点，Token 的 start/end 会加上它 ——
    这样 token 的坐标与句/子句在同一套全局偏移里，可以互相投影。
    """
    if mode == "char":
        return [Token(text=char, start=base + index, end=base + index + 1)
                for index, char in enumerate(text)]
    if mode == "jieba":
        try:
            import jieba
        except ImportError as exc:
            raise RuntimeError("word=jieba 需要 pip install jieba（MIT，可随仓）") from exc
        tokens, cursor = [], 0
        for word in jieba.cut(text):
            tokens.append(Token(text=word, start=base + cursor, end=base + cursor + len(word)))
            cursor += len(word)
        return tokens
    if mode == "bpe":
        raise RuntimeError(
            "word=bpe 只用于模型输入，不用于文本结构；"
            "结构性切分用 char 或 jieba（见 docs/FRAMEWORK-V3.md）")
    raise KeyError(f"未知切分模式：{mode}（char / jieba / bpe）")


def build_block(text: str, offset: int = 0, line_filter=None, clause_filter=None) -> Block:
    """一个自然段 → Block。整段在对白引号内时标 dialogue。

    句与子句的 start/end 都是**全局偏移**（`offset` 是这一段在文档里的起点）。
    """
    sentences = []
    for sentence_text, s_start, s_end in split_sentences_spans(text, offset):
        quote = sentence_text[:1] in "「‘“\"'" and sentence_text[-1:] in "」’”:："
        spans = split_clauses_spans(sentence_text, s_start)
        # clause_filter 是可选的下限筛：旧实现要求「≥4 字且括号配对」，
        # 那是过滤器不是切分器。做成参数后，两种口径可以共用同一条切分链。
        if clause_filter is not None:
            spans = [item for item in spans if clause_filter(item[0])]
        clauses = [Clause(text=piece, start=start, end=end) for piece, start, end in spans]
        sentences.append(Sentence(text=sentence_text, clauses=clauses, quote=quote,
                                  start=s_start, end=s_end))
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
    return Document(blocks=blocks, path=path, meta=meta or {}, raw=text)


def verify_spans(document: Document) -> list[str]:
    """断言所有 span 都能投影回原文：`doc.text[start:end] == 单元.text`。

    为什么必须做：L2 的 chunk 坐标来自 token，token 坐标来自子句。
    一旦某一层用了相对偏移，整条链都会错位，而且**不会报错**，
    只会给出看起来合理但位置全错的结果。
    """
    problems: list[str] = []
    full = document.text
    for block in document.blocks:
        for sentence in block.sentences:
            if sentence.text and full[sentence.start:sentence.end] != sentence.text:
                problems.append(f"句 offset 不匹配: {sentence.text[:20]!r}")
            for clause in sentence.clauses:
                if clause.text and full[clause.start:clause.end] != clause.text:
                    problems.append(f"子句 offset 不匹配: {clause.text[:20]!r}")
                for token in clause.tokens:
                    if token.text and full[token.start:token.end] != token.text:
                        problems.append(f"token offset 不匹配: {token.text[:10]!r}")
    return problems
