"""peasy-ai 服务：训练/评审/选样。"""
from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path

from cordis import Service

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "peasy-ai" / "src"))
sys.path.insert(0, str(ROOT / "packages" / "paixu"))


class PeasyService(Service):
    def __init__(self, ctx, config=None):
        super().__init__(ctx, "peasy")
        self.reviewer = None

    def status(self) -> dict:
        try:
            from easy_ai.ai.neural import NeuralIntentClassifier

            return {"available": True, "backend": NeuralIntentClassifier.__name__,
                    "reviewer": self.reviewer is not None}
        except Exception as exc:  # noqa: BLE001
            return {"available": False, "error": str(exc)[:160]}

    def train_reviewer(self, human_dir: str, machine_file: str, epochs: int = 60) -> dict:
        from easy_ai.ai.neural import NeuralIntentClassifier

        def lines(path: Path):
            result = []
            for raw in path.read_text("utf-8-sig", errors="ignore").splitlines():
                for sentence in re.split(r"(?<=[。！？])", raw.strip()):
                    sentence = sentence.strip()
                    if 20 <= len(sentence) <= 120 and not sentence.startswith(("#", "|", "**")):
                        result.append(sentence)
            return result

        human = []
        for path in Path(human_dir).rglob("*.md"):
            if any(mark in path.name for mark in ("模板", "设定", "README", "CHANGELOG", "索引", "总览")):
                continue
            human.extend(lines(path))
        machine = lines(Path(machine_file))
        random.Random(0).shuffle(human)
        random.Random(1).shuffle(machine)
        n = min(len(human), len(machine), 300)
        rows = [(text, "human") for text in human[:n]] + [(text, "machine") for text in machine[:n]]
        random.Random(2).shuffle(rows)
        cut = int(len(rows) * 0.8)
        train, test = rows[:cut], rows[cut:]
        tokenizer = None
        token_path = Path("F:/models/deepseek-r1-1.5b-tokenizer.json")
        if token_path.is_file():
            from paixu.textgen.tokenizer import get_tokenizer
            tokenizer = get_tokenizer(str(token_path))

        candidates = {}
        best = None
        for mode in ("char", "token", "ast", "hybrid"):
            classifier = NeuralIntentClassifier(num_classes=2, intents=["human", "machine"],
                                               feature_mode=mode, tokenizer=tokenizer)
            classifier.train([text for text, _ in train], [label for _, label in train],
                             epochs=epochs, verbose=False)
            correct = sum(1 for text, label in test if classifier.classify(text)[0] == label)
            accuracy = round(correct / len(test), 3) if test else None
            candidates[mode] = accuracy
            if best is None or (accuracy or 0) > (best[1] or 0):
                best = (mode, accuracy, classifier)
        from easy_ai.ai.model_store import load_current, load_meta, save

        model_dir = ROOT / "output" / "models" / "peasy"
        baseline = load_meta(model_dir)
        promoted = True
        if baseline and (best[1] or 0) < (baseline.get("accuracy") or 0):
            loaded = load_current(model_dir)
            if loaded is not None:
                self.reviewer = loaded
                promoted = False
        if promoted:
            best[2]._tokenizer = None
            meta = save(best[2], model_dir, {
                "mode": best[0], "accuracy": best[1], "candidates": candidates,
                "samples": len(rows), "test": len(test), "parent": (baseline or {}).get("version"),
            })
            self.reviewer = best[2]
        else:
            meta = baseline
        return {"samples": len(rows), "test": len(test), "accuracy": best[1],
                "best_mode": best[0], "candidates": candidates,
                "promoted": promoted, "baseline": (baseline or {}).get("accuracy"),
                "version": meta.get("version")}

    def review_archive(self, archive: str) -> dict:
        if self.reviewer is None:
            return {"skipped": "reviewer 未训练"}
        rows = []
        for path in Path(archive).glob("*.jsonl"):
            for line in path.read_text("utf-8").splitlines():
                if line.strip():
                    rows.append(json.loads(line))
        counts = {"human": 0, "machine": 0, "accept": 0, "audit": 0, "negative": 0}
        for row in rows:
            label, confidence = self.reviewer.classify(row.get("text", ""))
            counts[label] = counts.get(label, 0) + 1
            if label == "human" and confidence >= 0.6:
                counts["accept"] += 1
            elif confidence < 0.6:
                counts["audit"] += 1
            else:
                counts["negative"] += 1
        return {"samples": len(rows), **counts}

    def select(self, archive: str, out: str, min_confidence: float = 0.6) -> dict:
        if self.reviewer is None:
            return {"skipped": "reviewer 未训练"}
        selected = []
        for path in Path(archive).glob("*.jsonl"):
            for line in path.read_text("utf-8").splitlines():
                if not line.strip():
                    continue
                row = json.loads(line)
                label, confidence = self.reviewer.classify(row.get("text", ""))
                if label == "human" and confidence >= min_confidence:
                    role = "accept"
                elif confidence < min_confidence:
                    role = "audit"
                else:
                    role = "negative"
                selected.append({**row, "peasy": label, "confidence": round(confidence, 3), "role": role})
        target = Path(out) / "selected.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in selected), encoding="utf-8")
        counts = {"accept": 0, "audit": 0, "negative": 0}
        for row in selected:
            counts[row["role"]] += 1
        return {"selected": len(selected), **counts, "path": str(target)}
