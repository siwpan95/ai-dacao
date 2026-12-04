"""textpipe：文本处理分层框架。

    L0 normalize   规范化（去噪、空白、标点口径）
    L1 segment     切分（章 → 段 → 句 → 子句）
    L2 annotate    标注（词性/短语块/依存），可插拔，默认关
    L3 structure   结构（Document / Block / Sentence / Clause / Token）
    L4 produce     生成与改写（在 tools/ 与 paixu.textgen，不在本包）
    L5 evaluate    评测（在 tools/，用本包的结构取数）

设计依据见 `docs/FRAMEWORK-V3.md`：组件 + 声明式配置 + 可插拔，
**能力都在，默认只开 L0/L1**。
"""
from .config import AnnotateConfig, NormalizeConfig, SegmentConfig, TextpipeConfig
from .normalize import PROFILES, Change, Profile, get_profile, is_clean, measure, normalize
from .pipeline import Textpipe, TextpipeResult, build
from .segment import (
    build_block,
    build_document,
    chapter_of,
    split_blocks,
    split_clauses,
    split_clauses_spans,
    split_sentences,
    split_sentences_spans,
    tokenize,
    verify_spans,
)
from .types import Block, Clause, Document, Sentence, Token

__all__ = [
    "AnnotateConfig",
    "Block",
    "Change",
    "NormalizeConfig",
    "SegmentConfig",
    "Textpipe",
    "TextpipeConfig",
    "TextpipeResult",
    "build",
    "Clause",
    "Document",
    "PROFILES",
    "Profile",
    "Sentence",
    "Token",
    "build_block",
    "build_document",
    "chapter_of",
    "get_profile",
    "is_clean",
    "measure",
    "normalize",
    "split_blocks",
    "split_clauses",
    "split_sentences",
    "split_clauses_spans",
    "split_sentences_spans",
    "tokenize",
    "verify_spans",
]
