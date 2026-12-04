#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""成品库：每次生成的文案追加存档，作为「切碎 - 回灌」的原料。

全哥的图里，脚本和粉碎机之间还有一个成品库 —— 这一步不能省：

- **它是分界线**：脚本的输出先落成品，再由粉碎机取用；而不是生成的瞬间就切碎。
  这样成品可以被发布、评审、留给别人看，切碎只是其中一种下游用途。
- **它是审计trail**：每行带 seed / 指纹 / 模板 / 骨架，事后能回答「这句怎么来的」，
  也能反查「哪个骨架用得最多」。
- **jsonl 而不是库**：一行一条、追加写、损坏只影响一行 —— 用 sqlite 会让
  「打开就能看」这件事变复杂，收益不值。

``--grind`` 认 ``.jsonl``：读 ``text`` 字段，所以成品库能直接当粉碎机的输入。
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import re
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

ARCHIVE_DIR = "output/products"
DAILY_NAME = re.compile(r"^products-(\d{8})\.jsonl$")
MANIFEST_NAME = "maintenance-log.jsonl"


def _archive_path(directory: Path, stamp: Optional[str] = None) -> Path:
    day = stamp or time.strftime("%Y%m%d")
    return directory / f"products-{day}.jsonl"


def item_id(text: str) -> str:
    """成品稳定 id：正文 sha1 前 12 位。同句同 id，跨天也能对账。"""
    return "px-" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def append_items(
    directory: Path,
    items: Iterable[Dict[str, Any]],
    *,
    seed: Optional[int] = None,
    fingerprint: str = "",
    note: str = "",
) -> Dict[str, Any]:
    """把一批成品追加到当日 jsonl，返回写入统计。"""
    directory = Path(directory).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    path = _archive_path(directory)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    count = 0
    with path.open("a", encoding="utf-8") as handle:
        for item in items:
            record = {
                "id": item_id(item.get("text", "")),
                "ts": stamp,
                "seed": seed,
                "fingerprint": fingerprint,
                "template": item.get("template", ""),
                "skeleton": item.get("skeleton", ""),
                "text": item.get("text", ""),
                "slots": item.get("slots", {}),
            }
            if note:
                record["note"] = note
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    return {"path": str(path), "count": count}


def read_texts(path: Path) -> List[str]:
    """从 jsonl 成品库读正文（供 ``--grind`` 使用）。坏行跳过，不中断。

    ``.jsonl.gz`` 也认 —— 归档后的月份包仍然是粉碎机的原料，
    否则「清理」就等于把原料删了。
    """
    texts: List[str] = []
    path = Path(path)
    try:
        if path.suffix.lower() == ".gz":
            handle = gzip.open(path, "rt", encoding="utf-8-sig")
        else:
            handle = path.open("r", encoding="utf-8-sig")
    except OSError:
        return []
    try:
        with handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                text = record.get("text") or ""
                if text:
                    texts.append(text)
    except OSError:
        return []
    return texts


def summarize(stats: Dict[str, Any]) -> str:
    return f"成品库: 写入 {stats['count']} 条 → {stats['path']}"


# --------------------------------------------------------------------------- #
# 成品库清理：日档 → 月包（gzip），校验通过才删原件
#
# 为什么这么设计（调研记账，见 docs/plans/2026-12-03-todo-feasibility.md）：
# - **按月而不是按天压缩**：日档是「当天的尾巴」，还要能被 zcat 直接看；
#   月包是冷数据，压缩比才是重点。这也是 logrotate 的 delaycompress 思路。
# - **一次成包、不做追加 member**：RFC 1952 允许 cat 多个 member，
#   Python 也能读，但「追加中途崩掉」会在包里留下半个 member；
#   重写整包 + 临时文件 + 原子 replace 才是可回滚的。
# - **校验通过才删**：行数与 sha256 双指标，任何不一致就保留原件并报错。
#   清理工具最不能犯的错，是把没备份的东西删掉。
# --------------------------------------------------------------------------- #
def _parse_day(path: Path) -> Optional[date]:
    match = DAILY_NAME.match(path.name)
    if not match:
        return None
    try:
        return datetime.strptime(match.group(1), "%Y%m%d").date()
    except ValueError:
        return None


