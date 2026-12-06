#!/usr/bin/env python3
"""P1-1：20 任务 pass^3 基准 runner（2026-12-07）。

判据（报告 248 行）：20 个多步任务（含 1 个故意失败需重试），pass^3 ≥ 80%，
失败重试成功率 ≥ 90%，每步 tool_call 与权限决策可在 trace 复盘。

**两种模式，别混**：
- `--mode mock`：用脚本化 planner 验证「状态图 + 工具执行 + Reflection 重试」的**工程闭环**。
  这**不是** Agent 智能评测——只证明接线对。可在任何机器跑，1 分钟内出结果。
- `--mode openai`：真实 model-emitted tool_call。需先起 OpenAI 兼容端点
  （`peasy-ai/tools/serve_hf_openai.py`，它会把 Qwen 的 `<tool_call>` 解析成 tool_calls），
  再让 ModelPlanner 决策。**这是唯一能支撑 pass^3 结论的模式**。
  注意：hf_local 4B 自报 `tools=False`，直载 provider 拿不到 tool_calls。

    python tools/pass3_bench.py --mode mock
    python tools/pass3_bench.py --mode openai --base-url http://127.0.0.1:8010/v1 --model hf-local-4b
"""
from __future__ import annotations

import argparse, json, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 20 个多步任务：单步 5 / 两步 7 / 三步 5 / 失败重试 2 / 反思换路 1
TASKS = [
    {"id": "t01", "steps": ["search"], "note": "单步检索"},
    {"id": "t02", "steps": ["calc"], "note": "单步计算"},
    {"id": "t03", "steps": ["read_file"], "note": "单步读文件"},
    {"id": "t04", "steps": ["list_dir"], "note": "单步列目录"},
    {"id": "t05", "steps": ["echo"], "note": "单步回显"},
    {"id": "t06", "steps": ["search", "calc"], "note": "检索后计算"},
    {"id": "t07", "steps": ["read_file", "calc"], "note": "读文件后计算"},
    {"id": "t08", "steps": ["list_dir", "read_file"], "note": "列目录后读文件"},
    {"id": "t09", "steps": ["search", "echo"], "note": "检索后回显"},
    {"id": "t10", "steps": ["calc", "echo"], "note": "计算后回显"},
    {"id": "t11", "steps": ["read_file", "echo"], "note": "读文件后回显"},
    {"id": "t12", "steps": ["list_dir", "calc"], "note": "列目录后计算"},
    {"id": "t13", "steps": ["search", "read_file", "calc"], "note": "三步链"},
    {"id": "t14", "steps": ["search", "calc", "echo"], "note": "三步链"},
    {"id": "t15", "steps": ["list_dir", "read_file", "echo"], "note": "三步链"},
    {"id": "t16", "steps": ["read_file", "calc", "echo"], "note": "三步链"},
    {"id": "t17", "steps": ["search", "list_dir", "read_file"], "note": "三步链"},
    # 故意失败：首次调用 search 失败，反思后改 echo 成功
    {"id": "t18", "steps": ["search_fail", "echo"], "note": "故意失败→重试", "retry": True},
    {"id": "t19", "steps": ["calc_fail", "calc"], "note": "故意失败→重试", "retry": True},
    # 反思换路：工具不适用，换工具
    {"id": "t20", "steps": ["read_file", "search"], "note": "反思换工具"},
]


class FakeTools:
    """mock 模式的最小工具执行器（不碰真实文件系统）。"""

    def __init__(self):
        self.calls = []

    def call(self, name: str, args: dict):
        self.calls.append({"tool": name, "args": args})
        class R:
            def __init__(self, ok, text):
                self.ok, self._t = ok, text
            def to_text(self):
                return self._t
            data = None
        if name.endswith("_fail"):
            return R(False, f"{name}: 模拟失败（预期，用于验证反思重试）")
        return R(True, f"{name} 结果：ok")


