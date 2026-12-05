"""B1 — 单卡 16–24G：7B bf16 LoRA（对照基线）

运行：python b1_train.py
续训：RESUME=out_b1/checkpoint-100 python b1_train.py
显存经验值约 16–24GB，随 seq/bs 可差 2 倍以上，必须先 bs=1 探底再上调。
"""
from b_common import run

if __name__ == "__main__":
    run(base="Qwen/Qwen2.5-7B-Instruct", out="out_b1",
        bs=4, acc=4, seq=1024, epochs=3)
