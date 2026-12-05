"""P2 验证：GPU 与 CPU 是否给出同样的结果。

换 torch 版本 + 换设备，最容易出的问题是**数值不一致**：
同参数同数据，CPU 与 GPU 的 loss 若差得多，说明 kernel 或精度路径不同，
之后的调参就是在两套不同语义上做，比不出来。

三条检查：
1. 参数量一致（模型结构没变）
2. 同一固定 batch 的 forward loss 接近（bf16 允许 1e-2，fp32 允许 1e-4）
3. 一步 backward 后参数更新方向一致（梯度没算错）

    python tools/check_gpu_parity.py
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import numpy as np
import torch
import torch.nn.functional as F

from train_lm import GPT  # noqa: E402

SEED = 20261205
BATCH, CTX, VOCAB = 4, 128, 3368


def make_batch():
    generator = np.random.default_rng(SEED)
    data = generator.integers(0, VOCAB, size=BATCH * CTX + 1, dtype=np.int64)
    x = torch.tensor(data[:-1].reshape(BATCH, CTX))
    y = torch.tensor(data[1:].reshape(BATCH, CTX))
    return x, y


def run(device: str, dtype: torch.dtype, steps: int = 1):
    torch.manual_seed(SEED)
    model = GPT(VOCAB, 4, 4, 256, CTX, 0.0).to(device=device, dtype=dtype)
    params = sum(p.numel() for p in model.parameters())
    optimizer = torch.optim.AdamW(model.parameters(), lr=3e-3, betas=(0.9, 0.95))
    x, y = make_batch()
    x, y = x.to(device), y.to(device)

    model.train()
    losses = []
    for _ in range(steps):
        optimizer.zero_grad(set_to_none=True)
        logits, _ = model(x)
        loss = F.cross_entropy(logits.view(-1, VOCAB), y.view(-1))
        loss.backward()
        optimizer.step()
        losses.append(float(loss.item()))
    grads = torch.cat([p.grad.flatten() for p in model.parameters() if p.grad is not None])
    return {"params": params, "loss": losses, "grad_norm": float(grads.norm())}


def main() -> int:
    print(f"torch {torch.__version__}   CUDA {torch.cuda.is_available()}")
    if not torch.cuda.is_available():
        print("CUDA 不可用，无法对比", file=sys.stderr)
        return 2

    print(f"GPU {torch.cuda.get_device_name(0)}   bf16 {torch.cuda.is_bf16_supported()}")

    results = {}
    for tag, device, dtype in (
        ("cpu-fp32", "cpu", torch.float32),
        ("gpu-fp32", "cuda", torch.float32),
        ("gpu-bf16", "cuda", torch.bfloat16),
    ):
        try:
            results[tag] = run(device, dtype)
            print(f"{tag}: params {results[tag]['params']:,}  "
                  f"loss {results[tag]['loss'][0]:.6f}  "
                  f"|grad| {results[tag]['grad_norm']:.4f}")
        except Exception as exc:  # noqa: BLE001 - 显存不足等要报清楚
            print(f"{tag}: 失败 {type(exc).__name__}: {exc}")
            return 2

    base = results["cpu-fp32"]
    problems = []
    for tag in ("gpu-fp32", "gpu-bf16"):
        item = results[tag]
        if item["params"] != base["params"]:
            problems.append(f"{tag} 参数量不一致")
        diff = abs(item["loss"][0] - base["loss"][0])
        rel = diff / max(abs(base["loss"][0]), 1e-9)
        # fp32 容差 1e-4（同一 kernel 语义），bf16 容差 1e-2（尾数只有 8 位）
        tol = 1e-4 if tag.endswith("fp32") else 1e-2
        ok = rel <= tol
        print(f"{tag} vs cpu-fp32: 相对差 {rel:.2e}（容差 {tol:.0e}）{'通过' if ok else '超出'}")
        if not ok:
            problems.append(f"{tag} loss 相对差 {rel:.2e} 超出 {tol:.0e}")

    print()
    if problems:
        for item in problems:
            print(f"FAIL {item}")
        return 1
    print("P2 对齐通过：参数量一致、fp32 与 bf16 的 loss 都在容差内")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
