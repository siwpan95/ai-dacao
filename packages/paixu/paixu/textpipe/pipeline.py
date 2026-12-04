"""框架统一入口：一处装配，所有层从它取。

三个约定，都是为了「默认零影响 + 一行开启」：

1. **`enabled=False` 时每个方法立刻返回原值**，不做任何计算 ——
   调用方可以无条件调用，不需要 `if service:` 判断。这就是「接线但不启用」。
2. **`document()` 的结果会被缓存**（按文本），因为 L1 切分比 L0 贵，
   而同一段文本在 review / select / span 里会被反复用到。
3. **每层都可单独关**：`annotate.pos=off` 不影响 `normalize`，反之亦然。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .annotate import Annotator, annotate_document, get_annotator
from .config import TextpipeConfig
from .normalize import Change, normalize
from .segment import build_document, tokenize
from .types import Document, Token


@dataclass
class TextpipeResult:
    """规范化结果：文本 + 改动清单 + 是否真的动过。"""

    text: str
    changes: list[Change] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.changes)


class Textpipe:
    """装配好的文本处理链。由 `build(cordis_config)` 或 `build(env=True)` 得到。"""

    def __init__(self, config: TextpipeConfig | None = None) -> None:
        self.config = config or TextpipeConfig()
        self._annotator: Annotator | None = None
        self._cache: dict[str, Document] = {}

    @property
    def enabled(self) -> bool:
        return self.config.enabled

    @property
    def annotator(self) -> Annotator:
        if self._annotator is None:
            self._annotator = get_annotator(self.config.annotate.pos)
        return self._annotator

    # ---------------- L0 ----------------
    def normalize(self, text: str) -> TextpipeResult:
        if not self.enabled:
            return TextpipeResult(text=text)
        clean, changes = normalize(text, self.config.normalize.profile)
        return TextpipeResult(text=clean, changes=changes)

    # ---------------- L1 + L3 ----------------
    def document(self, text: str, path: str = "", line_filter=None,
                 clause_filter=None) -> Document:
        """构建结构。

        **关闭时也构建** —— L3 是基础设施（切分），不是可选增强（L0 规范化、L2 标注才是）。
        这样调用方永远只调这一个方法，不需要「开了走新路、关着走旧路」的分叉；
        关闭时得到的就是「纯切分」，与旧的 load_paragraphs 语义一致。
        """
        key = f"{path}\x00{len(text)}\x00{hash(text)}\x00{line_filter is not None}\x00{clause_filter is not None}"
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        document = build_document(text, path=path, line_filter=line_filter,
                                  clause_filter=clause_filter)
        if len(self._cache) > 32:
            self._cache.clear()
        self._cache[key] = document
        return document

    # ---------------- L1 词切分 ----------------
    def tokens(self, text: str) -> list[Token]:
        if not self.enabled:
            return []
        return tokenize(text, self.config.segment.word)

    # ---------------- L2 ----------------
    def annotate(self, document: Document) -> Document:
        if not self.enabled or self.config.annotate.pos == "off":
            return document
        return annotate_document(document, self.annotator)

    # ---------------- 一步到位 ----------------
    def process(self, text: str, path: str = "", line_filter=None,
                clause_filter=None) -> Document:
        """规范化 → 切分 → 标注。关闭时返回空 Document（零成本）。"""
        clean = self.normalize(text).text
        document = self.document(clean, path=path, line_filter=line_filter,
                                 clause_filter=clause_filter)
        return self.annotate(document)

    def describe(self) -> dict:
        return self.config.describe()


def build(config: dict | None = None, environ: dict | None = None) -> Textpipe:
    return Textpipe(TextpipeConfig.resolve(config, environ))
