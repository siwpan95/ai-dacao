"""A4 — 多卡 / 服务器（DDP 为主，附 FSDP2 切换注释）

运行：torchrun --standalone --nproc_per_node=4 a4_train.py
依赖：pip install torch
档位：bf16 | bs 4/卡 | seq 1024 | accum 4 | 24L/1024d（约 300M+，按卡显存实测）
分界：模型+优化器状态放得进单卡用 DDP；放不下才换 FSDP2（见 wrap 内注释）。
"""
import os
import math
import contextlib
import torch
import torch.distributed as dist
import torch.nn.functional as F
from torch.nn.parallel import DistributedDataParallel as DDP
from minigpt import MiniGPT

local_rank = int(os.environ.get("LOCAL_RANK", 0))
dist.init_process_group("nccl")
rank = dist.get_rank()
dev = f"cuda:{local_rank}"
torch.cuda.set_device(dev)
torch.manual_seed(3407)  # 各 rank 同 seed，保证数据切片一致
CFG = dict(vocab=8192, seq=1024, d=1024, h=16, layers=24,
           bs=4, accum=4, steps=1000, lr=3e-4)


class ToyTok:
    eos_token_id, pad_token_id, vocab_size = 2, 0, CFG["vocab"]

    def encode(self, t, add_special_tokens=True):
        return [3 + ord(c) % (self.vocab_size - 4) for c in t] + (
            [self.eos_token_id] if add_special_tokens else [])

    def decode(self, ids, skip_special_tokens=True):
        return "".join(chr(0x4E00 + (i - 3) % 20000) for i in ids if i >= 3)


tok = ToyTok()
ids = tok.encode("用户查询订单状态。订单已完成。" * 20000)
n = len(ids) // CFG["seq"] * CFG["seq"]
x = torch.tensor(ids[:n], dtype=torch.long).view(-1, CFG["seq"])


def wrap(m):
    return DDP(m, device_ids=[local_rank])  # 每卡持有完整权重，梯度 all-reduce
    # FSDP2 替代（模型单卡放不下时）：
    # from torch.distributed.fsdp import fully_shard, MixedPrecisionPolicy
    # mp = MixedPrecisionPolicy(param_dtype=torch.bfloat16, reduce_dtype=torch.float32)
    # for b in m.blocks: fully_shard(b, mp_policy=mp)
    # fully_shard(m, mp_policy=mp)
    # return m


model = wrap(MiniGPT(tok.vocab_size, CFG["seq"], CFG["d"], CFG["h"], CFG["layers"]).to(dev))
opt = torch.optim.AdamW(model.parameters(), lr=CFG["lr"], betas=(0.9, 0.95))
sch = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / 50))
ptr, mod = 0, max(1, len(x) - CFG["bs"])
model.train()
for step in range(1, CFG["steps"] + 1):
    opt.zero_grad(set_to_none=True)
    for i in range(CFG["accum"]):
        xb = x[ptr:ptr + CFG["bs"]].to(dev)
        ptr = (ptr + CFG["bs"]) % mod
        # 非最后一次 micro-batch 不做 all-reduce，省通信
        sync = model.no_sync() if i < CFG["accum"] - 1 else contextlib.nullcontext()
        with sync, torch.autocast("cuda", dtype=torch.bfloat16):
            lg = model(xb)
            loss = F.cross_entropy(
                lg[:, :-1].reshape(-1, lg.size(-1)),
                xb[:, 1:].reshape(-1)) / CFG["accum"]
        loss.backward()
    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
    opt.step()
    sch.step()
    if step % 50 == 0 and rank == 0:
        print(f"step {step} loss~{loss.item() * CFG['accum']:.4f} "
              f"peak {torch.cuda.max_memory_allocated() / 2**30:.2f}GB")

if rank == 0:
    os.makedirs("ckpt", exist_ok=True)
    # DDP 存 rank0 的 state_dict 即可；FSDP 要用 sharded state_dict
    torch.save({"step": CFG["steps"], "model": model.module.state_dict(),
                "opt": opt.state_dict(), "vocab": tok.vocab_size, "cfg": CFG},
               "ckpt/a4.pt")
dist.barrier()
if rank == 0:  # 最小生成验证（单卡加载）
    m = MiniGPT(tok.vocab_size, CFG["seq"], CFG["d"], CFG["h"], CFG["layers"]).to(dev)
    c = torch.load("ckpt/a4.pt", map_location="cpu", weights_only=False)
    assert c["vocab"] == tok.vocab_size, "词表已变更，拒绝加载"
    m.load_state_dict(c["model"])
    m.eval()
    xb = torch.tensor([tok.encode("用户查询")], device=dev)
    with torch.no_grad():
        for _ in range(24):
            nxt = m(xb)[:, -1:].argmax(-1)
            if nxt.item() == tok.eos_token_id:
                break
            xb = torch.cat([xb, nxt], 1)
    print("生成:", tok.decode(xb[0].tolist()))
dist.destroy_process_group()
