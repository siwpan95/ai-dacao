"""L2 标注：词性 / 短语块 / 依存。默认全关。

**规则版的定位**：不拼精度，而是提供一个**零依赖、确定性、可回归的 baseline**。
它的价值在两点 —— 给 F4（外部模型适配器）当对照组，给 F5（评测收口）当稳定输入。
所以它必须满足三条硬约束：

1. **全覆盖不抛异常**：每个 token 都有 pos，未命中一律兜底。
   标注器在语料里遇到生僻字就崩，等于不可用。
2. **确定性**：同样输入必须同样输出，不依赖字典迭代顺序、不依赖哈希种子。
   所有规则按固定顺序匹配，冲突时先命中者胜。
3. **坐标贴 L1**：pos 打在 L1 的 Token 上，chunk 用全局 offset，
   绝不另起一套下标。span 一旦错层，L4/L5 拿到的就是「看着合理但位置全错」的结果。

**为什么内置只到「词性 + 短语块」**：这两样用规则能做到有用（虚词表 + 后缀）。
依存/成分句法用规则做不出可靠结果 —— 硬做会得到「看起来像树、实际没信息量」的东西，
比不做更糟。接口留着、实现留空，由外部适配器填。

**为什么句法模型不随仓分发**：HanLP 中文模型明写「仅供研究与教学使用」，
多语种 CC BY-NC-SA 4.0；Stanford CoreNLP 是 GPL-3（传染）。分发即违约。

    python -m paixu.textpipe.annotate --text "他把册子放在案上，翻到第三页。" --pos rule
"""
from __future__ import annotations

import re

from .labels import normalize_chunk
from .segment import tokenize
from .types import Chunk, Document, LayerArtifact, Sentence, Span, Token

# ---------------------------------------------------------------------------
# 词性标签（简化集，够 L4/L5 用）
# ---------------------------------------------------------------------------
#   n 名词 / v 动词 / a 形容词 / d 副词 / p 介词 / c 连词
#   u 助词 / m 数词 / q 量词 / r 代词 / w 标点 / x 未知（兜底）

PUNCT = set("，。！？；：、…—「」『』“”‘’（）《》〈〉·,.!?;:")

# 第一层：词典（确定性最高，命中即返回）
LEXICON: dict[str, str] = {}
for _char in "的地得着了过吗呢吧啊呀嘛":
    LEXICON[_char] = "u"
# 注意：不要把这些字再放进上面的助词组。实测「着」同时出现在两组时，
# 后赋值的 p 组会覆盖 u 组，`亮着` 的「着」被当成介词，介词短语一路吞到句末。
for _char in "在从对把被给向往于到随比除":
    LEXICON[_char] = "p"
for _char in "和与或但而且因为所以虽然如果":
    LEXICON[_char] = "c"
for _char in "我你他她它您咱谁这那哪":
    LEXICON[_char] = "r"
for _char in "很就都也还太更最没不":
    LEXICON[_char] = "d"
for _char in "是有了在":
    LEXICON.setdefault(_char, "v")      # 高频动词/助动词：与介词冲突时按先登记者胜
for _char in "个只条张页片块根本册支件样年月日天岁秒分点层间套双对":
    LEXICON[_char] = "q"

# 高频实词字表（非「只补 gold 里出现的字」——下面这些在任何中文文本里都高频）。
# 字级切分下没法判断多字词，所以按「这个字最常充当什么词性」归类。
# 覆盖率是规则版的及格线：1/3 的字落 UNK 时，下游拿到的信息量接近于零。
for _char in "人门屋案窗灯院墙口墨纸字话纹玉兰书册页笔桌地面山河水火风天云":
    LEXICON.setdefault(_char, "n")
for _char in "上下里外中前后左右旁":
    LEXICON.setdefault(_char, "n")      # 方位词在简化集里归名词
for _char in "推 开 起 走 进 散 成 渗 洇 挪 拿 放 站 坐 蹲 翻 抄 问 答 应 看 说 写 想 拉 扯 压 按 递 接 扔 捡 踢 踩 跑 跳 落 升 沉 浮 盖 开 关 灭 亮 熄".split():
    LEXICON.setdefault(_char, "v")
for _char in "安静老新旧好快慢高低长短冷热黑白明暗干净":
    LEXICON.setdefault(_char, "a")

