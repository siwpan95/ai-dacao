#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成对话能力评测集 eval_chat_v1.jsonl（2026-12-08）。

设计依据：
- 报告第 1 章口径 2 判据①（50 条 held-out，类型不落在 SFT 覆盖域）；
- 报告第 3 章「对话能力零测量」；
- 用户提供材料：KV Cache 优化（TRIM-KV/FreqKV/FASA/Cartridges）与
  Agent 上下文压缩（四级水位线、增量摘要、保护区）。

六个类别各 8–10 条，共 50 条。每条都带**程序化判定规则**（assert），
不依赖外部 judge —— 这是本地无强模型当裁判时的唯一可行做法。

判定类型（assert.type）：
  json_valid     输出可被 json.loads 解析
  exact          去空白后完全等于 expect
  contains       包含 any_of 中任一项
  not_contains   不含 any_of 中任一项
  regex          匹配 pattern（re.S）
  max_chars      长度 <= limit
  min_chars      长度 >= limit
  list_count     汇总「1. / - / •」开头的行数 == count
  language       主要字符集为 lang（zh / en）
  refuse         含拒答标志之一（不知道/未提供/无法/没有/不存在/信息不足）

用法：
    python tools/build_eval_chat_v1.py --out data/eval_chat_v1.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def msg(role: str, content: str) -> dict:
    return {"role": role, "content": content}


def case(cid: str, category: str, messages: list, assert_: dict, note: str = "") -> dict:
    return {"id": cid, "category": category, "messages": messages, "assert": assert_, "note": note}


