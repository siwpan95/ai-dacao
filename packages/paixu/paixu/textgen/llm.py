#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""润色后端：把模板生成的骨架交给本地模型改写成更自然的口语。

为什么值得做：模板引擎强在**可控**（权重、约束、可复现、零 token），弱在语言自然度；
本地模型正好相反。两者串起来 —— 骨架保证「说的是这件事」，模型只负责「说得像人话」。

三条硬约束（都是既有纪律的延续）：

1. **不在核心依赖里**：``ollama_generator`` / ``easy_ai`` 都是延迟导入，缺了给出
   可执行的安装提示，而不是让 ``import paixu`` 一起挂掉。
2. **零依赖也有一条路**：原生 Ollama HTTP（stdlib ``urllib``）兜底 —— 机器上装了
   Ollama 服务就能用，不必装任何 Python 包。
3. **失败不炸**：任何后端返回 None 或抛异常，都退回原文并在 stderr 说明一次；
   润色是锦上添花，不该让一整套生成报废。

后端探测顺序：显式指定 > ``ollama_generator`` > ``easy_ai`` > 原生 HTTP。
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from importlib.util import find_spec
from typing import Dict, Optional, Tuple


def _installed(module: str) -> bool:
    """包是否可用（不真的导入，避免副作用与耗时）。"""
    return find_spec(module) is not None

# 默认模型：小、快、中文够用；换模型走 --polish-model
DEFAULT_MODEL = "qwen2.5:7b"
DEFAULT_HOST = "http://localhost:11434"
BACKENDS = ("auto", "ollama_generator", "easy_ai", "ollama")


class PolishError(Exception):
    """后端不可用（没装库 / 服务没起 / 调用失败）。"""


@dataclass
class Prompt:
    """一条润色提示词；``text`` 占位符是必须的，``max_chars`` 可选。"""

    system: str
    user: str

    def render(self, text: str, max_chars: int = 0) -> str:
        values = {"text": text, "max_chars": max_chars}
        try:
            return self.user.format(**values)
        except (KeyError, IndexError, ValueError) as exc:
            raise PolishError(f"提示词渲染失败（检查 {'{text}'} 占位符）: {exc}") from exc


class Backend:
    """润色后端接口。"""

    name = "base"

    def polish(self, prompt: Prompt, text: str, max_chars: int = 0) -> Optional[str]:
        raise NotImplementedError


class OllamaGeneratorBackend(Backend):
    """借 paixu 的邻居仓 ``ollama_generator``（MIT）：它封装了 ollama / deepseek 两种后端。"""

    name = "ollama_generator"

    def __init__(self, model: str = DEFAULT_MODEL, temperature: float = 0.7) -> None:
        self.model = model
        self.temperature = temperature
        self._generator = None

    def _ensure(self):
        if self._generator is not None:
            return self._generator
        try:
            from ollama_generator import AITextGenerator, GenerationConfig  # 延迟导入
        except ImportError as exc:  # pragma: no cover - 取决于环境
            raise PolishError(
                "未安装 ollama_generator。安装: pip install -e <你的 repos>/ollama_generator"
            ) from exc
        config = GenerationConfig(
            backend="ollama", model=self.model, temperature=self.temperature
        )
        generator = AITextGenerator(config)
        if not generator.is_available:
            raise PolishError(
                f"ollama_generator 连不上本地 Ollama（模型 {self.model}），"
                "请确认 `ollama serve` 已启动"
            )
        self._generator = generator
        return generator

    def polish(self, prompt: Prompt, text: str, max_chars: int = 0) -> Optional[str]:
        generator = self._ensure()
        return generator.generate(prompt.render(text, max_chars), system_prompt=prompt.system)


class EasyAiBackend(Backend):
    """借 ``easy_ai``（peasy-ai，MIT）：接口是配置驱动的 AICore。

    它是框架级的（记忆、意图识别、叙事引擎），润色只用得上最薄的那一层，
    所以这里做成**尽力而为**：找不到可用的对话入口就退回原文，
    不假装适配成功。
    """

    name = "easy_ai"

    def __init__(self, model: str = "", temperature: float = 0.7) -> None:
        self.model = model
        self.temperature = temperature
        self._core = None

    def _ensure(self):
        if self._core is not None:
            return self._core
        try:
            import easy_ai  # 延迟导入
        except ImportError as exc:  # pragma: no cover - 取决于环境
            raise PolishError("未安装 peasy-ai。安装: pip install peasy-ai") from exc
        try:
            core = easy_ai.create()
        except Exception as exc:  # pragma: no cover - 配置驱动，失败方式多样
            raise PolishError(f"easy_ai.create() 失败: {exc}") from exc
        for method in ("chat", "ask", "respond", "generate"):
            if callable(getattr(core, method, None)):
                self._core = (core, method)
                return self._core
        raise PolishError("easy_ai 的 AICore 没有可用的对话方法（chat/ask/respond/generate）")

    def polish(self, prompt: Prompt, text: str, max_chars: int = 0) -> Optional[str]:
        core, method = self._ensure()
        rendered = prompt.render(text, max_chars)
        # 不同版本签名不一：先试「system + user」，再退回单参数
        try:
            return getattr(core, method)(rendered, system=prompt.system)
        except TypeError:
            return getattr(core, method)(f"{prompt.system}\n\n{rendered}")


