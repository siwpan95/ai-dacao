"""SFT 有效性对拍：同一 prompt 比较 base 与 LoRA 微调后输出（2026-12-06）。

不刷榜、不自评分数，只把两侧原始输出并排放出来，供人判断「是否真的学会了任务格式」。
判据（报告口径）：SFT 应显著改变输出分布；若两侧几乎相同，说明微调无效。

    python tools/compare_sft.py --adapter <checkpoint-213 路径>
"""
from __future__ import annotations

import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CASES = [
    ("continue", "续写下面这段小说的下一句，保持人称、语气与画面感，只输出续写的句子。\n\n"
                 "宁采臣，浙人。性慷爽，廉隅自重。每对人言：“生平无二色。”适赴金华，至北郭，解装兰若。"),
    ("revise", "下面这段文字被打乱并丢失了标点，请还原成通顺的一段话，只输出还原后的正文。\n\n"
               "覆水接到一个稍具挑战性的任务：获取黑风寨山贼的“巡逻路线图”"),
    ("classify", "判断下面这段文字是否为可用的中文小说正文（good 或 bad），只输出标签。\n\n"
                 "话说刚转正的新人为什么还坐在电梯口那四十秒——对着三页需求改了八版，结果产品经理又加了两个字。"),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", required=True)
    ap.add_argument("--model-dir", default=r"G:\repos\_models\modelscope\Qwen__Qwen3-4B-Instruct-2507")
    ap.add_argument("--max-new-tokens", type=int, default=64)
    args = ap.parse_args()

    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from peft import PeftModel

    tok = AutoTokenizer.from_pretrained(args.model_dir, trust_remote_code=True)
    base = AutoModelForCausalLM.from_pretrained(
        args.model_dir, torch_dtype=torch.float16, device_map="cuda:0", trust_remote_code=True)

    def run(model, prompt: str) -> str:
        msgs = [{"role": "system", "content": "你是中文小说写作助手，回答简洁、只给要求的内容。"},
                {"role": "user", "content": prompt}]
        text = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        ids = tok(text, return_tensors="pt").to(model.device)
        with torch.no_grad():
            out = model.generate(**ids, max_new_tokens=args.max_new_tokens,
                                 do_sample=False, temperature=1.0,
                                 pad_token_id=tok.pad_token_id or tok.eos_token_id)
        return tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True).strip()

    rows = []
    for name, prompt in CASES:
        base_out = run(base, prompt)
        rows.append({"task": name, "prompt_tail": prompt[-40:], "base": base_out})
        print(f"[{name}] base: {base_out[:80]}")

    tuned = PeftModel.from_pretrained(base, args.adapter)
    tuned.eval()
    for row, (name, prompt) in zip(rows, CASES):
        row["sft"] = run(tuned, prompt)
        print(f"[{name}] sft : {row['sft'][:80]}")

    out = ROOT / "output" / "eval" / "sft_compare.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    changed = sum(1 for r in rows if r["base"] != r["sft"])
    print(f"\n输出有变化: {changed}/{len(rows)} → {out}")
    return 0 if changed else 1


if __name__ == "__main__":
    sys.exit(main())
