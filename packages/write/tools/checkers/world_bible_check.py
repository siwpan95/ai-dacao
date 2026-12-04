#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""world_bible_check.py — 世界观 SSOT 机读投影校验器（《格物录》）

协议：对齐 tools/checker_protocol.py 的 wire format（零三方依赖，内置 emit，
      不跨目录 import checker_protocol，避免 tools/checkers/ 的 sys.path 问题）。

stdout 必须是**单个 JSON 对象**（tools/plugins/03-runner.mjs 用首尾花括号切片解析）：
{
  "checker": "world-bible",
  "ok": true,
  "severity": "warn",                  # error / warn / info / none
  "summary": "0 error / 3 warn / 2 info",
  "counts": {"error": 0, "warn": 3, "info": 2},
  "findings": [
    {"severity":"warn","category":"装置","code":"W003","file":"-","line":0,
     "snippet":"","message":"...","suggestion":"..."}
  ],
  "artifacts": [],
  "meta": {...}
}

退出码：0 = ERROR 0 可放行 ／ 1 = 有 ERROR 阻断 ／ 2 = 协议失败（文件读不到、JSON 坏）
runner 只看 stdout 能否解析成 JSON，不看 exitCode；故三种退出码都能把 findings 完整送上去。

用法（cwd = 仓根，由 runner 的 {cwd: ctx.config.root} 保证）：
  python3 tools/checkers/world_bible_check.py                      # 协议 JSON（插件调用这个）
  python3 tools/checkers/world_bible_check.py --human             # 人类摘要（单跑）
  python3 tools/checkers/world_bible_check.py --self-test         # 负向控制
  python3 tools/checkers/world_bible_check.py --target X --schema Y