class OllamaHttpBackend(Backend):
    """原生 Ollama HTTP：零 Python 依赖，机器上有服务就能用。"""

    name = "ollama"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        host: str = DEFAULT_HOST,
        timeout: int = 60,
        temperature: float = 0.7,
    ) -> None:
        self.model = model
        self.host = host.rstrip("/")
        self.timeout = timeout
        self.temperature = temperature

    def polish(self, prompt: Prompt, text: str, max_chars: int = 0) -> Optional[str]:
        payload = {
            "model": self.model,
            "prompt": prompt.render(text, max_chars),
            "system": prompt.system,
            "stream": False,
            "options": {"temperature": self.temperature},
        }
        request = urllib.request.Request(
            f"{self.host}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise PolishError(f"连不上 Ollama（{self.host}）: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise PolishError(f"Ollama 返回的不是 JSON: {exc}") from exc
        return body.get("response") or None


def detect_backend(
    prefer: str = "auto",
    *,
    model: str = DEFAULT_MODEL,
    host: str = DEFAULT_HOST,
    temperature: float = 0.7,
) -> Tuple[Optional[Backend], str]:
    """按优先级挑一个后端，返回 ``(后端, 说明)``；全都没有时后端为 None。

    说明文本会原样打到 stderr，所以写的是「为什么选了它」而不是给程序看的枚举。
    """
    if prefer == "ollama_generator":
        return OllamaGeneratorBackend(model, temperature), "指定 ollama_generator"
    if prefer == "easy_ai":
        return EasyAiBackend(model, temperature), "指定 easy_ai"
    if prefer == "ollama":
        return OllamaHttpBackend(model, host, temperature=temperature), "指定原生 Ollama HTTP"

    try:  # auto：装了哪个用哪个，都没有就用 HTTP 赌一把服务在跑
        if _installed("ollama_generator"):
            return OllamaGeneratorBackend(model, temperature), "探测到 ollama_generator"
        if _installed("easy_ai"):
            return EasyAiBackend(model, temperature), "探测到 easy_ai"
    except ValueError:  # 某些 import hook 会让 find_spec 抛 ValueError
        pass
    return OllamaHttpBackend(model, host, temperature=temperature), (
        f"未发现 ollama_generator / easy_ai，改用原生 Ollama HTTP（{host}）"
    )


def clean_output(text: str) -> str:
    """收拾模型输出：去包裹引号、把换行压成空格、掐掉前后空白。

    模型很爱加「好的，这是改写后的句子：」和引号。这里只做最小的机械清理，
    不做语义判断 —— 判错了宁可留着，让人一眼看出是模型写的。
    """
    text = " ".join(text.split())
    for left, right in ('""', "“”", "「」", "『』", "''"):
        if len(text) >= 2 and text.startswith(left) and text.endswith(right):
            text = text[1:-1].strip()
            break
    return text.strip()


def polish_items(
    items: list,
    backend: Backend,
    prompt: Prompt,
    *,
    max_chars: int = 0,
    cache: Optional[Dict[str, str]] = None,
) -> Tuple[list, int]:
    """逐条润色；返回 ``(新条目, 失败条数)``。

    同句命中缓存直接复用 —— 组合空间小，重复句不算少，而一次模型调用要几百毫秒。
    润色后可能与其他句子撞车，**不再去重**：去重属于骨架层（``--unique``）的职责，
    在这里做会让「给了 N 条」变成不可解释的少给。
    """
    cache = {} if cache is None else cache
    result = []
    failures = 0
    for item in items:
        source = item["text"]
        if source in cache:
            polished = cache[source]
        else:
            polished = ""
            try:
                polished = clean_output(backend.polish(prompt, source, max_chars) or "")
            except PolishError:
                raise  # 后端整体不可用，交给上层决定（不是单条失败）
            except Exception:  # 单条出错就退回原文，不让一套生成报废
                polished = ""
            if not polished:
                failures += 1
                polished = source
            cache[source] = polished
        new_item = dict(item)
        new_item["text"] = polished
        new_item["polished"] = polished != source
        result.append(new_item)
    return result, failures
