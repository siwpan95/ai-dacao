"""契约校验器：读 JSON Schema 执行一个**最小子集**，不引 jsonschema / pydantic。

为什么自己做而不装 jsonschema：本仓的纪律是「换机即跑」，核心依赖只有 pypinyin；
为 7 个 schema 装一个三方库，会让 CI 与离线环境多一处失败点。这里实现的子集
（type / required / properties / items / enum / 长度 / 数值范围 / pattern / additionalProperties）
覆盖了本仓全部 schema 用到的关键字；用到子集之外的关键字时**显式报错**，
不静默跳过——静默跳过等于「校验器自己骗自己」。

用法：
    from contracts.validate import validate, validate_file
    problems = validate("dataset", {"text": "x"})        # -> ["label: 缺少必填字段"]
    problems = validate_file("dataset", "data/train.jsonl")
"""
from __future__ import annotations

import json
import pathlib
import re
from typing import Any, Dict, List, Optional, Tuple

SCHEMA_DIR = pathlib.Path(__file__).resolve().parent / "schemas"

# kind -> (schema 文件, 文件形态)
KINDS: Dict[str, Tuple[str, str]] = {
    "dataset": ("dataset.v1.json", "jsonl"),
    "dataset-manifest": ("dataset-manifest.v1.json", "json"),
    "label": ("label.v1.json", "jsonl"),
    "selected": ("selected.v1.json", "jsonl"),
    "report": ("report.v1.json", "json"),
    "ledger": ("ledger.v1.json", "json"),
    "pipeline-state": ("pipeline-state.v1.json", "json"),
}

# 本校验器实现的关键字白名单；schema 里出现别的就报错，避免「以为校验了其实没校验」
SUPPORTED = {
    "$schema", "title", "description", "type", "required", "properties",
    "additionalProperties", "items", "minItems", "minProperties", "enum",
    "minLength", "maxLength", "pattern", "minimum", "maximum", "default",
}

_TYPE_CHECKS = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


class SchemaError(RuntimeError):
    """schema 本身不合法（不是数据不合法）。"""


def load_schema(kind: str) -> Dict[str, Any]:
    if kind not in KINDS:
        raise SchemaError(f"未知契约类型：{kind}（可用：{'/'.join(sorted(KINDS))}）")
    name, _ = KINDS[kind]
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


def _check(schema: Dict[str, Any], value: Any, path: str, out: List[str]) -> None:
    unknown = set(schema) - SUPPORTED
    if unknown:
        raise SchemaError(f"{path or '<root>'}: schema 用了未实现的关键字 {sorted(unknown)}")

    expected = schema.get("type")
    if expected:
        checker = _TYPE_CHECKS.get(expected)
        if checker is None:
            raise SchemaError(f"{path}: 未知 type {expected}")
        if not checker(value):
            out.append(f"{path or '<root>'}: 类型应为 {expected}，实际 {type(value).__name__}")
            return

    if "enum" in schema and value not in schema["enum"]:
        out.append(f"{path}: 值 {value!r} 不在 {schema['enum']}")

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            out.append(f"{path}: 长度 {len(value)} < {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            out.append(f"{path}: 长度 {len(value)} > {schema['maxLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            out.append(f"{path}: 不匹配 {schema['pattern']}")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            out.append(f"{path}: {value} < 最小值 {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            out.append(f"{path}: {value} > 最大值 {schema['maximum']}")

    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                out.append(f"{path}.{key}" if path else f"{key}: 缺少必填字段")
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            child = f"{path}.{key}" if path else key
            if key in props:
                _check(props[key], item, child, out)
            elif extra is False:
                out.append(f"{child}: 未声明的字段")
            elif isinstance(extra, dict):
                _check(extra, item, child, out)
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            out.append(f"{path}: 字段数 {len(value)} < {schema['minProperties']}")

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            out.append(f"{path}: 元素数 {len(value)} < {schema['minItems']}")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                _check(item_schema, item, f"{path}[{index}]", out)


def validate(kind: str, payload: Any, where: str = "") -> List[str]:
    """校验单个对象，返回问题列表（空 = 通过）。where 用于错误定位（如 行号）。"""
    problems: List[str] = []
    _check(load_schema(kind), payload, "", problems)
    if where:
        return [f"{where} {p}" for p in problems]
    return problems


def validate_file(kind: str, path: str | pathlib.Path,
                  limit: Optional[int] = None) -> List[str]:
    """校验整份文件。jsonl 逐行校验并带行号；json 整体校验。"""
    name, shape = KINDS[kind]
    target = pathlib.Path(path)
    if not target.is_file():
        return [f"{target}: 文件不存在"]

    problems: List[str] = []
    if shape == "json":
        try:
            payload = json.loads(target.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            return [f"{target.name}: JSON 解析失败 {exc}"]
        return validate(kind, payload)

    for number, line in enumerate(target.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"行 {number}: JSON 解析失败 {exc}")
            continue
        problems.extend(validate(kind, row, f"行 {number}:"))
        if limit and len(problems) >= limit:
            problems.append(f"...（已截断，超过 {limit} 条）")
            return problems
    return problems
