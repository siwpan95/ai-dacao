#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自研 12.25M 的 chat template（ChatML，2026-12-08）。

为什么用 ChatML 而不是自定义格式：
  自研模型的分词器是 Qwen2-1.5B 的（output/tokenizer/qwen2-1.5b-tokenizer.json），
  其 added_tokens 里已含 <|im_start|> / <|im_end|> / <|endoftext|>，
  所以可以零成本复用 ChatML，且与 Qwen3-4B 路径的模板语义一致，
  两条路线可以共用同一份评测集与同一套解析逻辑。

三个函数：
  render(messages, add_generation_prompt)   渲染成模板文本
  parse(text)                               反向解析（round-trip 校验用）
  assistant_spans(text)                     标出 assistant 内容区间（算 loss 用）

约束：
  - 只接受 system / user / assistant 三种角色；
  - 消息正文不得包含模板控制符（防注入）；
  - 正文首尾空白会被清理，中间内容原样保留。
"""
from __future__ import annotations

import re
from typing import Iterable

IM_START = "<|im_start|>"
IM_END = "<|im_end|>"
EOS = "<|im_end|>"
ROLES = ("system", "user", "assistant")
CONTROL_TOKENS = (IM_START, IM_END, "<|endoftext|>")


class TemplateError(ValueError):
    """模板渲染/解析失败。"""


def _clean(content: str) -> str:
    if not isinstance(content, str):
        raise TemplateError(f"消息内容必须是字符串，得到 {type(content).__name__}")
    for token in CONTROL_TOKENS:
        if token in content:
            raise TemplateError(f"消息内容含控制符 {token}，拒绝渲染")
    return content.strip()


def render(messages: Iterable[dict], add_generation_prompt: bool = True) -> str:
    """把 messages 渲染成 ChatML 文本。

    Args:
        messages: [{"role": "system|user|assistant", "content": "..."}]
        add_generation_prompt: 末尾是否追加 "<|im_start|>assistant\\n"

    Returns:
        渲染后的完整文本，以换行结尾。
    """
    parts: list[str] = []
    for idx, msg in enumerate(messages):
        role = msg.get("role")
        if role not in ROLES:
            raise TemplateError(f"第 {idx} 条消息角色非法：{role!r}（只允许 {ROLES}）")
        content = _clean(msg.get("content", ""))
        parts.append(f"{IM_START}{role}\n{content}{IM_END}\n")

    if add_generation_prompt:
        parts.append(f"{IM_START}assistant\n")
    return "".join(parts)


_BLOCK_RE = re.compile(
    r"<\|im_start\|>(system|user|assistant)\n(.*?)<\|im_end\|>\n",
    re.S,
)


def parse(text: str) -> list[dict]:
    """把 ChatML 文本解析回 messages。

    只解析完整的消息块；末尾未闭合的 "<|im_start|>assistant\\n"（生成提示）
    会被忽略，不会当成一条空消息。
    """
    messages: list[dict] = []
    for match in _BLOCK_RE.finditer(text):
        messages.append({"role": match.group(1), "content": match.group(2)})
    return messages


def assistant_spans(text: str) -> list[tuple[int, int]]:
    """返回所有 assistant 内容正文的区间 [start, end)。

    用途：SFT 训练时只在 assistant 内容上算 loss，其余位置置 -100。
    区间不含角色标记与换行，只覆盖正文本身。
    """
    spans: list[tuple[int, int]] = []
    for match in _BLOCK_RE.finditer(text):
        if match.group(1) != "assistant":
            continue
        spans.append(match.span(2))
    return spans


def check_roundtrip(messages: list[dict]) -> list[str]:
    """渲染 → 解析 → 比对，返回问题列表（空表示通过）。"""
    problems: list[str] = []
    rendered = render(messages)
    back = parse(rendered)

    if len(back) != len(messages):
        problems.append(f"消息条数不一致：渲染前 {len(messages)}，解析回 {len(back)}")
        return problems

    for idx, (src, got) in enumerate(zip(messages, back)):
        if src["role"] != got["role"]:
            problems.append(f"第 {idx} 条角色不一致：{src['role']} → {got['role']}")
        if _clean(src["content"]) != got["content"]:
            problems.append(f"第 {idx} 条内容不一致：{src['content'][:20]!r} → {got['content'][:20]!r}")
    return problems


if __name__ == "__main__":
    sample = [
        {"role": "system", "content": "你是一个严谨的助手。"},
        {"role": "user", "content": "记住编号 ZQ-4471。"},
        {"role": "assistant", "content": "好的，已记录 ZQ-4471。"},
        {"role": "user", "content": "编号是什么？"},
    ]
    text = render(sample)
    print(text)
    print("--- 解析回 ---")
    for m in parse(text):
        print(m)
    print("--- assistant 区间 ---", assistant_spans(text))
    print("--- round-trip ---", check_roundtrip(sample) or "通过")
