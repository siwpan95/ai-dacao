#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文风规范自检：把 write 的《文风卡》变成可计算的约束满足率（CSR）。

为什么这件事该由 paixu 做，而不是「把 write 当素材库」：

write 真正值钱的不是它的正文，而是它把「什么叫合格的中文」写成了**数**——
平均句长 14–20、短句占比 ≥50%、单句逗号 ≤1、破折号 ≤1 次/千字……
这是一份可执行的质量基准；正文只是这份基准的样本。

所以这里不做「像不像人」的判别（那是 `--eval-contrast` 的事），
而是逐条问：**这批文本满不满足规范？哪一条最不满足？**
可控生成研究里管这个叫约束满足率（constraint satisfaction rate）：
比一个总分有用，因为它直接告诉你下一刀砍哪里。

口径说明：文风卡自己写明「参考区间取自样本，必须用本书试稿实测覆盖」。
所以这份 profile 是起点，不是通用标准；human 基线也一起打出来，
两边都不达标就说明该换 profile，而不是文本有问题。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Sequence

from . import splitter
from .eval import load_records

DEFAULT_PROFILE = Path(__file__).resolve().parent / "content" / "styles" / "write-v1.yaml"

CONSTRAINT_LABELS = {
    "avg_chars": "平均句长",
    "short_share_8": "短句占比(≤8)",
    "short_share_15": "短句占比(≤15)",
    "long_share_25": "长句占比(>25)",
    "long_share_35": "长句占比(>35)",
    "max_chars": "最长句",
    "comma_violations": "逗号超标句",
    "dash_per_100": "破折号/百字",
    "semicolon_per_1000": "分号/千字",
    "cv": "句长 CV",
}


def load_profile(path: Path = DEFAULT_PROFILE) -> Dict[str, Any]:
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - textgen 本身就依赖 PyYAML
        raise RuntimeError("文风 profile 是 YAML，需要 PyYAML：pip install PyYAML") from exc
    path = Path(path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"找不到文风 profile: {path}")
    data = yaml.safe_load(path.read_text("utf-8")) or {}
    if "constraints" not in data:
        raise ValueError(f"{path} 缺少 constraints 段")
    return data


def _split(texts: Sequence[str]) -> List[str]:
    sentences: List[str] = []
    for text in texts:
        parts = [part.strip() for part in splitter.split_sentences(text)]
        sentences.extend(part for part in parts if part)
    return sentences


def measure(texts: Sequence[str], profile: Dict[str, Any]) -> Dict[str, float]:
    """句级指标 + 标点密度；返回的是**原始值**，判定交给 ``check``。"""
    sentences = _split(texts)
    if not sentences:
        return {}
    lengths = [len(sentence) for sentence in sentences]
    total_chars = sum(lengths) or 1
    comma_violations = sum(1 for sentence in sentences if sentence.count("，") >= 2)
    dashes = sum(text.count("——") for text in texts)
    banned = profile.get("banned") or []
    hits = sum(1 for text in texts for word in banned if word in text)
    mean = sum(lengths) / len(lengths)
    variance = sum((length - mean) ** 2 for length in lengths) / len(lengths)
    semicolons = sum(text.count("；") for text in texts)
    return {
        "sentences": len(sentences),
        "avg_chars": mean,
        "short_share_8": sum(1 for length in lengths if length <= 8) / len(lengths),
        "short_share_15": sum(1 for length in lengths if length <= 15) / len(lengths),
        "long_share_25": sum(1 for length in lengths if length > 25) / len(lengths),
        "long_share_35": sum(1 for length in lengths if length > 35) / len(lengths),
        "max_chars": max(lengths),
        "comma_violations": comma_violations / len(sentences),
        "dash_per_100": dashes / total_chars * 100,
        "semicolon_per_1000": semicolons / total_chars * 1000,
        "cv": (variance ** 0.5) / mean if mean else 0.0,
        "banned_per_100": hits / total_chars * 100,
    }


def check(metrics: Dict[str, float], profile: Dict[str, Any]) -> Dict[str, bool]:
    rules = profile.get("constraints") or {}
    if not metrics:
        return {name: False for name in rules}
    passed: Dict[str, bool] = {}
    for name, rule in rules.items():
        value = metrics.get(name, 0.0)
        ok = True
        if "min" in rule:
            ok = ok and value >= float(rule["min"])
        if "max" in rule:
            ok = ok and value <= float(rule["max"])
        passed[name] = ok
    return passed