@contextmanager
def _open_text(path: Path):
    """按魔数判断 gzip，而不是按扩展名 —— 临时文件叫 ``.tmp``，但内容是 gzip。"""
    raw = path.open("rb")
    try:
        magic = raw.read(2)
        raw.seek(0)
        if magic == b"\x1f\x8b":
            with gzip.GzipFile(fileobj=raw, mode="rb") as gz:
                with io.TextIOWrapper(gz, encoding="utf-8-sig", errors="ignore") as text:
                    yield text
        else:
            with io.TextIOWrapper(raw, encoding="utf-8-sig", errors="ignore") as text:
                yield text
    finally:
        raw.close()


def _iter_clean_lines(path: Path):
    """按统一口径读行：去行尾、跳空行、补 ``\\n``。

    写包与校验走同一个函数，哈希才有可比性。
    """
    with _open_text(path) as handle:
        for line in handle:
            line = line.rstrip("\r\n")
            if line.strip():
                yield line + "\n"


def count_records(path: Path) -> int:
    return sum(1 for _ in _iter_clean_lines(path))


def plan_maintenance(
    directory: Path,
    *,
    older_than_days: int = 30,
    today: Optional[date] = None,
) -> Dict[str, Any]:
    """盘点：哪些日档该归档、能省多少，以及整个成品库现在多大。

    只盘点，不动文件 —— 真正执行要显式 ``force=True``。
    """
    directory = Path(directory).expanduser()
    today = today or date.today()
    cutoff = today - timedelta(days=max(0, older_than_days))
    files: List[Path] = []
    by_month: Dict[str, List[Path]] = {}
    lines = 0
    size = 0
    if directory.is_dir():
        for path in sorted(directory.glob("products-*.jsonl")):
            day = _parse_day(path)
            if day is None or day >= cutoff:
                continue
            files.append(path)
            by_month.setdefault(day.strftime("%Y%m"), []).append(path)
            lines += count_records(path)
            size += path.stat().st_size
    archive_bytes = 0
    archive_lines = 0
    if directory.is_dir():
        for path in directory.glob("products-*"):
            if path.is_file():
                archive_bytes += path.stat().st_size
                if path.name.endswith(".jsonl"):
                    archive_lines += count_records(path)
    return {
        "directory": str(directory),
        "cutoff": cutoff.isoformat(),
        "older_than_days": older_than_days,
        "files": files,
        "by_month": by_month,
        "lines": lines,
        "bytes": size,
        "archive_bytes": archive_bytes,
        "archive_lines": archive_lines,
    }


