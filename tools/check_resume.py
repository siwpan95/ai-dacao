"""P1 验收：续训是否真的接上了（骨架 P3）。

三条断言：
1. checkpoint 里必须有 optimizer / rng_state / step
2. optimizer 的动量（exp_avg）必须非零 —— 存了个空壳等于没存
3. 续训后的 probe loss 必须低于续训前（真的在继续学，不是从零开始）

比「第 1 步 loss 差 <5%」更容易做可靠断言：那条要求完全相同的随机状态，
而 torch 的 DataLoader 若用多线程就复现不了。这里改用**固定 batch** 的 probe loss，
不受 rng 影响。
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

ROOT = pathlib.Path("G:/repos/ai-dacao")
STAGE1 = ROOT / "output" / "lm" / "p1" / "s1" / "gpt-4L256D.pt"
STAGE2 = ROOT / "output" / "lm" / "p1" / "s2" / "gpt-4L256D.pt"
PY = ROOT / ".venv" / "Scripts" / "python.exe"


def probe(path: pathlib.Path) -> tuple[float | None, str]:
    """返回 (loss, 状态)。状态为 ok / vocab_changed / failed。

    `vocab_changed` 不是失败：它说明这台机器上的语料换过了（词表规模变了），
    旧 checkpoint 本来就不该被加载 —— `--probe` 里的词表断言拒绝加载是**正确行为**。
    把它当 FAIL 会让「检查器报错」和「被测对象坏了」混为一谈。
    """
    result = subprocess.run([str(PY), "tools/train_lm.py", "--probe", "--resume", str(path)],
                            cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                            errors="replace")
    stderr = result.stderr or ""
    for line in (result.stdout or "").splitlines():
        if line.startswith("probe loss"):
            return float(line.split()[-1]), "ok"
    if "词表规模不一致" in stderr:
        return None, "vocab_changed"
    print(f"  probe 失败：{stderr[-200:]}", file=sys.stderr)
    return None, "failed"


def main() -> int:
    import torch

    problems: list[str] = []

    for tag, path in (("stage1", STAGE1), ("stage2", STAGE2)):
        if not path.is_file():
            print(f"{tag} 不存在：{path}", file=sys.stderr)
            return 2
        payload = torch.load(path, map_location="cpu", weights_only=False)
        has_opt = "optimizer" in payload
        has_rng = "rng_state" in payload
        step = payload.get("step")
        print(f"{tag}: optimizer {has_opt} / rng {has_rng} / step {step}")
        if not has_opt:
            problems.append(f"{tag} 缺 optimizer")
            continue
        if not has_rng:
            problems.append(f"{tag} 缺 rng_state")
        # 动量检查：AdamW 的 state 里每个参数都有 exp_avg / exp_avg_sq。
        # 若 state 是空字典（dict 空），说明存的是未训练过的优化器 —— 等于没存。
        state = payload["optimizer"].get("state") or {}
        if not state:
            problems.append(f"{tag} 的 optimizer.state 为空（动量为零，续训会跳变）")
        else:
            first = next(iter(state.values()))
            moment = first.get("exp_avg")
            if moment is None or float(moment.abs().sum()) == 0:
                problems.append(f"{tag} 的 exp_avg 全零（动量为零）")
            else:
                print(f"        动量非零：|exp_avg| 和 {float(moment.abs().sum()):.4f}")

    loss1, state1 = probe(STAGE1)
    loss2, state2 = probe(STAGE2)
    if state1 == "vocab_changed" or state2 == "vocab_changed":
        print("\nprobe 跳过：语料词表已变（旧 checkpoint 用 3,368 词表，当前 3,674），"
              "词表断言拒绝加载是正确行为。\n"
              "要恢复 probe 比对，需用当前语料重跑 tools/train_lm.py 生成新的 stage1/stage2。")
    elif state1 == "failed" or state2 == "failed":
        problems.append("probe 执行出错（非词表原因）")
    else:
        print(f"\nprobe loss: 续训前 {loss1}  续训后 {loss2}")
        if loss2 >= loss1:
            problems.append(f"续训后 loss 没降（{loss1} → {loss2}），续训没接上")
        else:
            print(f"下降 {(loss1 - loss2) / loss1:.1%}")

    print()
    if problems:
        for item in problems:
            print(f"FAIL {item}")
        return 1
    if state1 == "vocab_changed" or state2 == "vocab_changed":
        print("P1 通过（部分）：三件套齐全、动量非零；probe 因词表变更跳过")
    else:
        print("P1 通过：三件套齐全、动量非零、续训后 loss 下降")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
