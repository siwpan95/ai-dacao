"""校验器判据：把「启动时能查出来」的错误全查出来。

**测什么、为什么**：没有校验的外置内容库只会把 ``KeyError: 人物`` 拖到
渲染第 300 条时抛出，那时你已经在改了三个文件。这里逐条钉住四类错误：
占位符不匹配、花括号不合法、权重非正、修饰器指向未知槽位。
"""

from __future__ import annotations

import pytest

from paixu.textgen.models import Entry, Modifier, Pack, SlotDef, Template
from paixu.textgen.validator import ContentError, validate


def _pack(templates=None, slots=None, modifiers=None) -> Pack:
    return Pack(
        id="t",
        templates=list(templates or []),
        slots=dict(slots or {}),
        modifiers=list(modifiers or []),
    )


def _ok_pack() -> Pack:
    return _pack(
        templates=[Template(id="t1", text="{主角}在{场景}")],
        slots={
            "主角": SlotDef("主角", [Entry("打工人")]),
            "场景": SlotDef("场景", [Entry("工位")]),
        },
    )


def test_valid_pack_passes() -> None:
    validate(_ok_pack())  # 不抛就是通过


def test_missing_slot_is_reported_with_template_id() -> None:
    pack = _ok_pack()
    pack.templates.append(Template(id="t2", text="{人物}出场"))
    with pytest.raises(ContentError) as excinfo:
        validate(pack)
    message = str(excinfo.value)
    assert "[t2]" in message and "人物" in message


def test_empty_template_text_is_rejected() -> None:
    pack = _ok_pack()
    pack.templates.append(Template(id="t3", text="   "))
    with pytest.raises(ContentError, match="模板为空"):
        validate(pack)


def test_unbalanced_brace_is_rejected() -> None:
    pack = _ok_pack()
    pack.templates.append(Template(id="t4", text="{主角}说：{"))
    with pytest.raises(ContentError, match="花括号不合法"):
        validate(pack)


def test_json_fragment_in_template_is_rejected() -> None:
    # 内容里出现 JSON 片段是文档 §九 点名的坑：要么转义，要么就别放
    pack = _ok_pack()
    pack.templates.append(Template(id="t4b", text="{主角}{\"a\": 1}"))
    with pytest.raises(ContentError, match="占位符"):
        validate(pack)


def test_escaped_braces_are_not_placeholders() -> None:
    pack = _ok_pack()
    pack.templates = [Template(id="t5", text="{{字面}} {主角}")]
    assert pack.templates[0].slots == {"主角"}
    validate(pack)


def test_non_identifier_placeholder_is_rejected() -> None:
    pack = _ok_pack()
    pack.templates = [Template(id="t6", text="{主角!r}")]
    with pytest.raises(ContentError, match="转换/格式说明"):
        validate(pack)


def test_zero_weight_template_is_rejected() -> None:
    pack = _ok_pack()
    pack.templates = [Template(id="t7", text="{主角}", weight=0)]
    with pytest.raises(ContentError, match="权重必须 > 0"):
        validate(pack)


def test_empty_slot_is_rejected() -> None:
    pack = _ok_pack()
    pack.slots["转折"] = SlotDef("转折", [])
    with pytest.raises(ContentError, match="槽位 转折 没有词条"):
        validate(pack)


def test_blank_entry_is_rejected() -> None:
    pack = _ok_pack()
    pack.slots["主角"].entries.append(Entry("   ", source="x.yaml"))
    with pytest.raises(ContentError, match="空词条"):
        validate(pack)


def test_modifier_with_unknown_slot_is_rejected() -> None:
    pack = _ok_pack()
    pack.modifiers.append(Modifier(slot="动作", position="prefix", entries=[Entry("又一次")]))
    with pytest.raises(ContentError, match="不存在的槽位 动作"):
        validate(pack)


def test_modifier_bad_position_is_rejected() -> None:
    pack = _ok_pack()
    pack.modifiers.append(Modifier(slot="主角", position="middle", entries=[Entry("啊")]))
    with pytest.raises(ContentError, match="prefix/suffix"):
        validate(pack)


def test_all_errors_are_listed_at_once() -> None:
    pack = _pack(
        templates=[Template(id="t1", text="{缺A}"), Template(id="t2", text="{缺B}")],
        slots={"主角": SlotDef("主角", [])},
    )
    with pytest.raises(ContentError) as excinfo:
        validate(pack)
    message = str(excinfo.value)
    # 一次列全，而不是查一个改一个
    assert "缺A" in message and "缺B" in message and "没有词条" in message
    assert len(message.splitlines()) == 3
