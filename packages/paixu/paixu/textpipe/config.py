"""框架的装配层：配置 + 统一入口。

**为什么默认必须是「直通」而不是「不接线」**：

`enabled: false` 时每个方法都立刻返回原值，调用方可以**无条件调用**，行为与不接线完全一致。
这跟「不接线」的区别在于：链路是完整的、可测的、可一行开启的，而不是死代码。
用 `--textpipe` 一开即可切到真实处理，不需要改调用方。

反过来说，`enabled: true` 但配置写错（比如写死一个更差的实现）才是真正的风险 ——
那是「配置被启用后挡死更好路径」。所以本模块的纪律是：
**每项配置都必须真的被读、必须有默认值、必须能被 `describe()` 报出来**。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass
class NormalizeConfig:
    profile: str = "zh_prose"
    nfkc: bool = False
    homoglyph: bool = False


@dataclass
class SegmentConfig:
    word: str = "char"          # char / jieba / bpe


@dataclass
class AnnotateConfig:
    pos: str = "off"            # off / rule / external
    chunk: str = "off"          # off / rule
    dep: str = "off"            # off / hanlp / ltp（需自装 + 自担许可）


@dataclass
class TextpipeConfig:
    enabled: bool = False
    normalize: NormalizeConfig = field(default_factory=NormalizeConfig)
    segment: SegmentConfig = field(default_factory=SegmentConfig)
    annotate: AnnotateConfig = field(default_factory=AnnotateConfig)

    @classmethod
    def from_dict(cls, data: dict | None) -> "TextpipeConfig":
        data = data or {}
        return cls(
            enabled=bool(data.get("enabled", False)),
            normalize=NormalizeConfig(**(data.get("normalize") or {})),
            segment=SegmentConfig(**(data.get("segment") or {})),
            annotate=AnnotateConfig(**(data.get("annotate") or {})),
        )

    @classmethod
    def from_env(cls, environ: dict | None = None) -> "TextpipeConfig":
        """独立脚本用环境变量装配（tools/ 里没有 cordis 容器）。

        变量与 cordis 字段一一对应，避免两套配置语义漂移：
          AI_DACAO_TEXTPIPE=1           总开关
          AI_DACAO_TEXTPIPE_PROFILE     normalize.profile
          AI_DACAO_TEXTPIPE_WORD        segment.word
          AI_DACAO_TEXTPIPE_POS         annotate.pos
        """
        env = os.environ if environ is None else environ
        enabled = str(env.get("AI_DACAO_TEXTPIPE", "")).lower() in ("1", "true", "on", "yes")
        return cls(
            enabled=enabled,
            normalize=NormalizeConfig(profile=env.get("AI_DACAO_TEXTPIPE_PROFILE", "zh_prose")),
            segment=SegmentConfig(word=env.get("AI_DACAO_TEXTPIPE_WORD", "char")),
            annotate=AnnotateConfig(pos=env.get("AI_DACAO_TEXTPIPE_POS", "off")),
        )

    @classmethod
    def resolve(cls, config: dict | None = None, environ: dict | None = None) -> "TextpipeConfig":
        """优先取显式配置（cordis），否则取环境变量。两者都没有就是关。"""
        if config is not None:
            return cls.from_dict(config)
        return cls.from_env(environ)

    def describe(self) -> dict:
        """报出当前装配状态。

        为什么要它：配置写了没人读、或读了不生效，是最难发现的缺陷
        （本项目已中过两次：`input_hash` 指向不存在的文件、`tokens` 写死旧词表）。
        调用方可以随时打印这个字典，确认「我以为开的东西真的开了」。
        """
        return {
            "enabled": self.enabled,
            "normalize": {"profile": self.normalize.profile, "nfkc": self.normalize.nfkc,
                          "homoglyph": self.normalize.homoglyph},
            "segment": {"word": self.segment.word},
            "annotate": {"pos": self.annotate.pos, "chunk": self.annotate.chunk,
                         "dep": self.annotate.dep},
        }
