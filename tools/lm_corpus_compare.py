"""对比 build_lm_corpus 的旧切分（逐行）与新切分（Document）差多少。

语料一变，训过的模型就对不上了。所以切换前必须先量。
"""
import pathlib
import re
import sys

ROOT = pathlib.Path("G:/repos/ai-dacao")
sys.path.insert(0, str(ROOT / "packages" / "paixu"))
sys.path.insert(0, str(ROOT / "tools"))

from paixu.textgen.tokenizer import get_tokenizer  # noqa: E402
from paixu.textpipe import build_document  # noqa: E402
from textfilters import is_narrative_line, is_narrative_name  # noqa: E402

VOCAB = ROOT / "output" / "tokenizer" / "qwen2-1.5b-tokenizer.json"
EOS = 151643


def files():
    return [p for p in sorted((ROOT / "packages" / "write").rglob("*.md"))
            if "正文" in p.parts and is_narrative_name(p)]


def old_stream(tokenizer):
    stream, blocks = [], 0
    for path in files():
        text = path.read_text("utf-8-sig", errors="ignore")
        ids_this = []
        for block in re.split(r"\n\s*\n", text):
            parts = []
            for line in block.splitlines():
                if is_narrative_line(line):
                    parts.append(line.strip())
            if not parts:
                continue
            body = ("".join(parts)
                    if all(p.endswith(("。", "！", "？", "」", "”")) for p in parts)
                    else "，".join(parts))
            block_ids = tokenizer.encode(body)
            if not block_ids:
                continue
            blocks += 1
            ids_this.extend(block_ids)
        if ids_this:
            ids_this.append(EOS)
            stream.extend(ids_this)
    return stream, blocks


def new_stream(tokenizer):
    stream, blocks = [], 0
    for path in files():
        text = path.read_text("utf-8-sig", errors="ignore")
        document = build_document(text, line_filter=is_narrative_line)
        ids_this = []
        for block in document.blocks:
            body = block.text
            block_ids = tokenizer.encode(body)
            if not block_ids:
                continue
            blocks += 1
            ids_this.extend(block_ids)
        if ids_this:
            ids_this.append(EOS)
            stream.extend(ids_this)
    return stream, blocks


def main():
    if not VOCAB.is_file():
        print("词表不存在", file=sys.stderr)
        return 2
    tokenizer = get_tokenizer(str(VOCAB))
    old, old_blocks = old_stream(tokenizer)
    new, new_blocks = new_stream(tokenizer)
    print(f"{'':<10}{'token':>12}{'块':>8}")
    print(f"{'旧（逐行）':<10}{len(old):>12,}{old_blocks:>8,}")
    print(f"{'新（Document）':<10}{len(new):>12,}{new_blocks:>8,}")
    diff = len(new) - len(old)
    print(f"{'差':<10}{diff:>12,}  ({diff / max(len(old), 1) * 100:+.2f}%)")
    same = sum(1 for a, b in zip(old, new) if a == b)
    print(f"前 {min(len(old), len(new)):,} 个 id 中相同位置相同的有 {same:,} "
          f"（{same / max(min(len(old), len(new)), 1) * 100:.1f}%）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
