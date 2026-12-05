"""B4 — 多卡 / 服务器：7B LoRA，accelerate 自动起多进程

运行：accelerate launch --multi_gpu --num_processes 4 --mixed_precision bf16 b4_train.py
注意：全参 7B 混合精度仅模型状态就约 112GB 以上，个人 4×24G 不够，一律走 LoRA；
      确需全参请换 ≤1B 底座，或 FSDP/ZeRO-3 + CPU offload（本骨架不覆盖）。
"""
import os
from b_common import run

if __name__ == "__main__":
    run(base=os.environ.get("BASE_MODEL", "Qwen/Qwen2.5-7B-Instruct"),
        out="out_b4", bs=4, acc=4, seq=1024, epochs=3)
