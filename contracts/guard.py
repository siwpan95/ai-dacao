"""写入前校验的入口：默认告警，`PEASY_STRICT=1` 时抛错。

两档是刻意的：改造期历史数据可能带旧字段，直接 fail 会让整条流水线不可用；
但「只告警」又不能长期存在——否则契约等于装饰。所以用环境变量切档，
并在 CONSTRUCTION-LOG 里记下切档日期。
"""
from __future__ import annotations

import os
import sys
from typing import Any, List

from .validate import validate


class ContractError(RuntimeError):
    """数据不满足契约。code 供 CLI 与日志识别。"""

    code = "CONTRACT_INVALID"

    def __init__(self, kind: str, problems: List[str]) -> None:
        self.kind = kind
        self.problems = problems
        super().__init__(f"{kind} 不满足契约：{problems[0]}" + (f"（共 {len(problems)} 条）" if len(problems) > 1 else ""))


def strict() -> bool:
    return os.environ.get("PEASY_STRICT") == "1"


def guard(kind: str, payload: Any, where: str = "") -> List[str]:
    """校验一个对象；返回问题列表（空 = 通过）。

    strict 模式下有问题即抛 ContractError，调用方不必自己判断。
    """
    problems = validate(kind, payload, where)
    if not problems:
        return []
    if strict():
        raise ContractError(kind, problems)
    print(f"[contract] {kind} 告警（{len(problems)} 条）：{problems[0]}", file=sys.stderr)
    return problems


def guard_file(kind: str, path: str, limit: int = 5) -> List[str]:
    from .validate import validate_file

    problems = validate_file(kind, path, limit=limit)
    if problems and strict():
        raise ContractError(kind, problems)
    if problems:
        print(f"[contract] {path} 告警（{len(problems)} 条）：{problems[0]}", file=sys.stderr)
    return problems
