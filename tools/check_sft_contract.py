#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SFT 数据契约校验（元宝方案的「共用底座」8 条通用断言）。

    python tools/check_sft_contract.py --data data/sft/pilot.jsonl
    python tools/check_sft_contract.py --selftest      # 用内置样例验证检查器会失败

### 为什么要有 selftest

检查器本身也会写错（本仓已经踩过：readability 的标点完整率恒为 0）。
所以这里造一批**故意违规**的样例，确认每条断言都能真的报出来。
只验「合规数据能过」是不够的 —— 那只能证明检查器不会误报，不能证明它会报。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

from paixu.textpipe.sft import (  # noqa: E402
    SCHEMA_VERSION, check_dataset, load_jsonl, make_id, validate_record,
)


def _base_record(**overrides) -> dict:
    """造一条合规样本，再用 overrides 改坏某一处。"""
    instruction = "把下面这句改写成书面语。"
    input_text = "他把纸拿开。"
    output = "他将那页纸移开了。"
    source = {"kind": "owned", "doc_id": "shushan-736", "span": [120, 128],
              "revision": "r1", "license": "MIT"}
    record = {
        "schema_version": SCHEMA_VERSION,
        "id": make_id(instruction, input_text, output, source),
        "instruction": instruction,
        "input": input_text,
        "output": output,
        "task_type": "rewrite",
        "source": source,
        "quality": {"score": 0.82, "gate": "pass", "judge_ver": "quality-v1",
                    "human_calib_id": "calib-001"},
        "provenance": {"pipeline_commit": "ef6f7d8", "tokenizer_hash": "f7c9b2db",
                       "l0_parity_hash": "a1b2c3d4", "draft_model": "a2ctx512",
                       "provider": "rule"},
        "length": {"prompt_tokens": 14, "output_tokens": 9, "total_tokens": 23},
        "split": "train",
    }
    record.update(overrides)
    return record


def selftest() -> int:
    """每条断言都要能被一个故意违规的样本触发。"""
    cases: list[tuple[str, dict, str]] = []

    # 1 缺字段
    broken = _base_record()
    del broken["split"]
    cases.append(("缺 split 字段", broken, "缺失"))

    # 2 task_type 不在白名单（路线 A 禁 qa）
    cases.append(("qa 出现在路线 A", _base_record(task_type="qa"),
                  "路线 A 只允许"))

    # 3 id 与内容不符
    cases.append(("id 被篡改", _base_record(id="0" * 64), "与内容哈希不符"))

    # 4 owned 缺 span
    bad_source = {"kind": "owned", "doc_id": "x", "span": None,
                  "revision": "r1", "license": "MIT"}
    cases.append(("owned 缺 span",
                  _base_record(source=bad_source,
                               id=make_id("把下面这句改写成书面语。", "他把纸拿开。",
                                          "他将那页纸移开了。", bad_source)),
                  "owned 来源必须给"))

    # 5 长度超窗
    cases.append(("total_tokens 超窗",
                  _base_record(length={"prompt_tokens": 1, "output_tokens": 1,
                                       "total_tokens": 99999}),
                  "超出最大窗口"))

    # 6 自我泄漏：instruction 里塞 output 的片段
    leak_out = "他将那页纸移开了，动作很轻，几乎听不见纸与桌面的摩擦声。"
    leak_in = "请照抄这一段：" + leak_out[:20]
    leak_source = {"kind": "owned", "doc_id": "x", "span": [0, 10],
                   "revision": "r1", "license": "MIT"}
    cases.append(("instruction 泄漏 output",
                  _base_record(instruction=leak_in, output=leak_out,
                               source=leak_source,
                               id=make_id(leak_in, "他把纸拿开。", leak_out, leak_source)),
                  "13-gram"))

    # 7 空 output
    cases.append(("output 为空", _base_record(output="  "), "为空"))

    failed = 0
    for name, record, expect in cases:
        check = validate_record(record, route="A")
        hit = any(expect in str(issue) for issue in check.issues)
        mark = "OK " if hit else "MISS"
        if not hit:
            failed += 1
        print(f"  {mark} {name}：期望含「{expect}」，实际 "
              f"{[str(i) for i in check.issues][:2] or '无问题'}")

    # 8 合规样本必须通过（防误报）
    ok_check = validate_record(_base_record(), route="A")
    if not ok_check.ok:
        failed += 1
        print(f"  MISS 合规样本被误判：{[str(i) for i in ok_check.issues]}")
    else:
        print("  OK  合规样本通过（无假阳性）")

    # 9 train / held_out 共用 doc
    a = _base_record()
    b = _base_record(split="held_out")
    b["id"] = make_id(b["instruction"], b["input"], b["output"], b["source"])
    report = check_dataset([a, b], route="A")
    hit = any("共享" in item for item in report["issues"])
    if not hit:
        failed += 1
    print(f"  {'OK ' if hit else 'MISS'} train/held_out 共用 doc 被报出")

    print()
    if failed:
        print(f"selftest 失败：{failed} 条断言没触发")
        return 1
    print(f"selftest 通过：{len(cases) + 2} 项断言全部能触发，且合规样本不误报")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default=None, help="SFT jsonl 路径")
    parser.add_argument("--route", default="A", choices=["A", "B"])
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.selftest:
        return selftest()

    if not args.data:
        parser.print_help()
        return 2

    path = pathlib.Path(args.data)
    if not path.is_file():
        print(f"数据不存在：{path}", file=sys.stderr)
        return 2

    records = load_jsonl(path)
    report = check_dataset(records, route=args.route)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(f"共 {report['total']} 条，路线 {report['route']}")
        print(f"必填率 {report['field_fill_rate']:.1%}")
        print(f"gate 分布 {report['gate_distribution']}")
        print(f"split 分布 {report['split_distribution']}")
        print(f"task 分布 {report['task_distribution']}")
        print(f"回放占比 {report['replay_ratio']:.1%}")
        if report["issues"]:
            print("\n问题：")
            for item in report["issues"]:
                print(f"  {item}")
            if report.get("bad_records"):
                print("\n前几条不合规明细：")
                for entry in report["bad_records"]:
                    print(f"  {entry['id']}: {entry['issues'][:2]}")
        print(f"\n{'通过' if report['ok'] else '未通过'}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
