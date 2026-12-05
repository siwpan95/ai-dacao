"""B2 — 单卡 8–16G

默认：1.5B bf16 LoRA（12G 卡稳妥）→ python b2_train.py
8G 卡跑 7B：QLoRA 4bit → QLORA=1 BS=1 ACC=16 python b2_train.py
"""
import os
from b_common import run

if __name__ == "__main__":
    qlora = os.environ.get("QLORA", "0") == "1"
    base = os.environ.get(
        "BASE_MODEL",
        "Qwen/Qwen2.5-7B-Instruct" if qlora else "Qwen/Qwen2.5-1.5B-Instruct")
    run(base=base, out="out_b2",
        bs=int(os.environ.get("BS", "1" if qlora else "2")),
        acc=int(os.environ.get("ACC", "16" if qlora else "8")),
        seq=int(os.environ.get("SEQ", "512")),
        epochs=2, load4bit=qlora)
