"""A3 — CPU 或 Colab 免费 GPU（T4）

运行：python a3_train.py（Colab 选 T4 自动走 cuda；无 GPU 走 CPU fp32）
依赖：pip install torch
档位：字符级 2L/128d（约 0.5M 参数）| seq 128 | bs 16 | accum 2 | 200 步
定位：验链路，不是验效果。loss 下降 + 存盘 + 生成不报错即达标。
"""
import os
import math
import torch
import torch.nn.functional as F
from minigpt import MiniGPT

DEV = "cuda" if torch.cuda.is_available() else "cpu"
AMP = torch.bfloat16 if DEV == "cuda" else torch.float32  # CPU 用 fp32，别开 amp
CFG = dict(vocab=512, seq=128, d=128, h=4, layers=2,
           bs=16, accum=2, steps=200, lr=1e-3, warmup=20)
torch.set_num_threads(os.cpu_count() or 4)
torch.manual_seed(3407)


class CharTok:
    """字符级占位 tokenizer；接 peasy-ai 时整体替换即可。"""
    eos_token_id, pad_token_id, vocab_size = 1, 0, CFG["vocab"]

    def encode(self, t, add_special_tokens=True):
        return [2 + ord(c) % (self.vocab_size - 3) for c in t] + (
            [self.eos_token_id] if add_special_tokens else [])

    def decode(self, ids, skip_special_tokens=True):
        return "".join(chr(0x4E00 + (i - 2) % 20000) for i in ids if i >= 2)


tok = CharTok()
text = "用户查询订单状态。订单已完成。查询天气。今天晴天。退出对话。" * 400
ids = tok.encode(text)
n = len(ids) // CFG["seq"] * CFG["seq"]
x = torch.tensor(ids[:n], dtype=torch.long).view(-1, CFG["seq"])
model = MiniGPT(tok.vocab_size, CFG["seq"], CFG["d"], CFG["h"], CFG["layers"]).to(DEV)
print("参数量:", sum(p.numel() for p in model.parameters()))
opt = torch.optim.AdamW(model.parameters(), lr=CFG["lr"], weight_decay=0.1)
warm = CFG["warmup"]
sch = torch.optim.lr_scheduler.LambdaLR(
    opt, lambda s: (s + 1) / warm if s < warm else
    0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * (s - warm) / max(1, CFG["steps"] - warm))))

ptr = 0
mod = max(1, len(x) - CFG["bs"])
model.train()
for step in range(1, CFG["steps"] + 1):
    opt.zero_grad(set_to_none=True)
    for _ in range(CFG["accum"]):
        xb = x[ptr:ptr + CFG["bs"]].to(DEV)
        ptr = (ptr + CFG["bs"]) % mod
        with torch.autocast(DEV, dtype=AMP, enabled=AMP != torch.float32):
            lg = model(xb)
            loss = F.cross_entropy(
                lg[:, :-1].reshape(-1, lg.size(-1)),
                xb[:, 1:].reshape(-1)) / CFG["accum"]
        loss.backward()
    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
    opt.step()
    sch.step()
    if step % 20 == 0:
        print(f"step {step} loss~{loss.item() * CFG['accum']:.4f}")

os.makedirs("ckpt", exist_ok=True)
torch.save({"step": CFG["steps"], "model": model.state_dict(), "opt": opt.state_dict(),
            "sched": sch.state_dict(), "vocab": tok.vocab_size,
            "cfg": CFG, "rng": torch.get_rng_state()}, "ckpt/a3.pt")

model.eval()
with torch.no_grad():
    xb = torch.tensor([tok.encode("用户查询")], device=DEV)
    for _ in range(24):
        nxt = model(xb)[:, -1:].argmax(-1)
        if nxt.item() == tok.eos_token_id:
            break
        xb = torch.cat([xb, nxt], 1)
    print("生成:", tok.decode(xb[0].tolist()))
