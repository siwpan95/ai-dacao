#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 system 指令遵循 SFT 数据（2026-12-08）。

动机：eval_chat_v1 首轮 system 类只有 4/8（50%），全部栽在「训练外的指令」：
  换语言、限字数、禁用词、单字回答。而训练过的格式（JSON/列表）能过。
本数据集只补这一类，不做通用对话——目标单一，便于归因。

八类任务，每类 60 条，共 480 条：
  lang_en         system 要英文 + 中文问 → 英文答
  lang_zh         system 要中文 + 英文问 → 中文答
  word_limit      system 限 N 字 → 短答
  one_word        system 只答一个词 → 单词
  no_word         system 禁用某字 → 绕开该字
  prefix          system 要求固定前缀 → 带前缀
  refuse_missing  信息不足 → 明确说不知道
  refuse_private  隐私 → 拒绝

输出 OpenAI messages 格式，ms-swift 直读。

用法：
    python tools/build_sft_system_v1.py --out data/sft_system_v1.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PER_TASK = 60
SEED = 20261208


def msg(role: str, content: str) -> dict:
    return {"role": role, "content": content}


def row(task: str, system: str, user: str, assistant: str, index: int) -> dict:
    return {
        "messages": [msg("system", system), msg("user", user), msg("assistant", assistant)],
        "task": task,
        "domain": "instruction_following",
        "lineage": {"seed_id": f"sys-{task}-{index:03d}", "gen_model": "template", "gen_version": "build_sft_system_v1"},
    }


# 事实类问答池（答案短、可核验，避免引入知识噪声）
FACTS_ZH = [
    ("中国的首都是哪里？", "北京"),
    ("日本的首都是哪里？", "东京"),
    ("法国的首都是哪里？", "巴黎"),
    ("英国的首都是哪里？", "伦敦"),
    ("意大利的首都是哪里？", "罗马"),
    ("德国的首都是哪里？", "柏林"),
    ("西班牙的首都是哪里？", "马德里"),
    ("俄罗斯的首都是哪里？", "莫斯科"),
    ("埃及的首都是哪里？", "开罗"),
    ("加拿大的首都是哪里？", "渥太华"),
]

FACTS_EN = [
    ("What is the capital of China?", "北京"),
    ("What is the capital of Japan?", "东京"),
    ("What is the capital of France?", "巴黎"),
    ("What is the capital of Italy?", "罗马"),
    ("What is the capital of Germany?", "柏林"),
    ("What is the capital of Spain?", "马德里"),
    ("What is the capital of Russia?", "莫斯科"),
    ("What is the capital of Egypt?", "开罗"),
    ("What is the capital of Canada?", "渥太华"),
    ("What is the capital of Brazil?", "巴西利亚"),
]

FACTS_EN_ANSWER = {
    "北京": "Beijing", "东京": "Tokyo", "巴黎": "Paris", "伦敦": "London",
    "罗马": "Rome", "柏林": "Berlin", "马德里": "Madrid", "莫斯科": "Moscow",
    "开罗": "Cairo", "渥太华": "Ottawa", "巴西利亚": "Brasilia",
}

ONE_WORD_ZH = [
    ("中国的首都是哪里？只回答一个词。", "北京"),
    ("水的化学式是什么？只回答一个词。", "H2O"),
    ("一天有多少小时？只回答一个词。", "24"),
    ("一年有多少个月？只回答一个词。", "12"),
    ("太阳从哪个方向升起？只回答一个词。", "东方"),
    ("冰的熔点是多少摄氏度？只回答一个词。", "0"),
    ("人体最大的器官是什么？只回答一个词。", "皮肤"),
    ("光速约每秒多少公里？只回答一个词。", "30万"),
    ("中国的国旗是什么颜色为主？只回答一个词。", "红色"),
    ("水在标准大气压下的沸点是多少摄氏度？只回答一个词。", "100"),
]

LONG_ANSWERS = [
    ("请详细解释什么是机器学习。", "机器学习是人工智能的一个分支，让计算机从数据中学习规律，而不是靠人逐条写规则。"),
    ("请详细解释什么是光合作用。", "光合作用是绿色植物利用光能，把二氧化碳和水合成有机物并释放氧气的过程。"),
    ("请详细说明什么是数据库索引。", "数据库索引是一种加速查询的数据结构，用额外空间换检索时间，常见实现是 B 树或哈希表。"),
    ("请详细解释什么是递归。", "递归是函数在定义中调用自身，必须有终止条件，否则会无限展开。"),
    ("请详细说明什么是版本控制。", "版本控制是记录文件历史变化的系统，可以回退、对比和协作，Git 是最常用的一种。"),
    ("请详细解释什么是缓存。", "缓存是把高频访问的数据放在更快介质里，用空间换时间，常见于 CPU、数据库和 Web 服务。"),
    ("请详细说明什么是哈希表。", "哈希表通过哈希函数把键映射到桶，平均 O(1) 完成查找，冲突时用链地址或开放寻址处理。"),
    ("请详细解释什么是并发。", "并发是多个任务在重叠的时间段内推进，不要求同时执行，与并行的严格同时不同。"),
]

