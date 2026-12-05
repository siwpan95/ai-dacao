#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""golden.py —— 金标自检（四层校对链路第 1 层）

用途：证明工具链没有漂移，而不是证明作品合格。
输入：包内固定 fixture（tools/fixtures/ch910.md），不依赖外部知识库、不改 config.json。
判据：把 metrics.py 的关键读数与下面 GOLDEN 表逐位比对；任何一位不同即 FAIL。

    python3 tools/golden.py          # 人读
    python3 tools/golden.py --json   # 机读

退出码：0 = 尺子没变；1 = 工具链漂移（改过算法/依赖/编码，须回头查版本）。
参考：v8.1 回灌验证第 368 章八项读数逐位一致（profiles/shushan/docs/回灌验证-368.md）。
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIXTURE = os.path.join(HERE, "fixtures", "ch910.md")

# 2026-12-04 本机实测冻结值（工具链 v8.4；@SIWPAN）。
# 改算法或依赖后若有意漂移，须同步更新本表并在版本说明写明理由。
GOLDEN = {
    "n": 476,
    "n_s": 27,
    "n_p": 16,
    "mean": 17.63,
    "sd": 10.822,
    "cv": 0.614,
    "short8": 25.926,
    "bigram_entropy": 8.44,
    "semicolon": 25.21,
    "pattern_per_k": 6.303,
}


def main():
    if not os.path.isfile(FIXTURE):
        print("金标失败：缺 fixture %s" % FIXTURE)
        return 1

    r = subprocess.run(
        [sys.executable, os.path.join(HERE, "metrics.py"), FIXTURE],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        print("金标失败：metrics.py 退出码 %d\n%s" % (r.returncode, r.stderr[:300]))
        return 1
    try:
        got = json.loads(r.stdout)
    except Exception as e:
        print("金标失败：metrics.py 输出不是 JSON：%s" % e)
        return 1

    diffs = []
    for k, want in GOLDEN.items():
        actual = got.get(k)
        if actual != want:
            diffs.append({"field": k, "golden": want, "actual": actual})

    if "--json" in sys.argv:
        print(json.dumps({"fixture": "tools/fixtures/ch910.md",
                          "golden": GOLDEN, "actual": {k: got.get(k) for k in GOLDEN},
                          "diffs": diffs, "pass": not diffs}, ensure_ascii=False, indent=2))
    else:
        print("== 金标自检（尺子没变？）==")
        print("  样本：tools/fixtures/ch910.md（固定样章，非正文）")
        for k, want in GOLDEN.items():
            actual = got.get(k)
            mark = "OK" if actual == want else "DRIFT"
            print("  %-16s 金标 %-10s 实测 %-10s %s" % (k, want, actual, mark))
        if diffs:
            print("结论：FAIL — %d 项漂移。工具链或依赖已变，须查版本并更新 GOLDEN 表。" % len(diffs))
        else:
            print("结论：PASS — %d 项读数逐位一致，工具链未漂移。" % len(GOLDEN))
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())