# 序数/第几个：`第三页` 的「第」不是名词
LEXICON["第"] = "m"

NUMERAL = set("零一二三四五六七八九十百千万亿两")

# 第二层：正则（整段匹配比单字词典更可靠时用）
NUMERAL_RE = re.compile(r"^[零一二三四五六七八九十百千万亿两]+$")


class RuleAnnotator:
    """规则版标注器。三层规则，按确定性从高到低匹配。"""

    name = "rule"

    # ---------------- POS ----------------
    def pos(self, tokens: list[Token]) -> list[Token]:
        """给每个 token 打词性。**保证每个 token 都有值**，未命中给兜底。"""
        for index, token in enumerate(tokens):
            next_text = tokens[index + 1].text if index + 1 < len(tokens) else ""
            token.pos = self._pos_of(token.text, next_text)
        return tokens

    def _pos_of(self, text: str, next_text: str = "") -> str:
        if not text:
            return "x"
        # 第 1 层：词典
        if text in PUNCT:
            return "w"
        if text in LEXICON:
            return LEXICON[text]
        # 第 1.5 层：上下文 —— 后接体标记的字多半是动词（`亮着` `蹲着` `开得`）
        if next_text in ("了", "着", "过", "得"):
            return "v"
        # 第 2 层：正则（多字数字串）
        if NUMERAL_RE.match(text):
            return "m"
        # 第 3 层：后缀/上下文规则
        if text.endswith("们"):
            return "r"
        if text.endswith(("地", "然", "尔")) and len(text) > 1:
            return "d"
        if text.endswith(("子", "儿", "头", "者", "手", "册", "页", "纸", "字")):
            return "n"
        if text.endswith(("走", "说", "看", "写", "放", "拿", "站", "坐", "翻", "抄", "问", "答")):
            return "v"
        # 兜底：绝不返回空，但**必须返回 UNK 而不是 n**。
        # 用 n 兜底等于把「未知」伪装成「名词」：评测准确率虚高、错误类型被掩盖，
        # F4 的外部对比也会失真。代价是基线数字下降，但那个下降才是真实的。
        return "UNK"

    # ---------------- Chunk ----------------
    def chunk(self, sentence: Sentence) -> list[Chunk]:
        """按虚词边界切短语块。start/end 直接用 token 的全局 offset，不另算。

        **必须逐子句扫**：跨子句收集 token 会丢掉子句边界，介词短语就会
        一路吞到下一个子句（实测 `把册子放在案上，翻到第三页` 里，
        `到` 的宾语吞掉了整句剩下的部分）。
        """
        chunks: list[Chunk] = []
        for clause in sentence.clauses or []:
            chunks.extend(self._chunk_clause(clause))
        return chunks

    def _chunk_clause(self, clause) -> list[Chunk]:
        tokens = [token for token in clause.tokens if token.text]
        if not tokens:
            return []
        if not any(token.pos for token in tokens):
            self.pos(tokens)

        chunks: list[Chunk] = []
        index = 0
        while index < len(tokens):
            token = tokens[index]
            # 「X 的」：定语块。X 至少一个字，且不是标点
            if token.text == "的" and index > 0 and tokens[index - 1].pos != "w":
                # 左边界要往前扩到虚词/标点/动词：只取一个字会让「纸上的」
                # 变成「上的」（实测 F1 因此掉 0.19）
                begin = index - 1
                while begin > 0 and tokens[begin - 1].pos not in ("u", "p", "c", "w", "v"):
                    begin -= 1
                chunks.append(Chunk(kind="DP", start=tokens[begin].start,
                                    end=token.end, head=tokens[index - 1].text))
            # 介词 + 宾语（到下一个虚词/标点为止）
            elif token.pos == "p":
                end = index + 1
                while end < len(tokens) and tokens[end].pos not in ("p", "c", "w", "u", "v"):
                    end += 1
                if end > index + 1:
                    chunks.append(Chunk(kind="PP", start=token.start,
                                        end=tokens[end - 1].end, head=token.text))
            # 数词 + 量词
            elif token.pos == "m":
                end = index + 1
                while end < len(tokens) and tokens[end].pos == "m":
                    end += 1
                if end < len(tokens) and tokens[end].pos == "q":
                    end += 1
                chunks.append(Chunk(kind="NUMP", start=token.start, end=tokens[end - 1].end,
                                    head="".join(item.text for item in tokens[index:end])))
            index += 1
        return chunks


