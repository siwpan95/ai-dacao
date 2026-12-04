"""L2 标注：词性 / 短语块 / 依存。默认全关。

**为什么内置只到「词性 + 短语块」**：这两样用规则能做到有用（虚词表 + 后缀）。
依存/成分句法用规则做不出可靠结果 —— 硬做会得到「看起来像树、实际没信息量」的东西，
比不做更糟。所以它们的接口留着、实现留空，由外部适配器填。

**为什么句法模型不能随仓分发**：HanLP 中文模型明写「仅供研究与教学使用」，
多语种模型 CC BY-NC-SA 4.0；Stanford CoreNLP 是 GPL-3（传染）。
分发即违约，与本仓 MIT-0 冲突。所以 `dep=hanlp` 需要用户自装、自担许可。

    python -m paixu.textpipe.annotate --text "他推开门，屋里没有人。" --pos rule
"""
from __future__ import annotations

import re

from .types import Clause, Document, Sentence, Token

# 字级虚词表。字级 token 下没法做多字词，所以按「字」归类，
# 对短语块够用（块边界由虚词决定，不需要精确词性）。
FUNCTION_CHARS = set(
    "的地得了着过吗呢吧啊呀嘛"
    "在从对把被给向往于到随着比除了"
    "和与或但而且因为所以"
    "我你他她它您咱谁这那哪"
    "是不没很就都也还很太更最"
)
NUMERAL_CHARS = set("零一二三四五六七八九十百千万亿两")
PUNCT_CHARS = set("，。！？；：、…—「」『』“”‘’（）《》〈〉·,.!?;:")

DE = "的"
ASPECT = set("了着过")
PREPOSITIONS = set("在从对把被给向往于到随着比除了")


class Annotator:
    """标注器基类：实现 `available` 与 `tag`，未实现的置 None。"""

    name = "base"
    pos = None
    chunk = None
    dep = None

    @property
    def available(self) -> bool:
        return any(callable(getattr(self, attr, None)) for attr in ("pos", "chunk", "dep"))


class RuleAnnotator(Annotator):
    """规则版：字级词性 + 虚词边界的短语块。零依赖，默认关。

    词性只分四类（`func` / `num` / `punct` / `content`），不做细分 ——
    字级切分下，细分词性必然错得比它对得多。
    """

    name = "rule"

    def pos(self, tokens: list[Token]) -> list[Token]:
        for token in tokens:
            char = token.text[-1] if token.text else ""
            if char in PUNCT_CHARS:
                token.pos = "punct"
            elif char in NUMERAL_CHARS:
                token.pos = "num"
            elif char in FUNCTION_CHARS:
                token.pos = "func"
            else:
                token.pos = "content"
        return tokens

    def chunk(self, sentence: Sentence) -> list[dict]:
        """按虚词边界切短语块，只标三类有明确形式标记的：

        - `de_phrase`：`X 的 Y` 里的 `X 的`（定语块）
        - `numeral`：数词 + 量词
        - `prep_phrase`：介词 + 宾语（到下一个虚词或标点）
        """
        tokens = [token for clause in (sentence.clauses or []) for token in clause.tokens]
        if not tokens:
            return []
        self.pos(tokens)
        chunks: list[dict] = []
        index = 0
        while index < len(tokens):
            token = tokens[index]
            if token.text == DE and index > 0:
                chunks.append({"kind": "de_phrase", "start": max(0, index - 1),
                               "end": index + 1, "head": tokens[index - 1].text})
            elif token.text in PREPOSITIONS:
                end = index + 1
                while end < len(tokens) and tokens[end].pos not in ("func", "punct"):
                    end += 1
                chunks.append({"kind": "prep_phrase", "start": index, "end": end,
                               "head": token.text})
            elif token.pos == "num":
                end = index + 1
                while end < len(tokens) and tokens[end].pos == "num":
                    end += 1
                if end < len(tokens) and tokens[end].pos == "content":
                    end += 1          # 量词
                chunks.append({"kind": "numeral", "start": index, "end": end,
                               "head": "".join(item.text for item in tokens[index:end])})
            index += 1
        return chunks


class OffAnnotator(Annotator):
    """显式关闭。所有能力为 None，调用方拿不到结果就当没标注。"""

    name = "off"


class ExternalAnnotator(Annotator):
    """外部适配器占位：HanLP / LTP 等。

    这里**不 import 任何三方库**，只在构造时尝试，失败给明确错误。
    这样「装了就启用、没装就报错」，不会静默降级 ——
    静默降级会让人以为在用句法，实际拿的是空结果。
    """

    name = "external"

    def __init__(self, backend: str = "hanlp") -> None:
        self.backend = backend
        self._nlp = None
        try:
            import hanlp  # noqa: F401

            if backend == "hanlp":
                self._nlp = hanlp.load(hanlp.pretrained.mtl.CLOSE_TOK_POS_NER_SRL_DEP_SDP_CON_ELECTRA_SMALL_ZH)
        except ImportError as exc:
            raise RuntimeError(
                f"backend={backend} 需要先安装对应库（pip install hanlp）；"
                "注意其**中文预训练模型仅供研究与教学使用**，商用需自行取得授权。"
                "本仓不随包分发任何句法模型。"
            ) from exc
        except Exception as exc:  # noqa: BLE001 - 模型下载/加载失败
            raise RuntimeError(f"{backend} 加载失败：{type(exc).__name__} {exc}") from exc


REGISTRY: dict[str, type[Annotator]] = {
    "off": OffAnnotator,
    "rule": RuleAnnotator,
}


def get_annotator(name: str = "off", **options) -> Annotator:
    """按名字取标注器。`off` 是默认值，也是唯一零开销的档位。"""
    key = (name or "off").lower()
    if key in REGISTRY:
        return REGISTRY[key]()
    raise KeyError(
        f"未知标注器：{name}（内置 {sorted(REGISTRY)}；"
        "外部后端需先装库并注册，见 docs/FRAMEWORK-V3.md）"
    )


def register(name: str, factory: type[Annotator]) -> None:
    """外部适配器注册入口（装好 HanLP 后调它把 backend 接进来）。"""
    REGISTRY[name.lower()] = factory


def annotate_document(document: Document, annotator: Annotator) -> Document:
    """对整篇标注。`off` 时直接返回，不做任何遍历 —— 默认档必须零开销。"""
    if annotator is None or not annotator.available:
        return document
    from .segment import tokenize

    for sentence in document.sentences():
        for clause in sentence.clauses or []:
            if annotator.pos:
                # 惰性切词：off 档不走这里，默认零开销；
                # 需要标注时才为每个子句生成 Token
                if not clause.tokens:
                    clause.tokens = tokenize(clause.text)
                annotator.pos(clause.tokens)
    return document


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="L2 标注演示")
    parser.add_argument("--text", required=True)
    parser.add_argument("--pos", default="rule", choices=sorted(REGISTRY) + ["external"])
    args = parser.parse_args()

    from .segment import build_document

    document = build_document(args.text)
    annotator = get_annotator(args.pos)
    annotate_document(document, annotator)
    for sentence in document.sentences():
        tags = " ".join(f"{token.text}/{token.pos}" for clause in sentence.clauses for token in clause.tokens)
        print(tags)
        for chunk in (annotator.chunk(sentence) if annotator.chunk else []):
            print(f"   {chunk['kind']}: {chunk['head']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
