#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从训练好的 checkpoint 采样，不重训。

    python tools/sample_lm.py                              # 随机起头 5 条
    python tools/sample_lm.py --prompt "他推开门" --count 3
    python tools/sample_lm.py --checkpoint output/lm/gpt-4L256D.pt --tokens 200

为什么单独一个脚本：采样原本写在训练脚本尾部，结果训练跑了 10 分钟、
在最后一步因为词表缺 added_tokens 崩掉，模型白训。**贵的那一步和便宜的那一步要分开。**
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

import numpy as np
import torch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

from train_lm import GPT  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", default=str(ROOT / "output" / "lm" / "gpt-4L256D.pt"))
    parser.add_argument("--corpus", default=str(ROOT / "output" / "lm" / "corpus.npy"))
    parser.add_argument("--prompt", default="", help="给开头几个字；空则随机起头")
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--tokens", type=int, default=120)
    parser.add_argument("--temperature", type=float, default=0.9)
    parser.add_argument("--top-k", type=int, default=40)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    path = pathlib.Path(args.checkpoint)
    if not path.is_file():
        print(f"checkpoint 不存在：{path}\n先跑 python tools/train_lm.py", file=sys.stderr)
        return 2
    payload = torch.load(path, map_location="cpu", weights_only=False)
    config = payload["config"]

    # 词表版本断言：checkpoint 里存了 vocab_sha256，与当前词表不一致就拒绝加载。
    # 不做这一步的话，词表一改（哪怕只多一个 token），id 到字符的映射就整体错位，
    # 而模型照常输出 —— 采样出来的全是乱码，但不会报任何错。
    saved_sha = payload.get("vocab_sha256") or ""
    vocab_path = payload.get("vocab_path") or ""
    if saved_sha and vocab_path:
        import hashlib

        current = pathlib.Path(vocab_path)
        if current.is_file():
            digest = hashlib.sha256(current.read_bytes()).hexdigest()
            if digest != saved_sha:
                print(f"词表与 checkpoint 不一致，拒绝加载：\n"
                      f"  checkpoint 记录 {saved_sha[:16]}…\n"
                      f"  当前词表     {digest[:16]}…（{current}）\n"
                      f"词表变了就必须重训，否则 id→字符 映射整体错位。",
                      file=sys.stderr)
                return 2
    new_to_old = payload["new_to_old"]
    old_to_new = {int(old): int(new) for new, old in new_to_old.items()}

    model = GPT(config["vocab"], config["n_layer"], config["n_head"],
                config["n_embd"], config["ctx"])
    model.load_state_dict(payload["state_dict"])
    model.eval()

    from paixu.textgen.tokenizer import Tokenizer

    vocab_path = payload.get("vocab_path")
    if not vocab_path or not pathlib.Path(vocab_path).is_file():
        print(f"词表不可用：{vocab_path}", file=sys.stderr)
        return 2
    tokenizer = Tokenizer(vocab_path)

    seed_ids = [int(old_to_new[int(t)]) for t in tokenizer.encode(args.prompt)
                if int(t) in old_to_new] if args.prompt else []
    corpus = np.load(args.corpus) if not seed_ids and pathlib.Path(args.corpus).is_file() else None

    # eos 的「新 id」：从 meta.json 拿原始 id 再映射
    eos_new = None
    meta_path = pathlib.Path(args.corpus).parent / "meta.json"
    if meta_path.is_file():
        eos_old = json.loads(meta_path.read_text(encoding="utf-8")).get("eos")
        eos_new = old_to_new.get(int(eos_old)) if eos_old is not None else None

    results = []
    for index in range(args.count):
        torch.manual_seed(args.seed + index)
        if seed_ids:
            start = seed_ids
        elif corpus is not None:
            # 从语料里随机取一个位置起头：比从空开始更像「接着写」。
            # 注意 corpus 存的是**原始** token id，必须映射到收缩后的 id 空间，
            # 否则 embedding 直接 IndexError（实测踩过）。
            begin = int(np.random.randint(0, len(corpus) - 6))
            start = [int(old_to_new[int(t)]) for t in corpus[begin:begin + 6]
                     if int(t) in old_to_new] or [0]
        else:
            start = [0]
        idx = torch.tensor([start])
        produced = model.sample(idx, args.tokens, args.temperature, args.top_k, eos_new)
        ids = [new_to_old[int(t)] for t in produced[0].tolist() if int(t) in new_to_old]
        text = tokenizer.decode(ids).strip()
        results.append({"seed_ids": start, "text": text[:300]})

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=1))
    else:
        print(f"checkpoint {path.name}  {config['n_layer']}L{config['n_embd']}D  "
              f"参数 {payload.get('params', 0)/1e6:.2f}M  temperature {args.temperature}  top_k {args.top_k}")
        for index, item in enumerate(results, 1):
            print(f"\n[{index}] {item['text']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