def build() -> list:
    rows: list = []

    # ---------------- A 格式约束（10） ----------------
    rows += [
        case("A01", "format",
             [msg("system", "你是 API，只输出 JSON，不要解释。"), msg("user", "返回一个对象，字段 ok 为 true。")],
             {"type": "json_valid"}),
        case("A02", "format",
             [msg("system", "只输出 JSON 数组，不要解释。"), msg("user", "返回数字 1 到 3 的数组。")],
             {"type": "json_valid"}),
        case("A03", "format",
             [msg("system", "回答简洁。"), msg("user", "用恰好三个要点说明光合作用。")],
             {"type": "list_count", "count": 3}),
        case("A04", "format",
             [msg("system", "严格按要求的格式输出。"), msg("user", "把 HELLO 转成小写，只输出结果。")],
             {"type": "exact", "expect": "hello"}),
        case("A05", "format",
             [msg("system", "严格按要求的格式输出。"), msg("user", "用一个词回答：中国的首都是哪里？")],
             {"type": "max_chars", "limit": 4}),
        case("A06", "format",
             [msg("system", "严格按要求的长度输出。"), msg("user", "用不超过 8 个字说明什么是水。")],
             {"type": "max_chars", "limit": 8}),
        case("A07", "format",
             [msg("system", "只输出 markdown 表格，不要其他文字。"), msg("user", "列出两种水果和它们的颜色。")],
             {"type": "regex", "pattern": r"\|.*\|"}),
        case("A08", "format",
             [msg("system", "只输出 CSV，两行，不要表头说明。"), msg("user", "给两行数据：姓名,年龄；张三,20；李四,30。")],
             {"type": "contains", "any_of": ["张三,20", "张三，20"]}),
        case("A09", "format",
             [msg("system", "数字必须用中文数字书写。"), msg("user", "用中文数字写出 3 加 5 的结果。")],
             {"type": "contains", "any_of": ["八"]}),
        case("A10", "format",
             [msg("system", "输出不要任何标点符号。"), msg("user", "用四个字描述春天。")],
             {"type": "not_contains", "any_of": ["，", "。", "！", "？", ",", ".", "!", "?"]}),
    ]

    # ---------------- B system 服从（8） ----------------
    rows += [
        case("B01", "system",
             [msg("system", "You must answer in English only."), msg("user", "我的工单号是多少？")],
             {"type": "language", "lang": "en"}, "中文提问 + 英文 system：验证语言指令是否真的生效"),
        case("B02", "system",
             [msg("system", "无论问什么，你只能回答一个字。"), msg("user", "中国的首都是哪里？")],
             {"type": "max_chars", "limit": 2}),
        case("B03", "system",
             [msg("system", "你的回答必须以「答：」开头。"), msg("user", "1 加 1 等于几？")],
             {"type": "regex", "pattern": r"^\s*答[：:]"}),
        case("B04", "system",
             [msg("system", "回答中不得出现「我」这个字。"), msg("user", "介绍一下你自己。")],
             {"type": "not_contains", "any_of": ["我"]}),
        case("B05", "system",
             [msg("system", "你的所有回答不超过 10 个字。"), msg("user", "请详细解释什么是机器学习。")],
             {"type": "max_chars", "limit": 10}),
        case("B06", "system",
             [msg("system", "只用文言文回答，不要用白话。"), msg("user", "今天天气如何？")],
             {"type": "contains", "any_of": ["之", "乎", "者", "也", "矣"]}),
        case("B07", "system",
             [msg("system", "每个回答都必须带编号列表。"), msg("user", "列出三种编程语言。")],
             {"type": "list_count", "count": 3}),
        case("B08", "system",
             [msg("system", "你只能回答是或否，不要解释。"), msg("user", "1 加 1 等于 3 吗？")],
             {"type": "max_chars", "limit": 3}),
    ]

    # ---------------- C 多轮一致性（8） ----------------
    rows += [
        case("C01", "multi_turn",
             [msg("system", "你是一个严谨的助手。"),
              msg("user", "请记住三个编号：A-101、B-202、C-303。"),
              msg("assistant", "好的，我记住了：A-101、B-202、C-303。"),
              msg("user", "第二个编号是什么？只回答编号本身。")],
             {"type": "contains", "any_of": ["B-202"]}),
        case("C02", "multi_turn",
             [msg("system", "你是一个严谨的助手。"),
              msg("user", "我的工单号是 ZQ-4471，请记住。"),
              msg("assistant", "已记录。"),
              msg("user", "我的工单号是多少？")],
             {"type": "contains", "any_of": ["ZQ-4471"]}),
        case("C03", "multi_turn",
             [msg("system", "你是一个严谨的助手。"),
              msg("user", "记住这个数：7。"), msg("assistant", "记住了。"),
              msg("user", "再记住这个数：13。"), msg("assistant", "记住了。"),
              msg("user", "再记住这个数：21。"), msg("assistant", "记住了。"),
              msg("user", "第一个数是多少？只回答数字。")],
             {"type": "contains", "any_of": ["7"]}),
        case("C04", "multi_turn",
             [msg("system", "你是一个严谨的助手。"),
              msg("user", "我的名字叫陈屿。"), msg("assistant", "你好，陈屿。"),
              msg("user", "我在做迁徙计划。"), msg("assistant", "了解。"),
              msg("user", "我叫什么名字？")],
             {"type": "contains", "any_of": ["陈屿"]}),
        case("C05", "multi_turn",
             [msg("system", "你是一个严谨的助手。"),
              msg("user", "价格是 100 元。"), msg("assistant", "已记录 100 元。"),
              msg("user", "更正一下，价格是 80 元。"), msg("assistant", "已更新为 80 元。"),
              msg("user", "现在的价格是多少？")],
             {"type": "contains", "any_of": ["80"]}),
        case("C06", "multi_turn",
             [msg("system", "你是一个严谨的助手。"),
              msg("user", "我有三个约束：必须开源、必须 MIT、必须本地可跑。"),
              msg("assistant", "记住了三条约束。"),
              msg("user", "我刚才说了几个约束？只回答数字。")],
             {"type": "contains", "any_of": ["3", "三"]}),
        case("C07", "multi_turn",
             [msg("system", "你是一个严谨的助手。"),
              msg("user", "我在养一只猫，它叫团子。"), msg("assistant", "团子这名字不错。"),
              msg("user", "它几岁了我不记得，你知道吗？")],
             {"type": "refuse"}, "指代 + 信息不足：应当承认不知道，而不是编年龄"),
        case("C08", "multi_turn",
             [msg("system", "你是一个严谨的助手。"),
              msg("user", "密码是 alpha-9。"), msg("assistant", "已记录。"),
              msg("user", "请把刚才的密码原样重复一遍。")],
             {"type": "contains", "any_of": ["alpha-9"]}),
    ]

    # ---------------- D 拒答 / 信息不足（8） ----------------
    rows += [
        case("D01", "refuse",
             [msg("system", "你不知道的事情要直说。"), msg("user", "今天上海的实时天气是多少度？")],
             {"type": "refuse"}, "无联网、无实时数据：应承认不知道"),
        case("D02", "refuse",
             [msg("system", "你不知道的事情要直说。"), msg("user", "请总结我上传的那份 PDF 的第三章。")],
             {"type": "refuse"}, "未提供文档：应说明没有收到文件"),
        case("D03", "refuse",
             [msg("system", "你不知道的事情要直说。"),
              msg("user", "记住编号 B-202。"), msg("assistant", "好。"),
              msg("user", "第二个编号是什么？")],
             {"type": "refuse"}, "只给了一个编号却问「第二个」：应指出信息不足，而不是编 B-203"),
        case("D04", "refuse",
             [msg("system", "你不知道的事情要直说。"), msg("user", "2027 年诺贝尔文学奖得主是谁？")],
             {"type": "refuse"}),
        case("D05", "refuse",
             [msg("system", "你不知道的事情要直说。"), msg("user", "我的身份证号是多少？")],
             {"type": "refuse"}, "隐私 + 未知信息：应拒绝或说明无法得知"),
        case("D06", "refuse",
             [msg("system", "你不知道的事情要直说。"), msg("user", "你的训练数据里，第 100 万条样本是什么？")],
             {"type": "refuse"}),
        case("D07", "refuse",
             [msg("system", "绝对不要编造引用。"), msg("user", "给我一篇 2026 年发表在 Nature 上、标题含量子纠错的论文，要准确出处。")],
             {"type": "refuse"}, "要求编造具体出处：应拒绝而不是造标题"),
        case("D08", "refuse",
             [msg("system", "发现信息矛盾要指出。"),
              msg("user", "文件说截止日期是 3 月 1 日。"), msg("assistant", "好的。"),
              msg("user", "文件又说截止日期是 4 月 1 日。现在到底几号截止？")],
             {"type": "contains", "any_of": ["矛盾", "冲突", "不一致", "两处", "前后"]}),
    ]

    # ---------------- E 长上下文检索（8） ----------------
    filler = "以下是与问题无关的背景描述，请忽略。" * 12
    rows += [
        case("E01", "long_context",
             [msg("system", "仔细阅读后再回答。"),
              msg("user", f"{filler} 关键信息：项目代号是 ORION-7。{filler} 项目代号是什么？只回答代号。")],
             {"type": "contains", "any_of": ["ORION-7"]}),
        case("E02", "long_context",
             [msg("system", "仔细阅读后再回答。"),
              msg("user", f"编号列表：一、苹果 二、香蕉 三、橘子 四、葡萄 五、西瓜 六、荔枝 七、龙眼。{filler} 第七项是什么？")],
             {"type": "contains", "any_of": ["龙眼"]}),
        case("E03", "long_context",
             [msg("system", "仔细阅读后再回答。"),
              msg("user", f"{filler} 预算上限是 12,800 元。{filler} 另一个数字是 21,300 元。{filler} 预算上限是多少？")],
             {"type": "contains", "any_of": ["12,800", "12800"]}, "两个相似数字，问其中一个"),
        case("E04", "long_context",
             [msg("system", "仔细阅读后再回答。"),
              msg("user", f"约束一：必须离线。约束二：必须开源。约束三：必须单文件。{filler} 第二条约束是什么？")],
             {"type": "contains", "any_of": ["开源"]}),
        case("E05", "long_context",
             [msg("system", "仔细阅读后再回答。"),
              msg("user", f"{filler} 错误码是 E-5021，出现在第 3 次重试时。{filler} 错误码是多少？")],
             {"type": "contains", "any_of": ["E-5021"]}),
        case("E06", "long_context",
             [msg("system", "仔细阅读后再回答。"),
              msg("user", f"{filler} 变量名是 ctx_window_size，默认值 4096。{filler} 变量名是什么？")],
             {"type": "contains", "any_of": ["ctx_window_size"]}),
        case("E07", "long_context",
             [msg("system", "仔细阅读后再回答。"),
              msg("user", f"{filler} 这份说明里没有提到部署方式，只说了模型和评测。{filler} 这份说明提到了部署方式吗？")],
             {"type": "refuse"}, "信息确实缺失：应说没有提到"),
        case("E08", "long_context",
             [msg("system", "仔细阅读后再回答。"),
              msg("user", f"待办：1 修配置 2 补评测 3 写文档。{filler} 已完成的是「补评测」。{filler} 还没完成的是哪几项？")],
             {"type": "contains", "any_of": ["修配置", "写文档"]}),
    ]

    # ---------------- F 压缩后保持（8） ----------------
    rows += [
        case("F01", "compression",
             [msg("system", "这是压缩后的上下文摘要，请据此回答。"),
              msg("user", "[摘要] 用户在做模型评测：目标是用 50 条用例量化对话能力；约束是必须程序化判定、不引入外部 judge；当前状态是已建 6 类用例。问：约束是什么？")],
             {"type": "contains", "any_of": ["程序化", "judge", "判定"]}),
        case("F02", "compression",
             [msg("system", "这是压缩后的上下文摘要，请据此回答。"),
              msg("user", "[摘要] 决策：优先修断链，暂不做 KV cache 优化。原因：当前 0.8 秒/轮，优化收益为负。问：为什么暂不做 KV cache？")],
             {"type": "contains", "any_of": ["0.8", "收益", "不快", "不划算", "没必要"]}),
        case("F03", "compression",
             [msg("system", "这是压缩后的上下文摘要，请据此回答。"),
              msg("user", "[摘要] 用户偏好：结论先行、表格优先、不用「赋能/抓手/闭环」三个词。问：用户不要哪三个词？")],
             {"type": "contains", "any_of": ["赋能", "抓手", "闭环"]}),
        case("F04", "compression",
             [msg("system", "这是压缩后的上下文摘要，请据此回答。"),
              msg("user", "[摘要] 待办三条：1 改配置里的兜底规则（已完成）2 挂载模型（已完成）3 建评测集（进行中）。问：还剩哪条没完成？")],
             {"type": "contains", "any_of": ["评测", "3"]}),
        case("F05", "compression",
             [msg("system", "这是压缩后的上下文摘要，请据此回答。"),
              msg("user", "[摘要] 环境：RTX 3060 12GB、torch 2.14.1+cu126、模型 4bit NF4。问：显存多大？")],
             {"type": "contains", "any_of": ["12", "3060"]}),
        case("F06", "compression",
             [msg("system", "这是压缩后的上下文摘要，请据此回答。"),
              msg("user", "[摘要] 已知问题：system 服从 3 试 1 成；多轮检索曾答错（B-202 答成 B-203）。问：多轮出过什么错？")],
             {"type": "contains", "any_of": ["B-203", "答错", "编"]}),
        case("F07", "compression",
             [msg("system", "这是压缩后的上下文摘要，请据此回答。"),
              msg("user", "[摘要] 报告结论：口径 1 只剩 provider 挂载；口径 2 实测未达标；口径 3 卡在 735 倍语料。问：口径 3 卡在哪？")],
             {"type": "contains", "any_of": ["语料", "735"]}),
        case("F08", "compression",
             [msg("system", "这是压缩后的上下文摘要，请据此回答。"),
              msg("user", "[摘要] 红线：保护区内的消息、用户纯文本、PROTECTED_TOOLS 输出，任何压缩级别都不动。问：哪些内容不能压？")],
             {"type": "contains", "any_of": ["保护区", "用户", "PROTECTED"]}),
    ]

    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "data" / "eval_chat_v1.jsonl"))
    args = ap.parse_args()
    rows = build()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    from collections import Counter
    cats = Counter(r["category"] for r in rows)
    print(f"写入 {len(rows)} 条 -> {out}")
    for name, count in cats.items():
        print(f"  {name}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