def calibrate(profile: Dict[str, Any], human: Dict[str, float]) -> Dict[str, Dict[str, float]]:
    """按本书 human 样本校准阈值（文风卡 §1.6.1 的做法：用自己的试稿覆盖参考区间）。

    容差按指标类型分：占比类 ±5 个百分点，密度类 ×1.25–1.5，长度类 ±15%，
    最大值 +5%。目的是让 human 成为**这本书的**基准线，而不是给 human 发满分。
    """
    rules = profile.get("constraints") or {}
    out: Dict[str, Dict[str, float]] = {}
    for name, rule in rules.items():
        value = human.get(name)
        current = dict(rule)
        if value is None:
            out[name] = current
            continue
        share = "share" in name or name == "comma_violations"
        if "min" in current:
            current["min"] = round(max(0.0, value - 0.05) if share else value * 0.85, 3 if share else 1)
        if "max" in current:
            if name == "dash_per_100":
                current["max"] = round(value * 1.5 + 0.05, 2)
            elif name == "semicolon_per_1000":
                current["max"] = round(value * 1.25 + 1.0, 1)
            elif name == "max_chars":
                current["max"] = round(value * 1.05, 1)
            elif share:
                current["max"] = round(min(1.0, value + 0.05), 3)
            else:
                current["max"] = round(value * 1.15, 1)
        out[name] = current
    return out


def _row(name: str, human: float, machine: float, rule: Dict[str, Any], ok_h: bool, ok_m: bool) -> str:
    if "min" in rule and "max" in rule:
        spec = f"{rule['min']}–{rule['max']}"
    elif "min" in rule:
        spec = f"≥{rule['min']}"
    else:
        spec = f"≤{rule['max']}"
    if "share" in name or name == "comma_violations":
        fmt = lambda value: f"{value:.0%}"  # noqa: E731
    elif "per_" in name or name == "cv":
        fmt = lambda value: f"{value:.2f}"  # noqa: E731
    else:
        fmt = lambda value: f"{value:.1f}"  # noqa: E731
    mark = lambda ok: "✓" if ok else "✗"  # noqa: E731
    return f"  {CONSTRAINT_LABELS.get(name, name):<16} {fmt(human):>8} {fmt(machine):>10} {spec:>10}   {mark(ok_h):>3} / {mark(ok_m):<3}"


def compare(
    directory: Path,
    *,
    profile_path: Path = DEFAULT_PROFILE,
    calibrate_to_human: bool = False,
) -> Dict[str, Any]:
    profile = load_profile(profile_path)
    records = load_records(directory)
    grouped: Dict[str, List[str]] = {}
    for record in records:
        grouped.setdefault(record["label"], []).append(record["text"])
    if "machine" not in grouped or "human" not in grouped:
        raise ValueError("文风自检需要 human 与 machine 两类样本（用 --human-from 导出对比集）")
    human = measure(grouped["human"], profile)
    machine = measure(grouped["machine"], profile)
    constraints = profile.get("constraints") or {}
    if calibrate_to_human:
        constraints = calibrate(profile, human)
        profile = {**profile, "constraints": constraints}
    return {
        "directory": str(Path(directory)),
        "profile": profile.get("id", Path(profile_path).stem),
        "source": profile.get("source", ""),
        "human": human,
        "machine": machine,
        "human_checks": check(human, profile),
        "machine_checks": check(machine, profile),
        "constraints": constraints,
        "calibrated": calibrate_to_human,
    }


def summarize(report: Dict[str, Any]) -> List[str]:
    human, machine = report["human"], report["machine"]
    rules = report["constraints"]
    lines = [
        f"文风规范自检: {report['directory']}（profile {report['profile']}"
        + ("，已按 human 校准）" if report.get("calibrated") else "）"),
        f"  来源: {report['source']}" if report.get("source") else "",
        f"  样本: human {int(human.get('sentences', 0))} 句 / machine {int(machine.get('sentences', 0))} 句",
        "  指标                human    machine       规范     human / machine",
    ]
    lines = [line for line in lines if line]
    for name, rule in rules.items():
        lines.append(
            _row(
                name,
                human.get(name, 0.0),
                machine.get(name, 0.0),
                rule,
                report["human_checks"].get(name, False),
                report["machine_checks"].get(name, False),
            )
        )
    human_csr = sum(report["human_checks"].values()) / max(1, len(report["human_checks"]))
    machine_csr = sum(report["machine_checks"].values()) / max(1, len(report["machine_checks"]))
    lines.append(f"  约束满足率: human {human_csr:.0%} / machine {machine_csr:.0%}")
    lines.append(f"  禁用词命中/百字: human {human.get('banned_per_100', 0):.2f} / machine {machine.get('banned_per_100', 0):.2f}（只报数，不判定）")
    if human_csr < 0.5:
        lines.append("  提示: human 基线也过不了半数约束 —— 这份 profile 与语料不匹配，先校准再考核")
    return lines