def _write_bundle(target: Path, sources: List[Path]) -> Tuple[Path, int, str]:
    """把「已有月包 + 本次日档」写成一个新的 gzip（临时文件），返回行数与哈希。

    **同月包内字节相同的行只留一份**：这样「包已替换、日档还没删完就崩了」之后
    重跑不会把整月内容翻倍。两条记录若字节完全相同（同 ts、同模板、同正文），
    本来就是同一条，合并没有信息损失。
    """
    tmp = target.parent / f".{target.name}.tmp"
    hasher = hashlib.sha256()
    seen = set()
    lines = 0
    try:
        with tmp.open("wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=9) as gz:
                streams = ([target] if target.exists() else []) + list(sources)
                for path in streams:
                    for line in _iter_clean_lines(path):
                        data = line.encode("utf-8")
                        digest = hashlib.sha1(data).digest()
                        if digest in seen:
                            continue
                        seen.add(digest)
                        gz.write(data)
                        hasher.update(data)
                        lines += 1
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return tmp, lines, hasher.hexdigest()


def _verify_bundle(path: Path, expected_lines: int, expected_hash: str) -> str:
    """解压重读一遍：行数与内容哈希都要对得上，返回空串表示通过。"""
    hasher = hashlib.sha256()
    lines = 0
    try:
        for line in _iter_clean_lines(path):
            hasher.update(line.encode("utf-8"))
            lines += 1
    except (OSError, EOFError) as exc:
        return f"解压失败: {type(exc).__name__}: {exc}"
    if lines != expected_lines:
        return f"行数不符: {lines} != {expected_lines}"
    if hasher.hexdigest() != expected_hash:
        return "内容哈希不符"
    return ""


def maintain(
    directory: Path,
    *,
    older_than_days: int = 30,
    force: bool = False,
    today: Optional[date] = None,
) -> Dict[str, Any]:
    """归档 + 压缩 + 校验 + 删除日档。``force=False`` 时只演练，不碰文件。"""
    plan = plan_maintenance(directory, older_than_days=older_than_days, today=today)
    report: Dict[str, Any] = {
        "ok": True,
        "dry_run": not force,
        "directory": plan["directory"],
        "cutoff": plan["cutoff"],
        "files": len(plan["files"]),
        "lines": plan["lines"],
        "bytes": plan["bytes"],
        "archive_bytes": plan["archive_bytes"],
        "archive_lines": plan["archive_lines"],
        "bundles": [],
        "removed": [],
        "errors": [],
        "warnings": [],
    }
    if not force or not plan["files"]:
        return report

    directory_path = Path(plan["directory"])
    for month, sources in sorted(plan["by_month"].items()):
        target = directory_path / f"products-{month}.jsonl.gz"
        before_bytes = sum(path.stat().st_size for path in sources)
        source_lines = sum(count_records(path) for path in sources)
        merged = target.exists()
        try:
            tmp, lines, digest = _write_bundle(target, sources)
        except Exception as exc:  # 写包失败：原件一律不动
            report["errors"].append(f"{month}: 写包失败 {type(exc).__name__}: {exc}")
            continue
        problem = _verify_bundle(tmp, lines, digest)
        if problem:
            tmp.unlink(missing_ok=True)
            report["errors"].append(f"{month}: 校验未过（{problem}），日档保留")
            continue
        tmp.replace(target)
        after_bytes = target.stat().st_size
        try:
            _append_manifest(
                directory_path,
                {
                    "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "bundle": target.name,
                    "month": month,
                    "merged": merged,
                    "source_files": [path.name for path in sources],
                    "source_lines": source_lines,
                    "source_bytes": before_bytes,
                    "bundle_lines": lines,
                    "bundle_bytes": after_bytes,
                    "sha256": digest,
                },
            )
        except OSError as exc:
            # 流水是审计用的，不是安全闸：包已校验通过，不能因为它写不了就留着日档
            report["warnings"].append(f"{month}: 归档流水写入失败（{exc}），包本身已校验通过")
        for path in sources:
            try:
                path.unlink()
            except OSError as exc:
                # 包已校验通过，删不掉只是留了个副本；下次重跑靠包内字节去重，不会翻倍
                report["errors"].append(f"{month}: 删除 {path.name} 失败（{exc}）")
                continue
            report["removed"].append(str(path))
        report["bundles"].append(
            {
                "month": month,
                "path": str(target),
                "sources": len(sources),
                "source_lines": source_lines,
                "source_bytes": before_bytes,
                "lines": lines,
                "bytes": after_bytes,
                "merged": merged,
            }
        )
    report["ok"] = not report["errors"]
    return report


def _append_manifest(directory: Path, record: Dict[str, Any]) -> None:
    """留一张「哪个日档进了哪个包」的流水；删完之后还能举证。"""
    with (directory / MANIFEST_NAME).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def _human_bytes(value: int) -> str:
    size = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"  # pragma: no cover


def summarize_maintenance(report: Dict[str, Any]) -> List[str]:
    """把维护结果变成几行能读的报告。"""
    if not Path(report["directory"]).is_dir():
        return [f"成品库: {report['directory']} 不存在，没有可整理的内容"]
    lines = [
        f"成品库: {report['directory']} ｜ 现有 {_human_bytes(report['archive_bytes'])}"
        f"（日档 {report['archive_lines']:,} 行）"
    ]
    if not report["files"]:
        lines.append("没有到期的日档：不用清理（清理只处理 N 天前的文件，今天的不动）")
        return lines
    months = sorted({item["month"] for item in report["bundles"]}) or []
    pending = f"{report['files']} 个日档 / {report['lines']:,} 行 / {_human_bytes(report['bytes'])}"
    if report["dry_run"]:
        lines.append(f"待归档: {pending}（截止 {report['cutoff']}）")
        lines.append("演练模式：没有改动任何文件；加 --force 才真正压缩并删除日档")
        return lines
    for item in report["bundles"]:
        saved = item["source_bytes"] - item["bytes"]
        ratio = (saved / item["source_bytes"] * 100) if item["source_bytes"] else 0.0
        action = "并入" if item["merged"] else "新建"
        lines.append(
            f"{action} {Path(item['path']).name}: {item['sources']} 个日档 / "
            f"{item['source_lines']:,} 行 → {_human_bytes(item['bytes'])}"
            f"（省 {_human_bytes(saved)}，{ratio:.0f}%）"
        )
    lines.append(f"删除日档: {len(report['removed'])} 个（行数与 sha256 双校验通过后才删）")
    if months:
        lines.append(f"归档流水: {Path(report['directory']) / MANIFEST_NAME}")
    for error in report["errors"]:
        lines.append(f"未处理: {error}")
    for warning in report.get("warnings", []):
        lines.append(f"提示: {warning}")
    return lines
