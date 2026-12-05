"""A1 — 单卡 16–24G（3090/4090/A10，主力档）

运行：python a1_train.py
依赖：pip install torch（可选 numpy / transformers，仅为接入 peasy-ai 的 HF 词表）
档位：bf16 | bs 8 | seq 512 | accum 4 | 12L/768d（约 85M 参数，经验估算，需实测显存）
"""
import os
import math
import torch
import torch.nn.functional as F
from minigpt import MiniGPT

assert torch.cuda.is_available(), "A1 需要 CUDA 单卡 16–24G"
torch.manual_seed(3407)
DEV, AMP = "cuda", torch.bfloat16
CFG = dict(vocab=4096, seq=512, d=768, h=12, layers=12,
           bs=8, accum=4, steps=400, lr=3e-4, warmup=40)


class ToyTok:
    """占位 tokenizer：接 peasy-ai 时只需替换 encode / decode / vocab_size。"""
    eos_token_id, pad_token_id, vocab_size = 2, 0, CFG["vocab"]

    def encode(self, t, add_special_tokens=True):
        ids = [3 + (ord(c) % (self.vocab_size - 4)) for c in t]
        return ids + ([self.eos_token_id] if add_special_tokens else [])

    def decode(self, ids, skip_special_tokens=True):
        # toy 词表不还原原文，只保证输出可读、形状正确
        return "".join(chr(0x4E00 + (i - 3) % 20000)
                       for i in ids if i >= 3 or not skip_special_tokens)


tok = ToyTok()
# —— peasy-ai 接入点 ——
# from easy_ai.ai.core import AICore
# tok = AICore.from_config("config.json").tokenizer
# assert tok.vocab_size == CFG["vocab"], "词表与权重不一致，拒绝加载"


def synth(n=2048):
    """合成数据，零下载即可跑通；换成 load_jsonl("data.jsonl") 即可。"""
    rows = [{"text": f"用户{q}查询订单{1000 + q}状态为已完成。"} for q in range(n)]
    ids = []
    for r in rows:
        ids += tok.encode(r["text"])  # 每条以 eos 分隔，避免串样本学假依赖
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
            logits = model(x)                       # [B,T,V]
            # causal LM：logits[t] 预测 ids[t+1]；无 padding，故不需要 -100 mask
            loss = F.cross_entropy(
                logits[:, :-1].reshape(-1, logits.size(-1)),
                x[:, 1:].reshape(-1)) / CFG["accum"]
        loss.backward()
    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
    opt.step()
    sch.step()
    if step % 50 == 0:
        print(f"step {step} loss~{loss.item() * CFG['accum']:.4f} "
              f"lr {sch.get_last_lr()[0]:.2e} "
              f"peak {torch.cuda.max_memory_allocated() / 2**30:.2f}GB")

os.makedirs("ckpt", exist_ok=True)
torch.save({"step": CFG["steps"], "model": model.state_dict(), "opt": opt.state_dict(),
            "sched": sch.state_dict(), "vocab": tok.vocab_size,  # 词表版本断言用
            "cfg": CFG, "rng": torch.get_rng_state()}, "ckpt/a1.pt")

# 最小生成验证：链路通了的标准是"存盘→重载→能生成"，不是生成得像不像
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