"""

import argparse
import copy
import json
import re
import sys
from pathlib import Path

CHECKER_ID = "world-bible"
DEFAULT_TARGET = "格物录/世界观SSOT.json"
DEFAULT_SCHEMA = "格物录/世界观字段规范.json"
SEV_ORDER = {"none": 0, "info": 1, "warn": 2, "error": 3}
EXIT_OK, EXIT_FINDINGS, EXIT_ERROR = 0, 1, 2


def finding(severity, code, message, category="世界观", suggestion="",
            file="-", line=0, snippet=""):
    """字段形状与 tools/checkers/rules_check.py 的 _finding() 完全一致。"""
    return {
        "severity": severity,
        "category": category,
        "code": code,
        "file": file,
        "line": line,
        "snippet": snippet,
        "message": message,
        "suggestion": suggestion,
    }


def worst(findings):
    w = "none"
    for f in findings:
        if SEV_ORDER.get(f.get("severity", "info"), 1) > SEV_ORDER.get(w, 0):
            w = f["severity"]
    return w


def emit(findings, summary="", meta=None, exit_code=None):
    """复刻 checker_protocol.emit() 的输出形状。"""
    counts = {"error": 0, "warn": 0, "info": 0}
    for f in findings:
        s = f.get("severity", "info")
        if s in counts:
            counts[s] += 1
    payload = {
        "checker": CHECKER_ID,
        "ok": counts["error"] == 0,
        "severity": worst(findings),
        "summary": summary or f"{counts['error']} error / {counts['warn']} warn / {counts['info']} info",
        "counts": counts,
        "findings": findings,
        "artifacts": [],
        "meta": meta or {},
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if exit_code is not None:
        return exit_code
    return EXIT_OK if counts["error"] == 0 else EXIT_FINDINGS


def _type_ok(node, t):
    return {
        "object": lambda x: isinstance(x, dict),
        "array": lambda x: isinstance(x, list),
        "string": lambda x: isinstance(x, str),
        "boolean": lambda x: isinstance(x, bool),
        "integer": lambda x: isinstance(x, int) and not isinstance(x, bool),
    }[t](node)


def validate(node, spec, path, out):
    """JSON Schema draft-07 最小子集：type/required/const/min-maxItems/minLength/pattern/min-maximum/items/properties"""
    if "type" in spec:
        if not _type_ok(node, spec["type"]):
            out.append(finding("error", "S001",
                               f"{path} 类型应为 {spec['type']}，实际 {type(node).__name__}",
                               "结构", "按字段规范回填", path))
            return
    if "const" in spec and node != spec["const"]:
        out.append(finding("error", "S002", f"{path} 取值必须为 {spec['const']!r}",
                           "结构", "恢复为约定常量", path))
    if isinstance(node, dict):
        for k in spec.get("required", []):
            if k not in node:
                out.append(finding("error", "S003", f"{path}.{k} 必填字段缺失",
                                   "结构", "补齐字段", f"{path}.{k}"))
        for k, sub in spec.get("properties", {}).items():
            if k in node:
                validate(node[k], sub, f"{path}.{k}", out)
    if isinstance(node, list):
        if "minItems" in spec and len(node) < spec["minItems"]:
            out.append(finding("error", "S004", f"{path} 数组少于 {spec['minItems']} 项",
                               "结构", "补齐条目", path))
        if "maxItems" in spec and len(node) > spec["maxItems"]:
            out.append(finding("error", "S005", f"{path} 数组多于 {spec['maxItems']} 项",
                               "结构", "去掉多余条目", path))
        if "items" in spec:
            for i, item in enumerate(node):
                validate(item, spec["items"], f"{path}[{i}]", out)
    if isinstance(node, str):
        if "minLength" in spec and len(node) < spec["minLength"]:
            out.append(finding("error", "S006", f"{path} 字符串为空",
                               "结构", "填入可判定的内容", path))
        if "pattern" in spec and not re.search(spec["pattern"], node):
            out.append(finding("error", "S007", f"{path} 不匹配 {spec['pattern']}",
                               "结构", "按格式订正", path))
    if isinstance(node, int) and not isinstance(node, bool):
        if "minimum" in spec and node < spec["minimum"]:
            out.append(finding("error", "S008", f"{path} 小于下界", "结构", "订正编号", path))
        if "maximum" in spec and node > spec["maximum"]:
            out.append(finding("error", "S009", f"{path} 大于上界", "结构", "订正编号", path))


def by_no(laws, no):
    return next((x for x in laws if x.get("no") == no), None)


def by_id(rows, rid):
    return next((x for x in rows if x.get("id") == rid), None)


def semantic(doc):
    """跨文件一致性：02 七规则 ↔ 03 语体 ↔ 04 五硬约束 ↔ 台账纪律 ↔ 01 自洽红线。"""
    f = []
    meta = doc["meta"]
    rules, space = doc["rules"], doc["space"]
    society, life = doc["society"], doc["life"]
    story, disc = doc["story"], doc["discipline"]

    laws = rules["seven_laws"]
    ledger = story["ledger_disciplines"]
    cs = story["hard_constraints"]

    def err(code, field, msg, cat="语义", sug=""):
        f.append(finding("error", code, msg, cat, sug, field))

    def warn(code, field, msg, cat="语义", sug="人工定性"):
        f.append(finding("warn", code, msg, cat, sug, field))

    # E001 七规则编号齐全
    nos = sorted(x.get("no") for x in laws if isinstance(x.get("no"), int))
    if nos != list(range(1, 8)):
        err("E001", "rules.seven_laws", "七规则编号必须为 1–7 且不重不漏", "规则", "按 02 §3.2 订正")

    # E002 每条规则都要写「限制」与「代价」——限制比能力更重要
    for x in laws:
        if not x.get("limit") or not x.get("cost"):
            err("E002", f"rules.seven_laws[{x.get('no')}]",
                "缺 limit 或 cost：越界不疼，两难不成立", "规则", "补上限制与代价")

    # E003 规则五不可被标成可观测（心与缘暂不可判定）
    l5 = by_no(laws, 5)
    if l5 is None or l5.get("observable") is not False:
        err("E003", "rules.seven_laws[5].observable",
            "心与缘必须 observable=false，否则 03 的「A 层禁止直陈心理」被破", "规则",
            "改回 false，或先修订 03 语体规格")

    # E004 规则二 ↔ C-2 ↔ 台账「否证项永不删除」三处同口径
    l2, c2 = by_no(laws, 2), by_id(cs, "C-2")
    ok2 = bool(l2 and "永不删除" in l2.get("cost", "")
               and any("否证项永不删除" in s for s in ledger)
               and c2 and c2.get("linked_law") == 2)
    if not ok2:
        err("E004", "rules↔story", "规则二 / C-2 / 否证项永不删除 三处口径未闭合",
            "台账", "三处同步：02 §3.2 规则二、04 C-2、03 台账纪律 1")

    # E005 规则四 ↔ C-3 ↔ 台账「未经对照永久继承」
    l4, c3 = by_no(laws, 4), by_id(cs, "C-3")
    ok4 = bool(l4 and "未经对照" in l4.get("cost", "")
               and any("未经对照" in s and "永久继承" in s for s in ledger)
               and c3 and c3.get("linked_law") == 4)
    if not ok4:
        err("E005", "rules↔story", "规则四 / C-3 / 未经对照永久继承 三处口径未闭合",
            "台账", "三处同步：02 §3.2 规则四、04 C-3、03 台账纪律 2")

    # E006 规则六必须逐条覆盖 01 的世界内部自洽红线
    l6 = by_no(laws, 6)
    reds = rules["self_consistency_redlines"]
    if not l6 or any(r not in l6.get("limit", "") for r in reds) or len(reds) < 3:
        err("E006", "rules.self_consistency_redlines",
            "灵气／灵根／稀缺资源三条红线必须写进规则六的 limit", "规则", "按 01 §同人义务边界补齐")

    # E007 六件制度装置必须逐件被理论线或应用线承接
    parts = society["institution_parts"]
    line_ids = {x["id"] for x in society["theory_line"]} | {x["id"] for x in society["application_line"]}
    missing = set(rules["missing_institutions"]) - {p.get("name") for p in parts}
    dangling = [p["name"] for p in parts
                if not p.get("covers") or any(i not in line_ids for i in p["covers"])]
    if missing or dangling:
        err("E007", "society.institution_parts",
            f"装置未齐或未挂双线：缺={sorted(missing)} 悬空={dangling}", "装置",
            "按 02 §4.1/§4.2 挂到 T/A 线")

    # E008 三层语体占比合计 100
    if sum(life["narrative_layers"].values()) != 100:
        err("E008", "life.narrative_layers", "A/B/C 占比合计必须为 100", "语体", "按 03 改回 55/25/20")

    # E009 五条硬约束齐全且都指向存在的规则
    ids = {c.get("id") for c in cs}
    if ids != {"C-1", "C-2", "C-3", "C-4", "C-5", "C-6"}:
        err("E009", "story.hard_constraints", "C-1~C-6 必须齐全", "语义", "按 04 补齐")
    for c in cs:
        if c.get("linked_law") not in range(1, 8):
            err("E009", f"story.{c.get('id')}.linked_law",
                "硬约束必须挂到七规则之一", "语义", "填 1–7 的规则编号")

    # E010 冲突处理：正文优先并回填
    if "正文" not in meta["conflict_policy"] or "回填" not in meta["conflict_policy"]:
        err("E010", "meta.conflict_policy", "SSOT 纪律必须是「正文优先并回填」", "纪律",
            "改回 02 的冲突口径")

    # E011 冻结卷不回改
    if meta["frozen_volumes"] and meta["backpatch"]:
        err("E011", "meta.backpatch", "冻结卷回改：漏洞用后文或补漏任务表解决", "纪律",
            "backpatch 改回 false")

    # E012 原著基线不可改写
    if doc["source_layers"]["A_原著基线"].get("mutable") is not False:
        err("E012", "source_layers.A_原著基线.mutable", "A 层基线 mutable 必须为 false",
            "纪律", "按 01 设定来源四层改回")

    # E013 素材库 13 类齐全
    if len(space["tabs"]) != 13:
        err("E013", "space.tabs", "素材分类表应为 13 类", "结构", "按作品总览 tabs/ 补齐")

    # E014 投影不得升格为第二事实源
    if "不作第二事实源" not in meta["role"] or disc.get("ssot_backfill") is not True:
        err("E014", "meta.role / discipline.ssot_backfill",
            "本文件只是 02 的机读投影，必须声明非事实源且开启回填", "纪律",
            "恢复 role 声明与 ssot_backfill=true")

    # ---- WARN：人工定性，不阻断放行 ----
    if len(story["info_gap"]) < 2:
        warn("W001", "story.info_gap", "信息差不足，反转空间小", "叙事")
    for line in society["theory_line"] + society["application_line"]:
        if not line.get("window"):
            warn("W002", f"society.{line.get('id')}", "双线目标缺时间窗，排期不可判", "装置")
    app_ids = {x["id"] for x in society["application_line"]}
    for p in parts:
        if p.get("covers") and not (set(p["covers"]) & app_ids):
            warn("W003", f"society.{p['name']}",
                 f"制度装置「{p['name']}」只挂理论线，未落应用线，情节里可能不出现", "装置",
                 "人工定性：要么给它安排 A 线落点，要么确认它只在设定层出现")
    if not any(c.get("linked_law") == 3 for c in cs):
        warn("W004", "story.hard_constraints",
             "规则三「无赠送、无代劳」没有章节级硬约束承接", "台账",
             "人工定性：可考虑新增 C-6，或确认它靠文体规格约束")

    # ---- INFO：观察项 ----
    f.append(finding("info", "I001", "summary",
                     f"已登记 七规则 {len(laws)} / 硬约束 {len(cs)} / 制度装置 {len(parts)} "
                     f"/ 双线 {len(society['theory_line']) + len(society['application_line'])} "
                     f"/ tabs {len(space['tabs'])} 类", "观察", "", "-"))
    f.append(finding("info", "I002", "summary",
                     f"交叉链闭合 {sum(bool(x) for x in (ok2, ok4))}/2：否证链 / 复现链",
                     "观察", "", "-"))
    return f


def load(target, schema):
    return (json.loads(Path(target).read_text(encoding="utf-8")),
            json.loads(Path(schema).read_text(encoding="utf-8")))


def self_test(target, schema, human):
    """负向控制：故意破三处，断言校验器拦得住。输出仍是标准协议 JSON。"""
    doc, _ = load(target, schema)
    cases = []

    bad1 = copy.deepcopy(doc)
    for x in bad1["rules"]["seven_laws"]:
        if x["no"] == 5:
            x["observable"] = True
    cases.append(("E003 心与缘误标可观测",
                  "E003" in {y["code"] for y in semantic(bad1) if y["severity"] == "error"}))

    bad2 = copy.deepcopy(doc)
    bad2["meta"]["backpatch"] = True
    cases.append(("E011 冻结卷回改",
                  "E011" in {y["code"] for y in semantic(bad2) if y["severity"] == "error"}))

    bad3 = copy.deepcopy(doc)
    for c in bad3["story"]["hard_constraints"]:
        if c["id"] == "C-2":
            c["linked_law"] = 3
    cases.append(("E004 否证链断链",
                  "E004" in {y["code"] for y in semantic(bad3) if y["severity"] == "error"}))

    ok = all(v for _, v in cases)
    findings = [finding("info" if v else "error", "T001", name,
                        "负向样本被正确拦截" if v else "负向样本漏放", "负向控制",
                        "" if v else "检查语义规则是否漏判")
                for name, v in cases]
    if human:
        print(f"[self-test] {'PASS' if ok else 'FAIL'}  {sum(v for _, v in cases)}/{len(cases)} 负向样本被拦截")
        for n, v in cases:
            print(f"  {'OK ' if v else 'MISS'}  {n}")
        return EXIT_OK if ok else EXIT_FINDINGS
    return emit(findings, summary=f"负向控制 {sum(v for _, v in cases)}/{len(cases)}",
                meta={"mode": "self-test", "passed": ok},
                exit_code=EXIT_OK if ok else EXIT_FINDINGS)


def main():
    ap = argparse.ArgumentParser(description="世界观 SSOT 校验器（checker_protocol wire format）")
    ap.add_argument("--target", default=DEFAULT_TARGET)
    ap.add_argument("--schema", default=DEFAULT_SCHEMA)
    ap.add_argument("--self-test", action="store_true", help="负向控制")
    ap.add_argument("--human", action="store_true", help="stdout 改为中文摘要（不进 runner）")
    args = ap.parse_args()

    try:
        doc, spec = load(args.target, args.schema)
    except Exception as e:
        findings = [finding("error", "P000", f"读取失败：{e}", "协议",
                            "确认 --target/--schema 相对仓根存在", args.target)]
        if args.human:
            print(f"[ERROR] {findings[0]['message']}")
            return EXIT_ERROR
        return emit(findings, summary="协议失败：输入不可读",
                    meta={"mode": "protocol-failure", "target": args.target},
                    exit_code=EXIT_ERROR)

    if args.self_test:
        return self_test(args.target, args.schema, args.human)

    findings = []
    validate(doc, spec, "$", findings)
    try:
        findings += semantic(doc)
    except Exception as e:
        findings.append(finding("error", "P001", f"语义检查异常：{e}", "协议",
                                "检查投影字段是否被删改"))

    if args.human:
        c = {"error": 0, "warn": 0, "info": 0}
        for x in findings:
            c[x["severity"]] += 1
        print(f"[{CHECKER_ID}] {c['error']} ERROR / {c['warn']} WARN / {c['info']} INFO"
              f"  →  {'通过' if c['error'] == 0 else '阻断放行'}")
        for x in findings:
            print(f"  {x['severity']:<5} {x['code']}  {x['file']}  {x['message']}")
        return EXIT_OK if c["error"] == 0 else EXIT_FINDINGS

    return emit(findings, meta={
        "mode": "check",
        "target": args.target,
        "schema": args.schema,
        "ssot": doc["meta"].get("projection_of"),
        "ssot_version": doc["meta"].get("ssot_version"),
    })


if __name__ == "__main__":
    sys.exit(main())
