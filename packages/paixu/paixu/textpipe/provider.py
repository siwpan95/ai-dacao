"""F4：L2Provider 接口 + 投影 + 三个 provider。

### 为什么要「provider + 投影」两层，而不是让 provider 直接写 token.pos

模型自带分词 ≠ L1 切分。HanLP 会把「推开门」切成 `推开/门` 或 `推/开门`，
而 L1 是字级（`推/开/门`）。若让 provider 直接写 `token.pos`，就得让每个 provider
自己处理边界对齐 —— 同一段逻辑写三遍，且各写各的错法。

所以拆成两层：
- **provider 只做一件事**：`analyze(text) -> [(片段, 标签)]`，忠于模型自己的切分；
- **投影层统一裁决**：把任意切分投影回 L1 单元，规则只有一条 ——
  **以 L1 单元边界为准**。外部片段跨 L1 边界就按 L1 边界切开，`split=True`。

这样换 provider 不改投影，换投影不改 provider。

### 三条边界裁决（写死在这里，不留给调用方猜）

| 情形 | 裁决 |
|---|---|
| 外部片段完全落在一个 L1 单元内 | 该单元取外部标签 |
| 外部片段跨多个 L1 单元 | 按 L1 边界切开，每段都取该标签，标 `split=True` |
| L1 单元没有被任何外部片段覆盖 | 标 `UNK`（**不猜**） |
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field

from .annotate import RuleAnnotator
from .labels import normalize_chunk, normalize_pos
from .segment import tokenize
from .types import Document, LayerArtifact, Span


@dataclass
class ProviderInfo:
    name: str
    available: bool
    reason: str = ""
    license_note: str = ""


class L2Provider:
    """provider 基类。子类只实现 `analyze`（和按需的 `available`）。"""

    name = "base"
    license_note = ""

    def available(self) -> ProviderInfo:
        return ProviderInfo(name=self.name, available=True, license_note=self.license_note)

    def analyze(self, text: str) -> list[tuple[str, str]]:
        """返回 `[(片段文本, 标签)]`，顺序即原文顺序。"""
        raise NotImplementedError


class RuleProvider(L2Provider):
    """规则版：包装 `RuleAnnotator`，输出字级片段。零依赖，永远可用。

    `lexicon` 可选：自动生成的高频字表（`tools/build_lexicon.py` 产出）。
    **只用 `setdefault` 补缺**，绝不覆盖手写词典 —— 手写的 300 字有明确依据，
    自动推断只有「末字规则 + 默认 n」，可靠性差一档。
    """

    name = "rule"

    def __init__(self, lexicon: dict | str | None = None) -> None:
        self._rule = RuleAnnotator()
        self.lexicon_size = 0
        if lexicon:
            self._load_lexicon(lexicon)

    def _load_lexicon(self, lexicon: dict | str) -> None:
        import json
        import pathlib

        if isinstance(lexicon, str):
            path = pathlib.Path(lexicon)
            if not path.is_file():
                return
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            data = lexicon
        entries = data.get("entries", data if isinstance(data, list) else [])
        for item in entries:
            word = item.get("word") if isinstance(item, dict) else None
            pos = item.get("pos") if isinstance(item, dict) else None
            if not word or not pos:
                continue
            if word not in self._rule_lexicon:
                self._rule_lexicon[word] = pos
                self.lexicon_size += 1

    @property
    def _rule_lexicon(self) -> dict:
        from .annotate import LEXICON

        return LEXICON

    def analyze(self, text: str) -> list[tuple[str, str]]:
        tokens = tokenize(text, "char")
        self._rule.pos(tokens)
        return [(token.text, token.pos) for token in tokens]


class ExternalProvider(L2Provider):
    """外部模型适配器基类：懒加载 + 明确报错 + 不静默降级。

    **不 import 任何三方库**，只在 `__init__` 里用 importlib 探测。
    这样「装了就启用、没装就报错」，而不是装没装都返回空结果 ——
    静默降级会让人以为在用模型，实际拿到的是规则版或空。
    """

    module = ""

    def __init__(self, config: dict | None = None) -> None:
        self.config = config or {}
        self._impl = None
        self._error = ""
        self._load()

    def _load(self) -> None:
        if not self.module:
            self._error = "未指定 module"
            return
        try:
            importlib.import_module(self.module)
        except ImportError:
            # 每个 provider 的许可约束不同，不能共用一句 —— 实测把 HanLP 的说明
            # 复制到 LTP 上，会让人以为 LTP 也受同一限制（那是没核实过的推测）
            self._error = (f"未安装 {self.module}。{self.license_note}"
                           f"本仓不随包分发，需自装并自担许可。")
            return
        try:
            self._impl = self._build()
        except Exception as exc:  # noqa: BLE001 - 模型下载/加载失败都要报清楚
            self._error = f"{type(exc).__name__}: {exc}"

    def _build(self):
        raise NotImplementedError

    def available(self) -> ProviderInfo:
        return ProviderInfo(name=self.name, available=self._impl is not None,
                            reason=self._error, license_note=self.license_note)

    def analyze(self, text: str) -> list[tuple[str, str]]:
        if self._impl is None:
            raise RuntimeError(f"provider {self.name} 不可用：{self._error}")
        return self._analyze(text)

    def _analyze(self, text: str) -> list[tuple[str, str]]:
        raise NotImplementedError


class HanLPProvider(ExternalProvider):
    """HanLP 2.x。`pip install hanlp` 后可用；模型许可需自行确认。"""

    name = "hanlp"
    module = "hanlp"
    license_note = "中文模型「仅供研究与教学使用」；多语种 CC BY-NC-SA 4.0。商用需自行取得授权。"

    def _build(self):
        import hanlp

        model = self.config.get("model")
        if model:
            return hanlp.load(model)
        # 分词 + 词性两个小模型。不用 mtl 联合模型：那个体积大得多，
        # 而三方对比只需要 tok + pos 两项。
        tok = hanlp.load(hanlp.pretrained.tok.COARSE_ELECTRA_SMALL_ZH)
        pos = hanlp.load(hanlp.pretrained.pos.CTB9_POS_ELECTRA_SMALL)
        return {"tok": tok, "pos": pos}

    def _analyze(self, text: str):
        bundle = self._impl
        tokens = bundle["tok"](text)
        flat = [str(token) for token in (tokens[0] if tokens and isinstance(tokens[0], list)
                                         else tokens)]
        tags = bundle["pos"](flat)
        if tags and isinstance(tags[0], list):
            tags = tags[0]
        return [(word, str(tag)) for word, tag in zip(flat, tags)]


class LTPProvider(ExternalProvider):
    """LTP 4.x。`pip install ltp` 后可用。"""

    name = "ltp"
    module = "ltp"
    # 已核实（ltp.ai / GitHub README 原文）：
    # 「面向国内外大学、中科院各研究所以及个人研究者免费开放源代码，
    #   但如上述机构和个人将该平台用于商业目的（如企业合作项目等）则需要付费。
    #   除上述机构以外的企事业单位，如申请使用该平台，需付费。」
    # 比 HanLP 更严：连个人研究者商用都要付费。所以**不作为推荐项**。
    license_note = "哈工大 LTP：个人研究者商用需付费，企事业单位一律需付费（原文见源码注释）。"

    def _build(self):
        from ltp import LTP

        return LTP(self.config.get("model") or "LTP/small")

    def _analyze(self, text: str):
        output = self._impl.pipeline([text], tasks=["cws", "pos"])
        words = output.cws[0]
        tags = output.pos[0]
        return [(str(word), normalize_pos(str(tag))) for word, tag in zip(words, tags)]


class StanzaProvider(ExternalProvider):
    """Stanza（Stanford NLP）。**三个外部方案里唯一可商用的**。

    Stanza 的代码与 `zh-hans` 模型都是 Apache-2.0（HuggingFace 模型卡明写
    `License: apache-2.0`），允许商用与再分发。对比：
    - HanLP：中文模型「仅供研究与教学使用」
    - LTP 4：个人研究者商用需付费，企事业单位一律需付费

    中文模型约 240 MB。默认只跑 tokenize + pos —— 句法分析在本仓用不上，
    开着只会拖慢加载。
    """

    name = "stanza"
    module = "stanza"
    license_note = "代码与 zh-hans 模型均为 Apache-2.0，可商用（HuggingFace 模型卡注明）。"

    def _build(self):
        import stanza

        return stanza.Pipeline(
            self.config.get("lang", "zh-hans"),
            processors=self.config.get("processors", "tokenize,pos"),
            use_gpu=bool(self.config.get("use_gpu", False)),
            verbose=False,
            download_method=None,      # 不自动下载；缺模型时报错让人自己下
        )

    def _analyze(self, text: str):
        document = self._impl(text)
        items = []
        for sentence in document.sentences:
            for word in sentence.words:
                items.append((word.text, word.upos or "X"))
        return items


PROVIDERS: dict[str, type[L2Provider]] = {
    "rule": RuleProvider,
    "hanlp": HanLPProvider,
    "ltp": LTPProvider,
    "stanza": StanzaProvider,
}


def get_provider(name: str = "rule", config: dict | None = None) -> L2Provider:
    key = (name or "rule").lower()
    if key not in PROVIDERS:
        raise KeyError(f"未知 provider：{name}（可选 {sorted(PROVIDERS)}）")
    if key == "rule":
        return RuleProvider((config or {}).get("lexicon"))
    return PROVIDERS[key](config)


def available_providers(config: dict | None = None) -> dict[str, ProviderInfo]:
    result = {}
    for name, factory in PROVIDERS.items():
        try:
            instance = factory(config) if name != "rule" else RuleProvider()
            result[name] = instance.available()
        except Exception as exc:  # noqa: BLE001
            result[name] = ProviderInfo(name=name, available=False, reason=str(exc))
    return result


# ---------------------------------------------------------------------------
# 投影层：把任意切分投影回 L1 单元
# ---------------------------------------------------------------------------

def project_spans(text: str, tokens: list, items: list[tuple[str, str]],
                  base: int = 0) -> tuple[list[Span], int, int]:
    """把 `[(片段, 标签)]` 投影到给定的 token 列表上。

    `text` 是这些 token 所在的文本（子句），`base` 是它在文档里的起点，
    返回的 Span 用**文档全局坐标**。

    三条裁决（与模块 docstring 一致）：
    - 片段完全落在 token 内 → 取该标签
    - 片段跨多个 token → 每个 token 都取该标签，`split=True`
    - token 未被覆盖 → `UNK`

    第三条是重点：**没覆盖就是没覆盖，不猜**。猜出来的标签会让下游以为模型真认识。
    """
    located: list[tuple[int, int, str]] = []
    cursor = 0
    skipped = 0
    for snippet, tag in items:
        if not snippet:
            continue
        at = text.find(snippet, cursor)
        if at < 0:
            at = text.find(snippet)          # 容忍外部顺序与原文略有出入
        if at < 0:
            skipped += 1
            continue
        located.append((at, at + len(snippet), normalize_pos(tag)))
        cursor = at + len(snippet)

    spans: list[Span] = []
    splits = 0
    for token in tokens:
        if not token.text:
            continue
        start = token.start - base
        end = token.end - base
        covering = [(s, e, tag) for s, e, tag in located if s < end and e > start]
        if not covering:
            spans.append(Span(start=token.start, end=token.end, label="UNK",
                              extra={"source": "uncovered"}))
            continue
        s, e, tag = covering[0]
        split = s < start or e > end
        if split:
            splits += 1
        spans.append(Span(start=token.start, end=token.end, label=tag,
                          extra={"split": True} if split else {}))
    return spans, splits, skipped


def run_provider(document: Document, provider: L2Provider, *,
                 with_chunks: bool = True) -> dict:
    """用 provider 标注整篇，写 layers 并回填 `token.pos`。"""
    info = provider.available()
    if not info.available:
        raise RuntimeError(f"provider {provider.name} 不可用：{info.reason}")

    all_spans: list[Span] = []
    total_splits = total_skipped = 0

    for sentence in document.sentences():
        for clause in sentence.clauses or []:
            if not clause.tokens:
                clause.tokens = tokenize(clause.text, base=clause.start)
            items = provider.analyze(clause.text)
            spans, splits, skipped = project_spans(
                clause.text, clause.tokens, items, base=clause.start)
            total_splits += splits
            total_skipped += skipped
            for span, token in zip(spans, clause.tokens):
                token.pos = span.label
                all_spans.append(span)

    chunk_spans: list[Span] = []
    if with_chunks:
        # chunk 统一由规则算，用投影后的 POS —— 不让每个 provider 各写一套。
        # 业务规则不进适配器，这条在 F4 规格里明确要求。
        annotator = RuleAnnotator()
        for sentence in document.sentences():
            sentence.chunks = annotator.chunk(sentence)
            for chunk in sentence.chunks:
                chunk_spans.append(Span(start=chunk.start, end=chunk.end,
                                        label=normalize_chunk(chunk.kind),
                                        extra={"head": chunk.head}))

    document.layers[f"L2.pos:{provider.name}"] = LayerArtifact(
        layer="L2.pos", provider=provider.name, spans=all_spans)
    document.layers[f"L2.chunk:{provider.name}"] = LayerArtifact(
        layer="L2.chunk", provider=provider.name, spans=chunk_spans)
    return {"provider": provider.name, "spans": len(all_spans), "splits": total_splits,
            "skipped": total_skipped, "chunks": len(chunk_spans)}
