"""同数据对比 MLP 与线性 softmax（质量标签 600 条）。"""
from __future__ import annotations

import os
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

from easy_ai.ai.linear import LinearTextClassifier
from easy_ai.ai.neural import NeuralIntentClassifier
from paixu.textgen.tokenizer import get_tokenizer


def degrade(text: str) -> str:
    parts = [p for p in re.split(r"(?<=[。！？])", text) if p.strip()]
    random.Random(len(text)).shuffle(parts)
    merged = "".join(parts).replace("，", "").replace("。", "，")
    return (merged + merged[-12:])[:160]


def lines(path: Path):
    result = []
    for raw in path.read_text("utf-8-sig", errors="ignore").splitlines():
        for sentence in re.split(r"(?<=[。！？])", raw.strip()):
            sentence = sentence.strip()
            if 20 <= len(sentence) <= 120 and not sentence.startswith(("#", "|", "**")):
                result.append(sentence)
    return result


def main() -> int:
    tokens = os.environ.get("AI_DACAO_TOKENIZER")
    if not tokens or not Path(tokens).is_file():
        print("需要 tokenizer：设 AI_DACAO_TOKENIZER 指向 GGUF 导出的 tokenizer JSON", file=sys.stderr)
        return 2
    tokenizer = get_tokenizer(tokens)
    human = []
    for path in (ROOT / "packages" / "write").rglob("*.md"):
        if "正文" in path.parts:
            human.extend(lines(path))
    random.Random(0).shuffle(human)
    human = human[:300]
    rows = [(text, "good") for text in human] + [(degrade(text), "bad") for text in human]
    random.Random(2).shuffle(rows)
    cut = int(len(rows) * 0.8)
    train, test = rows[:cut], rows[cut:]
    for name, model in (
        ("mlp:token", NeuralIntentClassifier(2, ["good", "bad"], feature_mode="token", tokenizer=tokenizer)),
        ("mlp:hybrid", NeuralIntentClassifier(2, ["good", "bad"], feature_mode="hybrid", tokenizer=tokenizer)),
        ("linear:token", LinearTextClassifier(feature_mode="token", tokenizer=tokenizer)),
        ("linear:hybrid", LinearTextClassifier(feature_mode="hybrid", tokenizer=tokenizer)),
    ):
        if name.startswith("mlp"):
            model.train([t for t, _ in train], [y for _, y in train], epochs=60, verbose=False)
        else:
            model.fit([t for t, _ in train], [y for _, y in train])
        accuracy = sum(model.classify(t)[0] == y for t, y in test) / len(test)
        print(f"{name}: {accuracy:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
