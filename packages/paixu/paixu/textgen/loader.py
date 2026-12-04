#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""内容加载：扫描 → 解析 → 合并，外加「对接 paixu 输出」的文本词库源。

两条来源在同一个 ``Pack`` 里汇合：

1. **结构化内容包**（``pack.yaml`` + ``templates/`` + ``lexicons/`` +
   ``modifiers/``），按文档 §二/§三 的 YAML 形状；
2. **paixu 的 output/**：一个 ``.txt`` = 一个槽位，一行 = 一个词条。
   这正是本仓的接缝 —— 词表用 ``paixu`` 排过（剥编号、按拼音序、去重），
   顺手还能用行首编号当权重（``3. 打工人`` 的 3）。

第 2 条不引新格式：它就是 ``paixu`` 一直在读写的那个文本行格式，
所以「先用 paixu 整理词表，再喂给生成器」不需要任何中间转换。

优先级：文本词库 < 内置 base < 用户包（``priority`` 越大越后合并，
同 ID 模板后者覆盖前者、词条则追加）。
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from ..normalize import normalize_line, strip_number_prefix
from ..workspace import SUPPORTED_SUFFIXES
from .models import Entry, Modifier, Pack, SlotDef, Template
from .validator import ContentError

# 内置内容包随包分发（pip 安装后依然可用）
BUILTIN_CONTENT_DIR = Path(__file__).with_name("content")

# 包元信息：YAML 是主选，JSON 是不装 PyYAML 时的备选路线（文档 §三）
PACK_META_NAMES = ("pack.yaml", "pack.yml", "pack.json")
_DATA_SUFFIXES = (".yaml", ".yml", ".json")
_TEXT_PRIORITY = -1  # 文本词库最先合并：只加词条，不覆盖任何东西
_MAX_SCAN_DEPTH = 3

# 注释行里的槽位声明：# slot: 主角 / #slot 主角
_SLOT_DIRECTIVE = re.compile(r"^#\s*slot\s*[:：\s]\s*(?P<slot>.+?)\s*$", re.IGNORECASE)
# 行首编号 + 分隔符，用作权重；分隔符后紧跟数字（1.5 倍）不算
_WEIGHT_PREFIX = re.compile(r"^[\s（(\[]*(?P<weight>\d+)\s*[）)\].、,，:：](?!\d)")
# 列表符号：只剥这几类，不碰引号书名号 —— 「开会」是文案的一部分，
# 而 paixu 排序键用的 lstrip 会把左引号一起吃掉，那对内容是错的。
_LIST_BULLET = re.compile(r"^[\s\-–—•·*>+▪●○◆※]+")


# --------------------------------------------------------------------------- #
# 读文件
# --------------------------------------------------------------------------- #
def _load_data(path: Path) -> Any:
    """读 YAML 或 JSON；YAML 需要可选依赖 PyYAML。"""
    if path.suffix.lower() == ".json":
        return json.loads(path.read_text("utf-8"))
    try:
        import yaml  # 延迟导入：让「只排英文/纯文本词库」的用户不必装 PyYAML
    except ImportError as exc:  # pragma: no cover - 取决于运行环境
        raise ContentError(
            f"解析 {path.name} 需要 PyYAML。请安装: pip install 'paixu[textgen]'"
            "（或把内容包改写成 .json）"
        ) from exc
    return yaml.safe_load(path.read_text("utf-8"))


def _data_files(directory: Path) -> List[Path]:
    if not directory.is_dir():
        return []
    return sorted(
        path
        for path in directory.iterdir()
        if path.is_file() and path.suffix.lower() in _DATA_SUFFIXES
    )


# --------------------------------------------------------------------------- #
# 结构化内容包
# --------------------------------------------------------------------------- #
def _parse_entries(raw: Any, source: str) -> List[Entry]:
    """词条既可以是裸字符串，也可以是 {text, weight, tags, excludes}。"""
    entries: List[Entry] = []
    for item in raw or []:
        if isinstance(item, str):
            entries.append(Entry(text=item, source=source))
        elif isinstance(item, dict):
            entries.append(
                Entry(
                    text=str(item.get("text", "")),
                    weight=float(item.get("weight", 1.0)),
                    tags=set(item.get("tags") or ()),
                    excludes=set(item.get("excludes") or ()),
                    source=source,
                )
            )
        else:
            raise ContentError(f"{source}: 词条必须是字符串或对象，收到 {type(item).__name__}")
    return entries


def _parse_modifier(raw: Dict[str, Any], source: str) -> Modifier:
    return Modifier(
        slot=str(raw.get("slot", "")),
        position=str(raw.get("position", "prefix")),
        entries=_parse_entries(raw.get("entries"), source),
    )


def _find_meta(root: Path) -> Optional[Path]:
    """返回包元信息文件（pack.yaml / pack.json），没有则 None。"""
    for name in PACK_META_NAMES:
        candidate = root / name
        if candidate.is_file():
            return candidate
    return None


# --------------------------------------------------------------------------- #
# schema 迁移链
# --------------------------------------------------------------------------- #
# key 是「源版本」，value 是把它升一级的函数。要升到 schema 2 时注册
# ``MIGRATIONS[1] = migrate_1_to_2`` 即可，``latest_schema()`` 自动变成 2 ——
# 「版本号 = 迁移函数数量 + 1」，从根上避免「忘了改版本号」。
MIGRATIONS: Dict[int, Callable[[Dict[str, Any]], Dict[str, Any]]] = {}


def latest_schema() -> int:
    """当前程序支持的最高 schema 版本。"""
    return max(MIGRATIONS) + 1 if MIGRATIONS else 1


def migrate_meta(meta: Dict[str, Any], source: str = "") -> Dict[str, Any]:
    """把包元信息逐级迁移到最新 schema。

    三条纪律（调研里被反复确认的）：迁移函数**幂等**、一次**只前进一步**、
    迁移完再走同一套 ``validate`` —— 迁移写错会在校验层暴露，而不是污染下游。
    """
    version = int(meta.get("schema", 1))
    latest = latest_schema()
    if version > latest:
        raise ContentError(
            f"{source}: schema {version} 比本程序支持的 {latest} 更高，"
            "拒绝加载（升级程序，或把内容包降级）"
        )
    while version < latest:
        migrate = MIGRATIONS.get(version)
        if migrate is None:
            raise ContentError(f"{source}: 缺少 schema {version}→{version + 1} 的迁移函数")
        meta = dict(migrate(dict(meta)))
        meta["schema"] = version + 1  # 由链自己推进，不信任迁移函数的返回值
        version += 1
    return meta


def load_pack(root: Path) -> Pack:
    """加载一个内容包目录（必须含 pack.yaml 或 pack.json）。"""
    meta_path = _find_meta(root)
    if meta_path is None:
        raise ContentError(f"{root} 不是内容包：缺少 {' 或 '.join(PACK_META_NAMES)}")
    meta = _load_data(meta_path) or {}
    if not isinstance(meta, dict):
        raise ContentError(f"{meta_path} 顶层必须是映射")
    meta = migrate_meta(meta, str(meta_path))

    pack = Pack(
        id=str(meta.get("id", root.name)),
        version=str(meta.get("version", "0")),
        locale=str(meta.get("locale", "zh-CN")),
        priority=int(meta.get("priority", 0)),
        sources=[str(meta_path)],
    )

    for path in _data_files(root / "lexicons"):
        data = _load_data(path) or {}
        slot = str(data.get("slot") or path.stem)
        entries = _parse_entries(data.get("entries"), str(path))
        if slot in pack.slots:
            pack.slots[slot].entries.extend(entries)
        else:
            pack.slots[slot] = SlotDef(slot, entries)
        pack.sources.append(str(path))

    for path in _data_files(root / "templates"):
        data = _load_data(path) or {}
        for raw in data.get("templates") or []:
            pack.templates.append(
                Template(
                    id=str(raw.get("id") or f"tpl.{path.stem}.{len(pack.templates) + 1:03d}"),
                    text=str(raw.get("text", "")),
                    weight=float(raw.get("weight", 1.0)),
                    tags=set(raw.get("tags") or ()),
                    requires=raw.get("requires") or {},
                    source=str(path),
                )
            )
        pack.sources.append(str(path))

    for path in _data_files(root / "modifiers"):
        data = _load_data(path) or {}
        for raw in data.get("modifiers") or []:
            pack.modifiers.append(_parse_modifier(raw, str(path)))
        pack.sources.append(str(path))

    for path in _data_files(root / "prompts"):
        data = _load_data(path) or {}
        for name, spec in (data.get("prompts") or {}).items():
            if isinstance(spec, str):
                spec = {"user": spec}
            pack.prompts[str(name)] = {
                "system": str(spec.get("system", "")),
                "user": str(spec.get("user", "")),
            }
        pack.sources.append(str(path))

    return pack


# --------------------------------------------------------------------------- #
# paixu 输出：文本词库
# --------------------------------------------------------------------------- #
def _split_weight(line: str) -> tuple[float, str]:
    """拆出行首编号当权重；非数字编号（一、A)）只剥不记权重。"""
    matched = _WEIGHT_PREFIX.match(line)
    if matched:
        return float(matched.group("weight")), line[matched.end() :]
    return 1.0, strip_number_prefix(line)


def load_text_slot(path: Path, slot: Optional[str] = None) -> SlotDef:
    """把一个文本行列表读成一个槽位。

    格式就是 ``paixu`` 的输入格式：一行一条，空行跳过，``#`` 起注释，
    行首编号既是列表序号也是权重。编号与列表符号会被剥掉（列表符号不是
    文案的一部分），其余字符原样保留。
    """
    try:
        text = path.read_text("utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise ContentError(f"读取词表 {path} 失败: {exc}") from exc

    name = slot
    entries: List[Entry] = []
    seen: set[str] = set()
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            matched = _SLOT_DIRECTIVE.match(line)
            if matched and not name:
                name = matched.group("slot")
            continue
        weight, body = _split_weight(line)
        cleaned = _LIST_BULLET.sub("", body).strip()
        if not cleaned:
            continue
        key = normalize_line(cleaned).casefold()
        if key in seen:  # 同一槽位内按「排序键」去重，保留首次出现
            continue
        seen.add(key)
        entries.append(Entry(text=cleaned, weight=weight, source=f"{path.name}:{lineno}"))

    return SlotDef(name or path.stem, entries)


def load_text_dir(root: Path, priority: int = _TEXT_PRIORITY) -> Optional[Pack]:
    """把一个目录下的文本词表整体读成一个包（一个文件 = 一个槽位）。

    ``sorted.txt`` 是 ``paixu`` 交互模式的默认汇总名，不当作槽位。
    目录不存在或没有词表时返回 None —— 「还没跑过 paixu」是正常状态。
    """
    if not root.is_dir():
        return None

    pack = Pack(
        id=f"paixu-output:{root.name}",
        priority=priority,
        locale="",  # 文本词表不分语言，--locale 过滤时永远保留
        sources=[str(root)],
    )
    found = False
    for path in sorted(root.iterdir()):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        if path.stem == "sorted":
            continue
        slot = load_text_slot(path)
        if not slot.entries:
            continue
        if slot.name in pack.slots:
            pack.slots[slot.name].entries.extend(slot.entries)
        else:
            pack.slots[slot.name] = slot
        pack.sources.append(str(path))
        found = True
    return pack if found else None


# --------------------------------------------------------------------------- #
# 合并与总装
# --------------------------------------------------------------------------- #
def _absorb_slot(target: SlotDef, incoming: SlotDef) -> int:
    """把 incoming 的词条并进 target，返回被吃掉的重复条数。

    同一槽位里文本相同的词条视为同一条：权重取最大、标签取并集。
    为什么不是简单追加 —— 多个来源（内置包 + 用户包 + paixu 词表）难免重叠，
    追加会让同一个词被抽中的概率凭空翻倍，是那种「看起来对、分布不对」的 bug。
    """
    index = {entry.text.strip(): position for position, entry in enumerate(target.entries)}
    deduped = 0
    for entry in incoming.entries:
        key = entry.text.strip()
        position = index.get(key)
        if position is None:
            index[key] = len(target.entries)
            target.entries.append(replace(entry, tags=set(entry.tags)))
            continue
        kept = target.entries[position]
        kept.weight = max(kept.weight, entry.weight)
        kept.tags |= entry.tags
        deduped += 1
    return deduped


def merge_packs(packs: Sequence[Pack]) -> Pack:
    """按 priority 从低到高合并：同 ID 模板覆盖，词条去重合并，修饰器追加。"""
    ordered = sorted(packs, key=lambda pack: pack.priority)
    if not ordered:
        return Pack(id="empty")

    merged = Pack(
        id="merged",
        version=ordered[-1].version,
        locale=ordered[0].locale,
    )
    template_index: Dict[str, Template] = {}
    for pack in ordered:
        for name, slot in pack.slots.items():
            merged.slots.setdefault(name, SlotDef(name, []))
            merged.deduped += _absorb_slot(merged.slots[name], slot)
        for template in pack.templates:
            template_index[template.id] = template  # 后加载的覆盖先加载的
        merged.modifiers.extend(pack.modifiers)
        merged.sources.extend(pack.sources)

    merged.templates = list(template_index.values())
    for pack in ordered:
        merged.prompts.update(pack.prompts)  # 后合并的覆盖同名提示词
    return merged


def find_pack_dirs(root: Path) -> List[Path]:
    """在一棵目录里找内容包（含 pack.yaml 的目录），层数受限、结果稳定。"""
    found: List[Path] = []

    def walk(directory: Path, depth: int) -> None:
        if depth > _MAX_SCAN_DEPTH or not directory.is_dir():
            return
        if _find_meta(directory) is not None:
            found.append(directory)
            return
        for child in sorted(p for p in directory.iterdir() if p.is_dir()):
            if child.name.startswith(".") or child.name == "__pycache__":
                continue
            walk(child, depth + 1)

    walk(root, 0)
    return found


def load_content(
    content_dirs: Sequence[Path] = (),
    *,
    output_dirs: Sequence[Path] = (),
    builtin: bool = True,
    locale: Optional[str] = None,
) -> Pack:
    """总装：内置包 + 指定内容包 + paixu 文本词库 → 一个可直接渲染的 Pack。

    ``locale`` 只过滤**声明了语言**的包；文本词库（``locale=""``）不受影响 ——
    它没有语言属性，硬套一个只会让人困惑。
    """
    packs: List[Pack] = []
    if builtin:
        packs.extend(load_pack(path) for path in find_pack_dirs(BUILTIN_CONTENT_DIR))
    for directory in content_dirs:
        dirs = find_pack_dirs(directory)
        if not dirs:
            raise ContentError(f"{directory} 下没有内容包（缺 {' 或 '.join(PACK_META_NAMES)}）")
        packs.extend(load_pack(path) for path in dirs)
    for directory in output_dirs:
        text_pack = load_text_dir(directory)
        if text_pack is not None:
            packs.append(text_pack)
    if locale:
        packs = [pack for pack in packs if not pack.locale or pack.locale == locale]
    return merge_packs(packs)
