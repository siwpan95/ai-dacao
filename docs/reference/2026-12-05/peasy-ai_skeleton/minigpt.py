"""minigpt.py — A 版共用模型：纯 PyTorch 手写 MiniGPT（除 torch 外零依赖）。

放进 peasy-ai 时建议路径：src/easy_ai/nn/minigpt.py
逐层替换自研组件的入口：Block 里的 SDPA / RMSNorm / MLP。
"""
import torch
import torch.nn as nn
import torch.nn.functional as F


class RMSNorm(nn.Module):
    def __init__(self, d, eps=1e-6):
        super().__init__()
        self.w = nn.Parameter(torch.ones(d))
        self.eps = eps

    def forward(self, x):
        return x * torch.rsqrt(x.pow(2).mean(-1, keepdim=True) + self.eps) * self.w


class Block(nn.Module):
    """Pre-norm decoder-only block；换掉 SDPA 就是换自研 attention 的入口。"""
    def __init__(self, d, h):
        super().__init__()
        self.h, self.d = h, d
        self.n1, self.n2 = RMSNorm(d), RMSNorm(d)
        self.qkv = nn.Linear(d, 3 * d, bias=False)
        self.proj = nn.Linear(d, d, bias=False)
        self.mlp = nn.Sequential(nn.Linear(d, 4 * d), nn.GELU(), nn.Linear(4 * d, d))

    def forward(self, x):
        B, T, _ = x.shape
        h = self.n1(x)
        q, k, v = self.qkv(h).chunk(3, -1)
        q = q.view(B, T, self.h, -1).transpose(1, 2)
        k = k.view(B, T, self.h, -1).transpose(1, 2)
        v = v.view(B, T, self.h, -1).transpose(1, 2)
        y = F.scaled_dot_product_attention(q, k, v, is_causal=True)  # 可换成自研 attention
        y = y.transpose(1, 2).contiguous().view(B, T, self.d)
        x = x + self.proj(y)
        return x + self.mlp(self.n2(x))


class MiniGPT(nn.Module):
    """最小因果 LM：Embedding + 位置 Embedding + N×Block + tied lm_head。"""
    def __init__(self, vocab, seq=256, d=256, h=4, layers=4, tie=True):
        super().__init__()
        assert d % h == 0, "d 必须能被 h 整除"
        self.seq = seq
        self.embed = nn.Embedding(vocab, d)
        self.pos = nn.Embedding(seq, d)
        self.blocks = nn.ModuleList([Block(d, h) for _ in range(layers)])
        self.norm = RMSNorm(d)
        self.lm_head = nn.Linear(d, vocab, bias=False)
        if tie:
            self.lm_head.weight = self.embed.weight  # 权重绑定，与 HF tie 语义一致
        self.apply(self._init)

    @staticmethod
    def _init(m):
        if isinstance(m, (nn.Linear, nn.Embedding)):
            nn.init.normal_(m.weight, 0, 0.02)

    def forward(self, idx):
        t = torch.arange(idx.size(1), device=idx.device)
        x = self.embed(idx) + self.pos(t)
        for b in self.blocks:
            x = b(x)
        return self.lm_head(self.norm(x))
