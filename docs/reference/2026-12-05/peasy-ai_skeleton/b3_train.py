"""B3 — CPU 或 Colab 免费 T4：0.5B smoke

运行：python b3_train.py
无 GPU 时自动只跑 2 步（fp32，验证链路，不验证效果）；T4 上跑 1 epoch fp16。
"""
import torch
from b_common import run

if __name__ == "__main__":
    cuda = torch.cuda.is_available()
    run(base="Qwen/Qwen2.5-0.5B-Instruct", out="out_b3",
        bs=1, acc=8 if cuda else 2, seq=256, epochs=1,
        max_steps=-1 if cuda else 2, cpu_smoke=not cuda)