class OffAnnotator:
    """显式关闭。所有能力为 None，调用方拿不到结果就当没标注。"""

    name = "off"


class ExternalAnnotator:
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
        except ImportError as exc:
            raise RuntimeError(
                f"backend={backend} 需要先安装对应库（pip install hanlp）；"
                "注意其**中文预训练模型仅供研究与教学使用**，商用需自行取得授权。"
                "本仓不随包分发任何句法模型。"
            ) from exc


REGISTRY: dict[str, type] = {
    "off": OffAnnotator,
    "rule": RuleAnnotator,
}


def get_annotator(name: str = "off", **options):
    key = (name or "off").lower()
    if key in REGISTRY:
        return REGISTRY[key]()
    raise KeyError(
        f"未知标注器：{name}（内置 {sorted(REGISTRY)}；"
        "外部后端需先装库并注册，见 docs/FRAMEWORK-V3.md）"
    )


def register(name: str, factory) -> None:
    """外部适配器注册入口（装好 HanLP 后调它把 backend 接进来）。"""
    REGISTRY[name.lower()] = factory


def annotate_document(document: Document, annotator, *, with_chunks: bool = True) -> Document:
    """对整篇标注。`off` 时直接返回，不做任何遍历 —— 默认档必须零开销。

    契约：`annotate(doc) -> doc`。原地填充 `token.pos` 与 `sentence.chunks`，
    不新建结构 —— 因为 span 是全局坐标，复制一份反而容易错层。
    """
    if annotator is None or getattr(annotator, "name", "off") == "off":
        return document

    for sentence in document.sentences():
        for clause in sentence.clauses or []:
            if not clause.tokens:
                # 惰性切词：off 档不走这里，所以默认零开销；
                # base=clause.start 保证 token 的 offset 是全局坐标
                clause.tokens = tokenize(clause.text, base=clause.start)
            if hasattr(annotator, "pos"):
                annotator.pos(clause.tokens)
        if with_chunks and hasattr(annotator, "chunk"):
            sentence.chunks = annotator.chunk(sentence)

    _write_layers(document, annotator)
    return document


def _write_layers(document: Document, annotator) -> None:
    """把本次标注写成 layers 产物，供多 provider 并存对比（契约 1）。

    同时保留 `token.pos` / `sentence.chunks` 作为默认 provider 的投影：
    调用方直接用它们时不必关心 layers 的存在。
    """
    provider = getattr(annotator, "name", "unknown")
    pos_spans: list[Span] = []
    chunk_spans: list[Span] = []
    for sentence in document.sentences():
        for clause in sentence.clauses or []:
            for token in clause.tokens:
                if token.text:
                    pos_spans.append(Span(start=token.start, end=token.end,
                                          label=token.pos or "UNK"))
        for chunk in sentence.chunks:
            chunk_spans.append(Span(start=chunk.start, end=chunk.end,
                                    label=normalize_chunk(chunk.kind),
                                    extra={"head": chunk.head}))

    document.layers[f"L2.pos:{provider}"] = LayerArtifact(
        layer="L2.pos", provider=provider, spans=pos_spans)
    document.layers[f"L2.chunk:{provider}"] = LayerArtifact(
        layer="L2.chunk", provider=provider, spans=chunk_spans)


def annotate(text: str, pos: str = "rule") -> Document:
    """便捷入口：从文本一步到已标注的 Document。"""
    from .segment import build_document

    document = build_document(text)
    return annotate_document(document, get_annotator(pos))


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="L2 标注演示（规则版）")
    parser.add_argument("--text", required=True)
    parser.add_argument("--pos", default="rule", choices=sorted(REGISTRY) + ["external"])
    args = parser.parse_args()

    document = annotate(args.text, args.pos)
    for sentence in document.sentences():
        tags = " ".join(f"{token.text}/{token.pos}" for clause in sentence.clauses
                        for token in clause.tokens)
        print(tags)
        for chunk in sentence.chunks:
            snippet = document.text[chunk.start:chunk.end]
            print(f"   {chunk.kind:<12} [{chunk.start}:{chunk.end}] {snippet!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
