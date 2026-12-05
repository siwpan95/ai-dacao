#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从零训练一个小语言模型（GPT 结构），验证「语料 → token → 模型 → 中文输出」这条路。

    python tools/train_lm.py --epochs 3
    python tools/train_lm.py --n-layer 6 --n-embd 384 --epochs 5 --sample 5

**这不是「训出有用的 AI」**，是把链路打通：数据形状对、梯度能降、采样出中文。
规模差着数量级（2.24 M token vs Chinchilla 最优需要的 20 亿），详见
`docs/ABILITY-TRACK.md` 的环节盘点。

四个设计决定，都有依据：

1. **词表收缩到语料实际用到的 3,603 个**。Qwen2 全词表 151,643，直接做 embedding
   要 38.8 M 参数（n_embd=256），比整个 transformer 还大；而语料只用到 2.4%。
   收缩后 embedding 0.9 M，省下的参数全给层数。
2. **weight tying**（lm_head 复用 embedding 矩阵）：小模型上省 1.4 M 参数，
   且对中文这种 vocabulary 大的场景通常更好。
3. **pre-LN + 残差缩放**：小模型上比 post-LN 稳，不用调 warmup 也能收敛。
4. **段间 eos 参与 loss**：让模型学「段落结束」，采样时才会停；否则会一直续写。
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys
import time

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))


class Block(nn.Module):
    """pre-LN 的 transformer 块：LayerNorm → 注意力 → 残差 → LayerNorm → MLP → 残差。"""

    def __init__(self, n_embd: int, n_head: int, dropout: float = 0.0) -> None:
        super().__init__()
        self.n_head = n_head
        self.ln1 = nn.LayerNorm(n_embd)
        self.attn = nn.Linear(n_embd, 3 * n_embd)
        self.proj = nn.Linear(n_embd, n_embd)
        self.ln2 = nn.LayerNorm(n_embd)
        self.mlp = nn.Sequential(
            nn.Linear(n_embd, 4 * n_embd),
            nn.GELU(),
            nn.Linear(4 * n_embd, n_embd),
        )
        self.dropout = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        batch, steps, channels = x.shape
        head_dim = channels // self.n_head
        q, k, v = self.attn(self.ln1(x)).split(channels, dim=2)
        shape = (batch, steps, self.n_head, head_dim)
        q, k, v = (t.view(shape).transpose(1, 2) for t in (q, k, v))
        # is_causal=True：只让每个位置看见自己和左边，位置预测位置之后没有信息泄漏
        attended = F.scaled_dot_product_attention(q, k, v, is_causal=True)
        attended = attended.transpose(1, 2).reshape(batch, steps, channels)
        x = x + self.dropout(self.proj(attended))
        return x + self.dropout(self.mlp(self.ln2(x)))


class GPT(nn.Module):
    def __init__(self, vocab: int, n_layer: int, n_head: int, n_embd: int,
                 ctx: int, dropout: float = 0.0) -> None:
        super().__init__()
        self.ctx = ctx
        self.tok_emb = nn.Embedding(vocab, n_embd)
        self.pos_emb = nn.Embedding(ctx, n_embd)
        self.blocks = nn.ModuleList(Block(n_embd, n_head, dropout) for _ in range(n_layer))
        self.ln_f = nn.LayerNorm(n_embd)
        self.head = nn.Linear(n_embd, vocab, bias=False)
        # weight tying：输出层与输入 embedding 共用矩阵（小模型省 1.4 M 参数）
        self.head.weight = self.tok_emb.weight
        self.apply(self._init)

    @staticmethod
    def _init(module: nn.Module) -> None:
        if isinstance(module, nn.Linear):
            nn.init.normal_(module.weight, mean=0.0, std=0.02)
            if module.bias is not None:
                nn.init.zeros_(module.bias)
        elif isinstance(module, nn.Embedding):
            nn.init.normal_(module.weight, mean=0.0, std=0.02)

    def forward(self, idx: torch.Tensor, targets: torch.Tensor | None = None):
        batch, steps = idx.shape
        position = torch.arange(steps, device=idx.device)
        x = self.tok_emb(idx) + self.pos_emb(position)
        for block in self.blocks:
            x = block(x)
        logits = self.head(self.ln_f(x))
        if targets is None:
            return logits, None
        return logits, F.cross_entropy(logits.view(-1, logits.size(-1)), targets.reshape(-1))

    @torch.no_grad()
    def sample(self, idx: torch.Tensor, steps: int, temperature: float = 0.9,
               top_k: int = 40, eos: int | None = None) -> torch.Tensor:
        for _ in range(steps):
            window = idx[:, -self.ctx:]
            logits, _ = self(window)
            logits = logits[:, -1, :] / max(temperature, 1e-5)
            if top_k:
                values, _ = torch.topk(logits, min(top_k, logits.size(-1)))
                logits[logits < values[:, [-1]]] = -float("inf")
            probs = F.softmax(logits, dim=-1)
            nxt = torch.multinomial(probs, num_samples=1)
            idx = torch.cat((idx, nxt), dim=1)
            if eos is not None and int(nxt[0, 0]) == eos:
                break
        return idx


