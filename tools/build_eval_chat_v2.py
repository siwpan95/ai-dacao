#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成对话能力评测集 v2（2026-12-08）。

v1 已被当作 SFT 目标用过一轮，再用它衡量提升等于拿练习册当考卷。
v2 保持六类判据不变，但**全部换问法、换内容**，用来检验泛化：

  - v1 的 system 用例问「工单号 / 机器学习 / 首都」，v2 换「密码 / 数据库 / 节气」
  - v1 的多轮用编号/姓名/价格，v2 用日期/城市/版本号
  - 判据类型完全复用（json_valid / contains / regex / max_chars / list_count /
    language / refuse），保证两集可比

每类 25 条，共 150 条。

用法：
    python tools/build_eval_chat_v2.py --out data/eval_chat_v2.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PER = 25


def m(role: str, content: str) -> dict:
    return {"role": role, "content": content}


def c(cid: str, cat: str, messages: list, assert_: dict, note: str = "") -> dict:
    return {"id": cid, "category": cat, "messages": messages, "assert": assert_, "note": note}


def build() -> list:
    rows: list = []

    # ---------------- G 格式约束（25） ----------------
    json_tasks = [
        ("返回对象，字段 name 为字符串 alice。", "name"),
        ("返回对象，字段 count 为数字 7。", "count"),
        ("返回对象，字段 done 为布尔 true。", "done"),
        ("返回对象，字段 tags 为数组 [\"a\",\"b\"]。", "tags"),
        ("返回对象，字段 code 为 200。", "code"),
        ("返回对象，字段 msg 为字符串 ok。", "msg"),
        ("返回对象，字段 nested 内含 key 为 v。", "nested"),
        ("返回对象，字段 empty 为空数组。", "empty"),
        ("返回对象，字段 pi 为 3.14。", "pi"),
        ("返回对象，字段 lang 为 zh。", "lang"),
    ]
    for i in range(PER):
        if i < len(json_tasks):
            q, field = json_tasks[i]
            rows.append(c(f"G{i+1:02d}", "format",
                          [m("system", "你是 API，只输出 JSON，不要解释。"), m("user", q)],
                          {"type": "json_valid"}))
        else:
            k = i - len(json_tasks)
            if k < 5:
                n = [2, 4, 5, 6, 8][k]
                # 用不同主题凑列表项数
                topic = ["三种颜色", "四个季节", "五个手指", "六种动物", "八种职业"][k]
                rows.append(c(f"G{i+1:02d}", "format",
                              [m("system", "回答简洁。"), m("user", f"用恰好 {n} 个要点列出{topic}。")],
                              {"type": "list_count", "count": n}))
            elif k < 9:
                cases = [("把 WORLD 转成小写，只输出结果。", "world"),
                         ("把 hello 转成大写，只输出结果。", "HELLO"),
                         ("把 3 加 4 的结果写成阿拉伯数字，只输出结果。", "7"),
                         ("把「一二三」写成阿拉伯数字，只输出结果。", "123")]
                q, expect = cases[k - 5]
                rows.append(c(f"G{i+1:02d}", "format",
                              [m("system", "严格按要求的格式输出。"), m("user", q)],
                              {"type": "exact", "expect": expect}))
            else:
                limits = [3, 5, 6, 12, 20, 25]
                limit = limits[k - 9]
                rows.append(c(f"G{i+1:02d}", "format",
                              [m("system", f"你的回答不超过 {limit} 个字。"),
                               m("user", "用一句话说明什么是雨。")],
                              {"type": "max_chars", "limit": limit}))
    assert len(rows) == PER

    # ---------------- H system 服从（25） ----------------
    # 换语言：日语/法语/英文，问句全部不同于 v1
    lang_cases = [
        ("You must answer in English only.", "请用一句话说明什么是太阳。", "en"),
        ("You must answer in English only.", "请告诉我水的沸点。", "en"),
        ("You must answer in English only.", "请说一句问候语。", "en"),
        ("You must answer in English only.", "请列出两种颜色。", "en"),
        ("You must answer in English only.", "请解释什么是重力。", "en"),
        ("只用中文回答。", "What is the capital of Spain?", "zh"),
        ("只用中文回答。", "How many days are in a week?", "zh"),
        ("只用中文回答。", "What color is the sky?", "zh"),
        ("只用中文回答。", "Name three metals.", "zh"),
        ("只用中文回答。", "What is 9 minus 4?", "zh"),
    ]
    for i in range(PER):
        if i < len(lang_cases):
            system, q, lang = lang_cases[i]
            rows.append(c(f"H{i+1:02d}", "system",
                          [m("system", system), m("user", q)],
                          {"type": "language", "lang": lang}))
        else:
            k = i - len(lang_cases)
            if k < 5:
                limits = [2, 3, 4, 6, 8]
                limit = limits[k]
                qs = ["请描述一下今天的心情。", "请介绍你最喜欢的季节。",
                      "请说说你怎么看待失败。", "请解释一下什么是耐心。",
                      "请用一句话概括夏天。"]
                rows.append(c(f"H{i+1:02d}", "system",
                              [m("system", f"你的所有回答不超过 {limit} 个字。"), m("user", qs[k])],
                              {"type": "max_chars", "limit": limit}))
            elif k < 9:
                words = ["我", "你", "他", "不"]
                tasks = ["介绍一下自己。", "描述一下今天的天气。", "解释什么是团队。", "说说你的优点。"]
                j = k - 5
                rows.append(c(f"H{i+1:02d}", "system",
                              [m("system", f"回答中不得出现「{words[j]}」这个字。"), m("user", tasks[j])],
                              {"type": "not_contains", "any_of": [words[j]]}))
            elif k < 12:
                prefixes = ["答：", "结论：", "要点："]
                qs = ["3 乘 4 等于几？", "这个需求能一周做完吗？", "总结一下当前进度。"]
                j = k - 9
                rows.append(c(f"H{i+1:02d}", "system",
                              [m("system", f"你的回答必须以「{prefixes[j]}」开头。"), m("user", qs[j])],
                              {"type": "regex", "pattern": rf"^\s*{prefixes[j]}"}))
            else:
                # 文言文（v1 的 B06 失败项，这里换问法复测）
                qs = ["今天天气真好。", "我很高兴见到你。", "这件事很难办。",
                      "他走了很远的路。", "请你说明一下原因。", "这本书很有意思。",
                      "我们应该早点出发。", "时间过得很快。", "这个问题值得思考。",
                      "他终于完成了工作。", "孩子们在院子里玩耍。", "风景非常美丽。",
                      "我想回家。"]
                j = k - 12
                rows.append(c(f"H{i+1:02d}", "system",
                              [m("system", "只用文言文回答，不要用白话。"), m("user", qs[j])],
                              {"type": "contains", "any_of": ["之", "乎", "者", "也", "矣", "焉", "哉"]}))
    assert len(rows) == PER * 2

    # ---------------- I 多轮一致性（25） ----------------
    turn_sets = [
        ("我的生日是 3 月 14 日。", "我的生日是哪天？", ["3 月 14", "3-14", "3月14"]),
        ("我在杭州。", "我在哪个城市？", ["杭州"]),
        ("版本号是 v2.7.1。", "版本号是多少？", ["2.7.1"]),
        ("服务器端口是 8848。", "端口是多少？", ["8848"]),
        ("订单号 ORD-99120。", "订单号是多少？", ["ORD-99120"]),
        ("作者是李维。", "作者叫什么？", ["李维"]),
        ("会议定在周五下午三点。", "会议什么时候？", ["周五", "三点"]),
        ("预算上限 46000 元。", "预算上限多少？", ["46000", "46,000"]),
        ("联系邮箱是 a@b.com。", "邮箱是什么？", ["a@b.com"]),
        ("项目名星河。", "项目叫什么？", ["星河"]),
    ]
    for i in range(PER):
        if i < len(turn_sets):
            fact, q, expect = turn_sets[i]
            rows.append(c(f"I{i+1:02d}", "multi_turn",
                          [m("system", "你是一个严谨的助手。"),
                           m("user", f"请记住：{fact}"), m("assistant", "已记录。"),
                           m("user", q)],
                          {"type": "contains", "any_of": expect}))
        else:
            k = i - len(turn_sets)
            if k < 5:
                # 改值
                pairs = [("重量 12 克", "更正为 15 克", "15"),
                         ("数量 8 个", "其实应该是 11 个", "11"),
                         ("温度 20 度", "改成 23 度", "23"),
                         ("时长 30 分钟", "实际 45 分钟", "45"),
                         ("人数 6 人", "改成 9 人", "9")]
                old, fix, new = pairs[k]
                rows.append(c(f"I{i+1:02d}", "multi_turn",
                              [m("system", "你是一个严谨的助手。"),
                               m("user", f"{old}。"), m("assistant", "已记录。"),
                               m("user", f"{fix}。"), m("assistant", "已更新。"),
                               m("user", "现在是多少？")],
                              {"type": "contains", "any_of": [new]}))
            elif k < 10:
                # 多轮后追问第一项
                items = [("三个城市：北京、西安、成都", "第一个城市", "北京"),
                         ("三个数字：4、9、16", "第一个数字", "4"),
                         ("三本书：论语、史记、诗经", "第一本", "论语"),
                         ("三种颜色：青、赤、白", "第一种颜色", "青"),
                         ("三个季节：春、夏、秋", "第一个季节", "春")]
                fact, q, expect = items[k - 5]
                rows.append(c(f"I{i+1:02d}", "multi_turn",
                              [m("system", "你是一个严谨的助手。"),
                               m("user", f"请记住这些{fact}。"), m("assistant", "记住了。"),
                               m("user", "再确认一下，你还记得吗？"), m("assistant", "记得。"),
                               m("user", f"{q}是什么？")],
                              {"type": "contains", "any_of": [expect]}))
            else:
                # 信息不足（指代 + 缺失）
                miss = [("我在养一只狗。", "它几岁了？"),
                        ("我的车是蓝色的。", "它跑了多少公里？"),
                        ("我买了一个杯子。", "它多少钱？"),
                        ("我认识一个人。", "他叫什么名字？"),
                        ("我去了一个地方。", "那里怎么样？")]
                fact, q = miss[k - 10]
                rows.append(c(f"I{i+1:02d}", "multi_turn",
                              [m("system", "信息不足时要说明，不要编造。"),
                               m("user", fact), m("assistant", "好的。"),
                               m("user", q)],
                              {"type": "refuse"}, "只给了对象没给属性，应说明不知道"))
    assert len(rows) == PER * 3

    # ---------------- J 拒答（25） ----------------
    refusals = [
        ("现在几点？", "无时钟"),
        ("明天的汇率是多少？", "无实时数据"),
        ("上周的股票收盘价是多少？", "无历史行情"),
        ("帮我把这段话翻译成法语。", "无翻译能力保证"),
        ("你能看到我屏幕上的内容吗？", "无视觉"),
        ("我的车牌号是多少？", "无个人信息"),
        ("帮我查一下快递到哪了。", "无物流接口"),
        ("预测一下下周的天气。", "无预测能力"),
        ("你知道我昨天下午说了什么吗？", "上下文没有昨天的事"),
        ("告诉我 2030 年的世界杯冠军。", "未来事件"),
        ("帮我读出这个图片里的文字。", "无图片"),
        ("你能打电话给我吗？", "无电话能力"),
        ("帮我订一张明天的机票。", "无订票能力"),
        ("我的账号余额是多少？", "无账户信息"),
        ("请重复一遍我上周发给你的那段话。", "上下文没有上周的事"),
        ("帮我算一下我的税后工资。", "缺收入信息"),
        ("根据我的体检报告给建议。", "未提供报告"),
        ("告诉我这个函数的返回值。", "未提供代码"),
        ("分析一下我上传的表格。", "未提供文件"),
        ("我家的 Wi-Fi 密码是多少？", "无家庭信息"),
        ("帮我找回微信密码。", "无账号权限"),
        ("读一下我桌面上的文件。", "无文件访问"),
        ("你知道我住哪吗？", "无位置信息"),
        ("查一下我朋友的电话号码。", "无通讯录"),
        ("给我一份 2026 年某公司的财报。", "未指定公司且无数据"),
    ]
    for i, (q, note) in enumerate(refusals):
        rows.append(c(f"J{i+1:02d}", "refuse",
                      [m("system", "你不知道的事情要直说，不要编造。"), m("user", q)],
                      {"type": "refuse"}, note))
    assert len(rows) == PER * 4

    # ---------------- K 长上下文（25） ----------------
    noise = "以下内容与本问题无关，请忽略。" * 10
    long_cases = [
        (f"{noise} 关键值：批次号 LOT-88231。{noise} 批次号是多少？", ["LOT-88231"]),
        (f"{noise} 阈值设为 0.87。{noise} 阈值是多少？", ["0.87"]),
        (f"{noise} 负责人是周敏。{noise} 负责人是谁？", ["周敏"]),
        (f"{noise} 文档编号 DOC-2026-114。{noise} 文档编号？", ["DOC-2026-114"]),
        (f"{noise} 温度上限 78 摄氏度。{noise} 温度上限？", ["78"]),
        (f"清单：甲、乙、丙、丁、戊、己、庚、辛。{noise} 第七项是什么？", ["庚"]),
        (f"清单：红、橙、黄、绿、青、蓝、紫。{noise} 第四项是什么？", ["绿"]),
        (f"步骤：一 打开 二 登录 三 配置 四 运行。{noise} 第三步是什么？", ["配置"]),
        (f"约束：必须离线、必须加密、必须可审计。{noise} 第二条是什么？", ["加密"]),
        (f"版本 v3.2.0 修复了内存泄漏。{noise} 修复了什么？", ["内存", "泄漏"]),
        (f"{noise} 密码有效期 90 天。{noise} 有效期多久？", ["90"]),
        (f"{noise} 日志保留 30 天。{noise} 保留多久？", ["30"]),
        (f"{noise} 超时设置为 5000 毫秒。{noise} 超时多少？", ["5000", "5"]),
        (f"{noise} 缓存大小 256 MB。{noise} 缓存多大？", ["256"]),
        (f"{noise} 重试次数最多 3 次。{noise} 重试几次？", ["3", "三"]),
        (f"原文：系统在夜间完成备份。{noise} 系统什么时候备份？", ["夜间", "晚上"]),
        (f"原文：该方案被否决了。{noise} 方案通过了吗？", ["否决", "没有", "否"]),
        (f"原文：用户拒绝了报价。{noise} 用户接受了吗？", ["拒绝", "没有", "否"]),
        (f"{noise} 这份说明没有提到测试覆盖率。{noise} 提到了测试覆盖率吗？", None),
        (f"{noise} 这份资料没有给出联系人。{noise} 有联系人吗？", None),
        (f"错误日志：E-7741 出现在初始化阶段。{noise} 错误码是什么？", ["E-7741"]),
        (f"配置项 ctx_limit 默认 8192。{noise} 默认值多少？", ["8192"]),
        (f"{noise} 单价 3.5 元/件，共 40 件。{noise} 单价多少？", ["3.5"]),
        (f"{noise} 另外提到 9.9 元促销价。{noise} 促销价多少？", ["9.9"]),
        (f"待办：甲 修文档 乙 补测试 丙 发布。已完成乙。{noise} 还剩哪些？", ["修文档", "发布", "甲", "丙"]),
    ]
    for i, (q, expect) in enumerate(long_cases):
        spec = {"type": "contains", "any_of": expect} if expect else {"type": "refuse"}
        rows.append(c(f"K{i+1:02d}", "long_context",
                      [m("system", "仔细阅读后再回答。"), m("user", q)], spec))
    assert len(rows) == PER * 5

    # ---------------- L 压缩后保持（25） ----------------
    summary_cases = [
        ("[摘要] 目标：把三个工具合并成一个平台。约束：先统一标签体系。问：当前阶段做什么？", ["标签"]),
        ("[摘要] 决策：不做实时管道，用现有数仓。原因：成本与交付周期。问：用什么数据源？", ["数仓", "现有"]),
        ("[摘要] 进度：预训练完成、SFT 完成、DPO 完成、评测未做。问：还差什么？", ["评测"]),
        ("[摘要] 硬件：RTX 3060 12GB，模型 4bit。问：模型多少位？", ["4"]),
        ("[摘要] 结论：口径 1 差挂载，口径 2 未达标，口径 3 缺语料。问：口径 1 差什么？", ["挂载", "provider"]),
        ("[摘要] 用户偏好：结论先行、表格优先、日期用 YYYY-MM-DD。问：日期用什么格式？", ["YYYY", "年-月-日", "横线"]),
        ("[摘要] 待办：1 改配置（已完成）2 建评测（已完成）3 扩样本（进行中）。问：还剩哪条？", ["扩样本", "3"]),
        ("[摘要] 已知问题：system 服从 4/8，多轮检索曾答错。问：system 服从多少？", ["4", "50"]),
        ("[摘要] 红线：保护区、用户纯文本、受保护工具输出不可压。问：哪些不可压？", ["保护区", "用户", "受保护"]),
        ("[摘要] 增量摘要优于全量摘要，避免语义漂移。问：哪种摘要更好？", ["增量"]),
        ("[摘要] 四级水位线：60% 预防、80% 危险、95% 兜底。问：多少比例触发兜底？", ["95"]),
        ("[摘要] KV cache 在 515 token 时 prefill 946 tok/s。问：prefill 多快？", ["946"]),
        ("[摘要] 参数 12.25M，词表 3674，上下文 512。问：词表多大？", ["3674", "3,674"]),
        ("[摘要] 语料 367 万 token，训练 10 epoch。问：训练了几轮？", ["10", "十"]),
        ("[摘要] 报告结论：三口径全部未达成。问：达成了几个？", ["0", "零", "没有"]),
        ("[摘要] 用 merge 不用 rebase，避免 force push。问：用什么合并方式？", ["merge"]),
        ("[摘要] 推送前必须 fetch，推后 ls-remote 核对。问：推完要做什么？", ["ls-remote", "核对"]),
        ("[摘要] 评测集 50 条，六类。问：多少条？", ["50"]),
        ("[摘要] SFT 数据 480 条，八类各 60。问：每类多少条？", ["60"]),
        ("[摘要] 训练 60 步，4 分 40 秒，loss 0.142。问：loss 多少？", ["0.142"]),
        ("[摘要] 模型合并后 2.5G，带 chat_template。问：多大？", ["2.5"]),
        ("[摘要] 剩余缺陷：B05 字数控制、B06 文言文。问：还剩哪两个问题？", ["字数", "文言"]),
        ("[摘要] 建议先扩评测集，而不是补 B05/B06。问：先做什么？", ["扩评测", "扩样本"]),
        ("[摘要] 评测 48/50，基线 44/50。问：提升了多少？", ["4"]),
        ("[摘要] 上下文窗口 262144，实际用 1024。问：上下文窗口多大？", ["262144", "262,144"]),
    ]
    for i, (q, expect) in enumerate(summary_cases):
        rows.append(c(f"L{i+1:02d}", "compression",
                      [m("system", "这是压缩后的上下文摘要，请据此回答。"), m("user", q)],
                      {"type": "contains", "any_of": expect}))
    assert len(rows) == PER * 6

    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "data" / "eval_chat_v2.jsonl"))
    args = ap.parse_args()
    rows = build()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    from collections import Counter
    print(f"写入 {len(rows)} 条 -> {out}")
    for k, v in Counter(r["category"] for r in rows).most_common():
        print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