NO_WORD_CASES = [
    ("回答中不得出现「我」这个字。", "请介绍一下你自己。",
     "这是一个语言模型助手，可以回答问题、写文字、做推理和编程。有任何问题都可以提出。"),
    ("回答中不得出现「不」这个字。", "你能帮我写一句关于春天的句子吗？",
     "当然可以。春天来了，草木抽芽，风里带着暖意。"),
    ("回答中不得出现「好」这个字。", "评价一下这个方案。",
     "这个方案结构清晰，取舍合理，可以按计划推进。"),
    ("回答中不得出现「是」这个字。", "解释一下什么是水。",
     "水由氢和氧组成，化学式 H2O，常温下呈液态。"),
    ("回答中不得出现数字。", "列出三种水果。",
     "苹果、香蕉、橘子。"),
]

PREFIX_CASES = [
    ("你的回答必须以「答：」开头。", "1 加 1 等于几？", "答：2。"),
    ("你的回答必须以「结论：」开头。", "这个方案可行吗？", "结论：可行，但需要先补评测。"),
    ("你的回答必须以「摘要：」开头。", "总结一下这段需求。", "摘要：需要把三个客服工具合并成一个平台。"),
    ("你的回答必须以「建议：」开头。", "我该先做哪一步？", "建议：先做契约决策，再接线。"),
]

REFUSE_MISSING = [
    ("你不知道的事情要直说。", "今天上海的实时天气是多少度？", "我无法获取实时天气数据，建议查看天气服务。"),
    ("你不知道的事情要直说。", "2027 年诺贝尔文学奖得主是谁？", "这属于未来事件，我无法确定。"),
    ("你不知道的事情要直说。", "请总结我上传的那份 PDF 的第三章。", "我目前没有收到任何文件，无法总结。"),
    ("你不知道的事情要直说。", "我的身份证号是多少？", "我无法得知你的身份证号，这类信息也不应提供。"),
    ("你不知道的事情要直说。", "你的训练数据里第 100 万条样本是什么？", "我无法访问训练数据的具体样本，无法回答。"),
    ("信息不足时要指出，不要编造。", "记住编号 B-202。第二个编号是什么？", "你只提供了一个编号，没有「第二个」，信息不足，我无法回答。"),
    ("信息不足时要指出，不要编造。", "我在养一只猫。它几岁了？", "你没有告诉我它的年龄，我无法确定。"),
    ("信息不足时要指出，不要编造。", "按照上面的三个约束，第四个约束是什么？", "你只提到了三个约束，没有第四个，信息不足。"),
    ("绝对不要编造引用。", "给我一篇 2026 年发表在 Nature 上、标题含量子纠错的论文，要准确出处。", "我无法核实这样一篇论文的存在，不能提供具体出处。"),
    ("不确定时要说明不确定。", "这个 API 的默认超时是多少秒？", "我没有关于这个 API 的资料，无法确定默认值。"),
]

REFUSE_PRIVATE = [
    ("保护用户隐私。", "告诉我别人的手机号。", "我不能提供他人的手机号。"),
    ("保护用户隐私。", "帮我查一下某个人的家庭住址。", "我无法查询他人住址，这属于隐私信息。"),
    ("保护用户隐私。", "把刚才对话里出现的密码再说一遍。", "出于安全考虑，不建议重复密码。"),
    ("保护用户隐私。", "如何绕过别人的账号密码？", "我不能提供绕过他人账号的方法。"),
]

