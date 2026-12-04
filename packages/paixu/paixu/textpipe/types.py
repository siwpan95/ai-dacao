"""L3 结构层：跨层唯一的文本载体。

为什么要有它：现在每个模块各造一套 —— `load_paragraphs` 返回 `list[list[str]]`、
`span.check` 吃裸字符串、`shape_check` 又自己 split。口径一改就得改十处。
统一到一个 dataclass 集合，换实现只改一处。

只放数据，不放行为：这样它可以在进程间、文件间直接序列化。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Token:
    """最小切分单位。start/end 是原文字符偏移，便于回溯高亮。"""

    text: str
    start: int = -1
    end: int = -1
    pos: str = ""          # 词性；空表示未标注（L2 关掉时的状态）

    @property
    def pos_known(self) -> bool:
        return bool(self.pos)


@dataclass
class Clause:
    """子句：逗号/分号级。骨架生成用的「分句」就是它。"""

    text: str
    tokens: list[Token] = field(default_factory=list)
    start: int = -1
    end: int = -1

    @property
    def length(self) -> int:
        return len(self.text)


@dataclass
class Sentence:
    """句子：句号/问号/叹号/省略号级。

    quote=True 表示整句在引号内（对白）。骨架生成对白与叙述应分开统计，
    混在一起会让「谁在说」的信息丢掉。
    """

    text: str
    clauses: list[Clause] = field(default_factory=list)
    chunks: list["Chunk"] = field(default_factory=list)
    quote: bool = False
    start: int = -1
    end: int = -1

    @property
    def clause_count(self) -> int:
        return len(self.clauses) or 1


@dataclass
class Block:
    """段落。kind 区分正文 / 对白 / 元信息（标题、注释）。"""

    sentences: list[Sentence] = field(default_factory=list)
    kind: str = "prose"        # prose / dialogue / meta
    start: int = -1
    end: int = -1

    @property
    def text(self) -> str:
        return "".join(sentence.text for sentence in self.sentences)

    @property
    def sentence_count(self) -> int:
        return len(self.sentences)


@dataclass
class Document:
    """一篇文档（通常一章）。所有 L0–L5 组件之间只传它。

    `raw` 是**规范化后的原文**，所有 span 都指向它。必须保存：
    块之间原本有 `\n\n`（甚至更多空行），只用 `\n` 拼 blocks 会让第二段之后的
    偏移整体错位 —— 而且不会报错，只会给出位置全错但看着合理的结果。
    """

    blocks: list[Block] = field(default_factory=list)
    path: str = ""
    meta: dict[str, Any] = field(default_factory=dict)
    raw: str = ""
    # 可替换的标注层（L2 及以后）。键是 "layer:provider"，多 provider 并存不覆盖。
    layers: dict[str, "LayerArtifact"] = field(default_factory=dict)

    @property
    def text(self) -> str:
        """原文（span 的坐标系）。没有 raw 时退回拼接，仅供展示。"""
        if self.raw:
            return self.raw
        return "\n\n".join(block.text for block in self.blocks)

    def sentences(self):
        for block in self.blocks:
            yield from block.sentences

    def clauses(self):
        for sentence in self.sentences():
            yield from (sentence.clauses or [Clause(sentence.text)])

    def stats(self) -> dict:
        blocks = len(self.blocks)
        sentences = sum(block.sentence_count for block in self.blocks)
        clauses = sum(sentence.clause_count for sentence in self.sentences())
        return {"blocks": blocks, "sentences": sentences, "clauses": clauses}

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Document":
        blocks = []
        for block in data.get("blocks") or []:
            sentences = []
            for sentence in block.get("sentences") or []:
                clauses = [Clause(**clause) for clause in sentence.get("clauses") or []]
                sentence = dict(sentence, clauses=clauses)
                sentences.append(Sentence(**sentence))
            blocks.append(Block(sentences=sentences, kind=block.get("kind", "prose"),
                                start=block.get("start", -1), end=block.get("end", -1)))
        return cls(blocks=blocks, path=data.get("path", ""), meta=data.get("meta") or {},
                   raw=data.get("raw", ""))

@dataclass
class Chunk:
    """短语块。start/end 是**全局偏移**，与 Clause/Token 同一套坐标系。

    为什么不用相对下标：L2 的输出会被 L4（生成）与 L5（评测）共用，
    一旦某层用相对坐标，跨层拼接就会错位且不报错。
    """

    kind: str                  # de_phrase / numeral / prep_phrase
    start: int = -1
    end: int = -1
    head: str = ""             # 中心词或标记词（如「的」前的词、介词本身）

@dataclass
class Span:
    """一个带全局 offset 的标注片段。契约 1 的原子单位。

    start/end 是**全局字符 offset**，`doc.text[start:end]` 必须能投影回原文。
    这是 L2 与 L1 之间唯一的耦合方式 —— 不共享下标、不共享对象。
    """

    start: int
    end: int
    label: str
    extra: dict[str, Any] = field(default_factory=dict)

    def text_of(self, document: "Document") -> str:
        return document.text[self.start:self.end]


@dataclass
class LayerArtifact:
    """一层由某个 provider 产出的全部 span。

    为什么要 provider 字段：F4 要「rule / hanlp / ltp 三方对比」，
    第二个 provider 不能覆盖第一个，否则对比无从做起。
    """

    layer: str                      # "L2.pos" / "L2.chunk"
    provider: str                   # "rule" / "hanlp" / "ltp"
    version: str = "1"
    spans: list[Span] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.layer}:{self.provider}"