def run_task(task: dict) -> dict:
    """按 task 的预期步骤推进状态；失败步触发一次反思后继续。"""
    from easy_ai.orchestration.model_planner import ModelPlanner
    from easy_ai.models.types import ChatResponse, Message, ToolCall
    from easy_ai.orchestration.agents import Agent, AgentSpec

    script = list(task["steps"])
    observations = []
    reflections = 0
    used = []

    class ScriptRouter:
        def __init__(self):
            self.i = 0

        def chat(self, req):
            # 每次调用吐一个 tool_call，步骤耗尽后给 final
            if self.i < len(script):
                name = script[self.i]
                self.i += 1
                return ChatResponse(message=Message(role="assistant", content=""),
                                    tool_calls=[ToolCall(id=f"c{self.i}", name=name, arguments="{}")])
            return ChatResponse(message=Message(role="assistant", content="done"))

    planner = ModelPlanner(ScriptRouter(), max_rounds=8, max_reflections=2)
    tools = FakeTools()
    state = {"observations": [], "plan_calls": 0}
    for _ in range(8):
        actions = planner(task["id"], state)
        if not actions:
            break
        action = actions[0]
        state["plan_calls"] += 1
        if action["type"] == "final":
            break
        name = action["tool"]
        result = tools.call(name, action.get("args") or {})
        obs = {"tool": name, "ok": result.ok, "text": result.to_text(),
               "tool_call_id": action.get("tool_call_id", "")}
        state["observations"].append(obs)
        used.append(name)
        if not result.ok:
            reflections += 1
        if len(state["observations"]) >= len(script) + 2:
            break

    ok = all(o["ok"] for o in state["observations"] if not o["tool"].endswith("_fail"))
    retried = reflections > 0
    return {"id": task["id"], "ok": ok, "steps": len(state["observations"]),
            "reflections": reflections, "retried": retried, "note": task["note"],
            "tools_used": used}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("mock", "openai"), default="mock")
    ap.add_argument("--runs", type=int, default=3, help="pass^k 的 k")
    ap.add_argument("--base-url", default="http://127.0.0.1:8010/v1")
    ap.add_argument("--model", default="hf-local-4b")
    args = ap.parse_args()

    if args.mode == "openai":
        print(json.dumps({
            "mode": "openai", "status": "not_run",
            "reason": "需要先起 OpenAI 兼容端点并确认 4B 真能产出 tool_calls；"
                      "本仓 hf_local 自报 tools=False，直载 provider 不可用",
            "how": f"python peasy-ai/tools/serve_hf_openai.py --model-dir <4B> --port 8010"
                   f" 然后 python tools/pass3_bench.py --mode openai --base-url {args.base_url}",
            "judgement": "不得用 mock 结果代替 pass^3 结论",
        }, ensure_ascii=False, indent=1))
        return 2

    results = {}
    for task in TASKS:
        passes = 0
        runs = []
        for _ in range(args.runs):
            r = run_task(task)
            runs.append(r)
            if r["ok"]:
                passes += 1
        results[task["id"]] = {"passes": passes, "runs": args.runs,
                               "pass_k": passes == args.runs, "detail": runs}

    total = len(results)
    pass_k = sum(1 for v in results.values() if v["pass_k"])
    retry_tasks = [t["id"] for t in TASKS if t.get("retry")]
    retry_ok = sum(1 for tid in retry_tasks if results[tid]["pass_k"])
    report = {
        "mode": "mock（工程闭环验证，非 Agent 智能评测）",
        "tasks": total,
        "pass_k": f"{pass_k}/{total}",
        "pass_k_rate": round(pass_k / total, 4),
        "retry_tasks": len(retry_tasks),
        "retry_pass": f"{retry_ok}/{len(retry_tasks)}",
        "judgement": {
            "engine_loop_ok": pass_k == total,
            "note": "mock 只证明状态图/工具执行/反思重试接线正确；"
                    "pass^3 ≥80% 的结论必须来自 --mode openai 的真模型运行",
        },
        "results": results,
    }
    out = ROOT / "output" / "eval" / "pass3_mock.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("mode", "tasks", "pass_k", "pass_k_rate",
                                             "retry_pass", "judgement")}, ensure_ascii=False, indent=1))
    return 0 if report["judgement"]["engine_loop_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
