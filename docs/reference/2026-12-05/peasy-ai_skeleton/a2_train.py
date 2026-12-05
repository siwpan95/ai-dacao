"""A2 — 单卡 8–16G（3060 12G / 4060 / T4）

运行：python a2_train.py            # 显存仍不够：USE_CKPT=1 python a2_train.py
依赖：pip install torch
档位：fp16 + GradScaler | bs 4 | seq 256 | accum 8 | 6L/384d（约 30M 参数）
与 A1 的唯一结构差异：精度、规模、梯度累积、可选 activation checkpointing。
"""
import os
import math
import torch
import torch.nn.functional as F
from minigpt import MiniGPT

assert torch.cuda.is_available(), "A2 需要 CUDA 单卡 8–16G"
torch.manual_seed(3407)
DEV, AMP = "cuda", torch.float16
USE_CKPT = os.environ.get("USE_CKPT", "0") == "1"  # 12G 卡放不下时开
CFG = dict(vocab=4096, seq=256, d=384, h=6, layers=6,
           bs=4, accum=8, steps=400, lr=3e-4, warmup=40)


class ToyTok:
    eos_token_id, pad_token_id, vocab_size = 2, 0, CFG["vocab"]

    def encode(self, t, add_special_tokens=True):
        ids = [3 + (ord(c) % (self.vocab_size - 4)) for c in t]
        return ids + ([self.eos_token_id] if add_special_tokens else [])

    def decode(self, ids, skip_special_tokens=True):
        return "".join(chr(0x4E00 + (i - 3) % 20000)
                       for i in ids if i >= 3 or not skip_special_tokens)


tok = ToyTok()
# from easy_ai.ai.core import AICore
# tok = AICore.from_config("config.json").tokenizer
# assert tok.vocab_size == CFG["vocab"]


def synth(n=2048):
    rows = [{"text": f"用户{q}查询订单{1000 + q}状态为已完成。"} for q in range(n)]
    ids = []
    for r in rows:
        ids += tok.encode(r["text"])
    n = len(ids) // CFG["seq"] * CFG["seq"]
    return torch.tensor(ids[:n], dtype=torch.long).view(-1, CFG["seq"])


data = synth()
data = data[torch.randperm(len(data))]
model = MiniGPT(tok.vocab_size, CFG["seq"], CFG["d"], CFG["h"], CFG["layers"]).to(DEV)
print("参数量:", sum(p.numel() for p in model.parameters()))
opt = torch.optim.AdamW(model.parameters(), lr=CFG["lr"], betas=(0.9, 0.95), weight_decay=0.1)
warm = CFG["warmup"]
sch = torch.optim.lr_scheduler.LambdaLR(
    opt, lambda s: (s + 1) / warm if s < warm else
    0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * (s - warm) / max(1, CFG["steps"] - warm))))
scaler = torch.amp.GradScaler("cuda")  # fp16 必须；bf16 不需要

ptr = 0


def batch():
    global ptr
    out = data[ptr:ptr + CFG["bs"]]
    ptr += CFG["bs"]
    if ptr + CFG["bs"] > len(data):
        ptr = 0
    return out.to(DEV)


model.train()
for step in range(1, CFG["steps"] + 1):
    opt.zero_grad(set_to_none=True)
    for _ in range(CFG["accum"]):
        x = batch()
        with torch.autocast("cuda", dtype=AMP):
            logits = (torch.utils.checkpoint.checkpoint(model, x, use_reentrant=False)
                      if USE_CKPT else model(x))
            loss = F.cross_entropy(
                logits[:, :-1].reshape(-1, logits.size(-1)),
                x[:, 1:].reshape(-1)) / CFG["accum"]
        scaler.scale(loss).backward()
    # fp16 硬规则：先 unscale_ 再裁剪，否则梯度被 scale 放大后裁剪阈值失真
    scaler.unscale_(opt)
    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
    scaler.step(opt)
    scaler.update()
    sch.step()
    if step % 50 == 0:
        print(f"step {step} loss~{loss.item() * CFG['accum']:.4f} "
              f"peak {torch.cuda.max_memory_allocated() / 2**30:.2f}GB")

os.makedirs("ckpt", exist_ok=True)
torch.save({"step": CFG["steps"], "model": model.state_dict(), "opt": opt.state_dict(),
            "sched": sch.state_dict(), "scaler": scaler.state_dict(),
            "vocab": tok.vocab_size, "cfg": CFG, "rng": torch.get_rng_state()},
           "ckpt/a2.pt")

model.eval()
with torch.no_grad():
    x = torch.tensor([tok.encode("用户1查询")], device=DEV)
    for _ in range(32):
        lg = model(x)[:, -1] / 0.8
        lg = lg.masked_fill(lg < lg.topk(40).values[:, -1:], -float("inf"))
        nxt = torch.multinomial(lg.softmax(-1), 1)
        if nxt.item() == tok.eos_token_id:
            break
        x = torch.cat([x, nxt], 1)
    print("生成:", tok.decode(x[0].tolist()))
