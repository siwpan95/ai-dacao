from pathlib import Path

p = Path("stack/services/span_service.py")
s = p.read_text("utf-8")
s = s.replace(
    '        self.tokens = os.environ.get("AI_DACAO_TOKENIZER") or (config or {}).get("tokens")',
    '''        base = Path(__file__).resolve().parents[2]
        self.tokens = (os.environ.get("AI_DACAO_TOKENIZER")
                       or (config or {}).get("tokens")
                       or str(base / "output" / "models" / "tokenizer.json"))''',
)
p.write_text(s, "utf-8")

p = Path("stack/cordis.yml")
s = p.read_text("utf-8").replace("tokens: F:/models/deepseek-r1-1.5b-tokenizer.json", 'tokens: ""')
p.write_text(s, "utf-8")

p = Path("stack/services/write_service.py")
s = p.read_text("utf-8")
s = s.replace(
    '''        result = subprocess.run(\n            [sys.executable, "tools/kb_ask.py", query],\n            cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace",\n        )\n        return result.stdout.strip()''',
    '''        result = subprocess.run(\n            [sys.executable, "tools/kb_ask.py", query],\n            cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace",\n        )\n        if result.returncode != 0:\n            raise RuntimeError(f"kb_ask failed ({result.returncode}): {result.stderr[-200:]}")\n        return result.stdout.strip()''',
)
s = s.replace(
    '''        result = subprocess.run(\n            [sys.executable, "tools/checkers/world_bible_check.py", "--human"],\n            cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace",\n        )\n        return result.stdout.strip()''',
    '''        result = subprocess.run(\n            [sys.executable, "tools/checkers/world_bible_check.py", "--human"],\n            cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace",\n        )\n        if result.returncode != 0:\n            raise RuntimeError(f"world check failed ({result.returncode}): {result.stderr[-200:]}")\n        return result.stdout.strip()''',
)
p.write_text(s, "utf-8")
print("ok")