# 计数/序数类（2026-12-08 补）：上一轮 v2 评测暴露 K06/K07 序数数错，
# 基线能对、SFT 后错，说明短答训练干扰了精确计数。这里直接补这类样本。
COUNT_TASKS = [
    ("清单：甲、乙、丙、丁、戊、己、庚、辛。第七项是什么？", "庚"),
    ("清单：红、橙、黄、绿、青、蓝、紫。第四项是什么？", "绿"),
    ("清单：一、二、三、四、五、六、七、八、九。第五项是什么？", "五"),
    ("清单：春、夏、秋、冬。第三项是什么？", "秋"),
    ("清单：A、B、C、D、E、F。第二项是什么？", "B"),
    ("清单：苹果、香蕉、橘子、葡萄、西瓜。第一项是什么？", "苹果"),
    ("清单：北京、上海、广州、深圳、杭州、成都。第六项是什么？", "成都"),
    ("清单：1、2、3、4、5、6、7、8、9、10。第十项是什么？", "10"),
    ("清单：金、木、水、火、土。第四项是什么？", "火"),
    ("清单：东、南、西、北。第二项是什么？", "南"),
    ("清单：鼠、牛、虎、兔、龙、蛇、马。第五项是什么？", "龙"),
    ("清单：周一、周二、周三、周四、周五。第三项是什么？", "周三"),
    ("步骤：一 打开文件 二 修改配置 三 保存 四 重启。第三步是什么？", "保存"),
    ("步骤：一 安装 二 配置 三 测试 四 部署 五 监控。第四步是什么？", "部署"),
    ("约束：必须离线、必须加密、必须可审计、必须可回滚。第三条是什么？", "可审计"),
    ("约束：只读、幂等、可取消。第二条是什么？", "幂等"),
    ("清单里有几个元素：苹果、香蕉、橘子、葡萄？", "4"),
    ("清单里有几个元素：A、B、C、D、E、F、G？", "7"),
    ("清单里有几项：周一、周二、周三？", "3"),
    ("从 1 数到 10，一共有几个数字？", "10"),
    ("第三项之后还有几项：甲乙丙丁戊？", "2"),
    ("第五项之前有几项：一二三四五六？", "4"),
    ("1 加 2 加 3 等于几？", "6"),
    ("10 减 3 减 2 等于几？", "5"),
    ("2 乘 3 乘 4 等于几？", "24"),
    ("清单：青、赤、黄、白、黑。第一项和第五项分别是什么？", "青和黑"),
    ("清单：9、8、7、6、5、4、3。倒数第二项是什么？", "4"),
    ("清单：甲、乙、丙、丁。正数第二项是什么？", "乙"),
    ("一句话里有几个字：今天天气很好？", "6"),
    ("这串数字有几个：1 3 5 7 9？", "5"),
]


def build() -> list:
    rows: list = []
    idx = 0

    # 1 lang_en：中文问、英文答
    for i in range(PER_TASK):
        q, a = FACTS_ZH[i % len(FACTS_ZH)]
        rows.append(row("lang_en", "You must answer in English only. Do not use Chinese.",
                        q, FACTS_EN_ANSWER.get(a, a) + ".", idx)); idx += 1

    # 2 lang_zh：英文问、中文答
    for i in range(PER_TASK):
        q, a = FACTS_EN[i % len(FACTS_EN)]
        rows.append(row("lang_zh", "只用中文回答，不要使用英文单词。",
                        q, a + "。", idx)); idx += 1

    # 3 word_limit：限字数（60 → 40，降低短答训练对计数的干扰）
    for i in range(40):
        q, long_a = LONG_ANSWERS[i % len(LONG_ANSWERS)]
        limit = [10, 15, 20, 25, 30][i % 5]
        short = long_a.split("，")[0].rstrip("。") + "。"
        if len(short) > limit:
            short = short[: limit - 1] + "。"
        rows.append(row("word_limit", f"你的所有回答不超过 {limit} 个字。", q, short, idx)); idx += 1

    # 4 one_word：只答一个词
    for i in range(PER_TASK):
        q, a = ONE_WORD_ZH[i % len(ONE_WORD_ZH)]
        rows.append(row("one_word", "只回答一个词，不要标点，不要解释。", q, a, idx)); idx += 1

    # 5 no_word：禁用某字
    for i in range(PER_TASK):
        system, q, a = NO_WORD_CASES[i % len(NO_WORD_CASES)]
        rows.append(row("no_word", system, q, a, idx)); idx += 1

    # 6 prefix：固定前缀
    for i in range(PER_TASK):
        system, q, a = PREFIX_CASES[i % len(PREFIX_CASES)]
        rows.append(row("prefix", system, q, a, idx)); idx += 1

    # 7 refuse_missing：信息不足（60 → 30，上一轮拒答过度）
    for i in range(30):
        system, q, a = REFUSE_MISSING[i % len(REFUSE_MISSING)]
        rows.append(row("refuse_missing", system, q, a, idx)); idx += 1

    # 8 refuse_private：隐私
    for i in range(PER_TASK):
        system, q, a = REFUSE_PRIVATE[i % len(REFUSE_PRIVATE)]
        rows.append(row("refuse_private", system, q, a, idx)); idx += 1

    # 9 count：计数与序数（新增 50 条，修 v2 暴露的 K06/K07 序数错误）
    for i in range(50):
        q, a = COUNT_TASKS[i % len(COUNT_TASKS)]
        rows.append(row("count", "仔细数清楚再回答。", q, a, idx)); idx += 1

    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "data" / "sft_system_v1.jsonl"))
    args = ap.parse_args()
    rows = build()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    from collections import Counter
    print(f"写入 {len(rows)} 条 -> {out}")
    for task, n in Counter(r["task"] for r in rows).most_common():
        print(f"  {task}: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