def batch_of(array: np.ndarray, batch: int, ctx: int, device: str):
    ix = np.random.randint(0, len(array) - ctx - 1, size=batch)
    x = np.stack([array[i:i + ctx] for i in ix]).astype(np.int64)
    y = np.stack([array[i + 1:i + 1 + ctx] for i in ix]).astype(np.int64)
    return torch.from_numpy(x).to(device), torch.from_numpy(y).to(device)


@torch.no_grad()
def evaluate(model: GPT, array: np.ndarray, batch: int, ctx: int, device: str,
             rounds: int = 40) -> float:
    model.eval()
    total = 0.0
    for _ in range(rounds):
        x, y = batch_of(array, batch, ctx, device)
        _, loss = model(x, y)
        total += float(loss)
    model.train()
    return total / rounds


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", default=str(ROOT / "output" / "lm" / "corpus.npy"))
    parser.add_argument("--out", default=str(ROOT / "output" / "lm"))
    parser.add_argument("--n-layer", type=int, default=6)
    parser.add_argument("--n-head", type=int, default=6)
    parser.add_argument("--n-embd", type=int, default=384)
    parser.add_argument("--ctx", type=int, default=256)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--epochs", type=float, default=3.0)
    parser.add_argument("--lr", type=float, default=3e-3)
    parser.add_argument("--warmup", type=int, default=120)
    parser.add_argument("--dropout", type=float, default=0.1)
    parser.add_argument("--sample", type=int, default=3, help="训练后采样几条")
    parser.add_argument("--seed", type=int, default=1337)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--resume", default="", help="从 checkpoint 续训（恢复权重+优化器+rng）")
    parser.add_argument("--probe", action="store_true",
                        help="只算一次固定 batch 的 loss 后退出（用于验证续训是否跳变）")
    args = parser.parse_args()

    torch.manual_seed(args.seed)
    np.random.seed(args.seed)

    corpus_path = pathlib.Path(args.corpus)
    if not corpus_path.is_file():
        print(f"语料不存在：{corpus_path}\n先跑 python tools/build_lm_corpus.py", file=sys.stderr)
        return 2
    raw = np.load(corpus_path)
    meta = json.loads((corpus_path.parent / "meta.json").read_text(encoding="utf-8"))

    # 词表收缩：原 id → 连续新 id。3603 个唯一 token 用满 151643 的 id 空间是浪费
    unique = np.unique(raw)
    remap = {int(old): new for new, old in enumerate(unique)}
    new_to_old = {new: int(old) for old, new in remap.items()}
    data = np.array([remap[int(t)] for t in raw], dtype=np.int32)
    vocab = len(unique)
    print(f"语料 {len(data):,} token   唯一 {vocab:,}   收缩后 id 空间 {vocab:,}")

    split = int(len(data) * 0.95)
    train_data, val_data = data[:split], data[split:]

    # probe 模式的 batch 必须**固定**：用 val_data 的第一段，不取随机索引。
    # 否则「续训前后 loss 对比」比的是两组不同样本，什么结论都得不出来。
    if args.probe:
        if not args.resume:
            print("--probe 必须配合 --resume 使用", file=sys.stderr)
            return 2
        payload = torch.load(args.resume, map_location="cpu", weights_only=False)
        if payload["config"]["vocab"] != vocab:
            print(f"词表规模不一致：checkpoint {payload['config']['vocab']} / 当前 {vocab}",
                  file=sys.stderr)
            return 2
        model = GPT(vocab, payload["config"]["n_layer"], payload["config"]["n_head"],
                    payload["config"]["n_embd"], payload["config"]["ctx"],
                    payload["config"].get("dropout", 0.1)).to(args.device)
        model.load_state_dict(payload["state_dict"])
        model.eval()
        span = args.batch * args.ctx
        x = torch.tensor(val_data[:span].reshape(args.batch, args.ctx), dtype=torch.long)
        y = torch.tensor(val_data[1:span + 1].reshape(args.batch, args.ctx), dtype=torch.long)
        import torch.nn.functional as F

        with torch.no_grad():
            logits = model(x)[0].view(-1, vocab)
            loss = F.cross_entropy(logits, y.view(-1))
        print(f"probe loss {loss.item():.4f}")
        return 0

    model = GPT(vocab, args.n_layer, args.n_head, args.n_embd, args.ctx, args.dropout).to(args.device)
    params = sum(p.numel() for p in model.parameters())
    print(f"模型 {args.n_layer} 层 / {args.n_embd} 维 / {args.n_head} 头 / ctx {args.ctx}   "
          f"参数 {params/1e6:.2f} M")

    decay, no_decay = [], []
    for name, param in model.named_parameters():
        (no_decay if param.ndim < 2 else decay).append(param)
    optimizer = torch.optim.AdamW(
        [{"params": decay, "weight_decay": 0.1}, {"params": no_decay, "weight_decay": 0.0}],
        lr=args.lr, betas=(0.9, 0.95))

    start_step = 0
    if args.resume:
        payload = torch.load(args.resume, map_location="cpu", weights_only=False)
        # 词表规模是硬断言：vocab 不一致时 state_dict 形状就不匹配，
        # 但形状恰好一致而 id 语义变了的情况更危险 —— 那会静默训出乱码模型。
        if payload["config"]["vocab"] != vocab:
            print(f"词表规模不一致：checkpoint {payload['config']['vocab']} / 当前 {vocab}\n"
                  f"词表变了就必须重训（见 docs/PRIORITY-2026-12-05.md）", file=sys.stderr)
            return 2
        model.load_state_dict(payload["state_dict"])
        if "optimizer" in payload:
            optimizer.load_state_dict(payload["optimizer"])
        else:
            # 旧 checkpoint 没存优化器：能续但会有 loss 跳变（动量为零重新累积）。
            # 明说而不是假装无缝。
            print("警告：该 checkpoint 未存 optimizer 状态，续训前若干步 loss 会跳变",
                  file=sys.stderr)
        state = payload.get("rng_state") or {}
        if "torch" in state:
            torch.set_rng_state(state["torch"])
        if "numpy" in state:
            np.random.set_state(state["numpy"])
        if "python" in state:
            import random as _random

            _random.setstate(state["python"])
        start_step = int(payload.get("step", 0))
        print(f"从 {args.resume} 续训：step {start_step}，"
              f"optimizer {'已恢复' if 'optimizer' in payload else '缺失'}，"
              f"rng {'已恢复' if state else '缺失'}")

    steps_per_epoch = max(1, len(train_data) // (args.batch * args.ctx))
    total_steps = int(steps_per_epoch * args.epochs)
    print(f"{steps_per_epoch} step/epoch，共 {total_steps} step")

    def lr_at(step: int) -> float:
        if step < args.warmup:
            return args.lr * (step + 1) / args.warmup
        progress = (step - args.warmup) / max(1, total_steps - args.warmup)
        return args.lr * (0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * min(progress, 1.0))))

    started = time.time()
    model.train()
    # 按总步数循环，不按 epoch：--epochs 0.3 时 range(int(0.3)) 是 range(0)，
    # 一次都不训却照常保存 checkpoint 并采样 —— 实测踩过，采样出来全是随机字。
    for step in range(total_steps):
        for group in optimizer.param_groups:
            group["lr"] = lr_at(step)
        x, y = batch_of(train_data, args.batch, args.ctx, args.device)
        _, loss = model(x, y)
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        if step % 50 == 0:
            print(f"  step {step:>5}/{total_steps}  loss {float(loss.detach()):.3f}  "
                  f"lr {lr_at(step):.2e}  {time.time()-started:.0f}s")
        if (step + 1) % steps_per_epoch == 0 or step + 1 == total_steps:
            val = evaluate(model, val_data, args.batch, args.ctx, args.device)
            model.train()
            # ln(V) 是「完全瞎猜」的交叉熵：均匀分布在 V 个 token 上。
            # 只看 loss 3.2 不知道好坏，看它相对 ln(V) 降了多少才知道学到没有。
            # P0 判据：降到 ln(V) 的一半以下。
            baseline = math.log(vocab)
            ratio = val / baseline
            mark = "达标" if ratio <= 0.5 else "未达"
            print(f"epoch {step // steps_per_epoch + 1} 结束  val loss {val:.3f}  "
                  f"perplexity {math.exp(val):.1f}  "
                  f"ln(V) {baseline:.2f}  降到 {ratio:.1%}（P0 ≤50% {mark}）")

    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    checkpoint = out / f"gpt-{args.n_layer}L{args.n_embd}D.pt"
    torch.save({
        "state_dict": model.state_dict(),
        "config": {"vocab": vocab, "n_layer": args.n_layer, "n_head": args.n_head,
                   "n_embd": args.n_embd, "ctx": args.ctx},
        "new_to_old": new_to_old,
        "vocab_path": meta.get("vocab_path", ""),
        "vocab_sha256": meta.get("vocab_sha256", ""),
        "tokens": int(len(data)),
        "params": params,
        # 续训三件套：没有它们，「续训」就只是「用旧权重重新开始」，
        # 动量从零累积会让头几步 loss 明显跳变（骨架 P3 的验收点）。
        "optimizer": optimizer.state_dict(),
        "rng_state": {
            "torch": torch.get_rng_state(),
            "numpy": np.random.get_state(),
            "python": __import__("random").getstate(),
        },
        "step": start_step + total_steps,
    }, checkpoint)
    print(f"checkpoint → {checkpoint}")
    if str(args.device).startswith("cuda"):
        # 显存峰值是「这一档能不能跑」的唯一硬数据；参数量的估算经常差一倍
        peak = torch.cuda.max_memory_allocated() / 1024**3
        total = torch.cuda.get_device_properties(0).total_memory / 1024**3
        print(f"显存峰值 {peak:.2f} GB / 总 {total:.1f} GB（{peak / total:.0%}）")
    baseline = math.log(vocab)
    final = evaluate(model, val_data, args.batch, args.ctx, args.device)
    print(f"最终 val loss {final:.3f}  ln(V) {baseline:.2f}  "
          f"占比 {final / baseline:.1%}（P0 判据 ≤50% "
          f"{'通过' if final / baseline <= 0.5 else '未通过'}）")

    if args.sample:
        from paixu.textgen.tokenizer import Tokenizer

        tokenizer = Tokenizer(meta["vocab_path"])
        # eos 只在章末出现（262 个 / 1.8M token），模型几乎不会主动输出，
        # 采样靠长度截断；留着 eos 判断反而可能提前停
        print(f"\n采样 {args.sample} 条（temperature 0.9 / top_k 40）：")
        for index in range(args.sample):
            start = int(train_data[np.random.randint(0, 2000)])
            idx = torch.tensor([[start]], device=args.device)
            produced = model.sample(idx, 120, 0.9, 40, None)
            ids = [new_to_old[int(t)] for t in produced[0].tolist() if int(t) in new_to_old]
            print(f"  [{index+1}] {tokenizer.decode(ids).strip()[:160]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
