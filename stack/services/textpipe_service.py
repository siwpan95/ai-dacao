"""textpipe 服务：把分层框架接进 cordis 容器。

**为什么现在就建服务，而不是等有需求再说**：配置写了没人读 = 死配置；
服务不在容器里 = 接线不完整，将来要用还得再改三处。所以现在建好，
默认 `enabled: false`，每个方法直接返回原值（见 `Textpipe` 的短路逻辑）。

调用方可以无条件 `ctx.textpipe.normalize(text)`，
关着的时候它返回原文、零成本；开着就真的处理。

**一处必须警惕的地方**：`describe()` 必须能被外部打印出来。
本项目已经中过两次「配置看着有值、实际没生效」（`input_hash` 指向不存在的文件、
`tokens` 写死旧词表），所以装配状态要能随时自查，而不是等出错才发现。
"""
from __future__ import annotations

from cordis import Service

from paixu.textpipe import build


class TextpipeService(Service):
    def __init__(self, ctx, config=None):
        super().__init__(ctx, "textpipe")
        # config 为 None（没写配置段）时退回环境变量；两者都没有就是关
        self.pipe = build(config)

    @property
    def enabled(self) -> bool:
        return self.pipe.enabled

    def normalize(self, text: str):
        """返回 TextpipeResult；关闭时 `text` 原样、`changes` 为空。"""
        return self.pipe.normalize(text)

    def process(self, text: str, path: str = "", line_filter=None):
        return self.pipe.process(text, path=path, line_filter=line_filter)

    def document(self, text: str, path: str = "", line_filter=None):
        return self.pipe.document(text, path=path, line_filter=line_filter)

    def tokens(self, text: str):
        return self.pipe.tokens(text)

    def describe(self) -> dict:
        return self.pipe.describe()
