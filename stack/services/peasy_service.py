"""peasy-ai 服务：质量标签训练 / 评审 / 选样。"""
from __future__ import annotations

import json
import os
import random
import re
import sys
from pathlib import Path

from cordis import Service

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "peasy-ai" / "src"))
sys.path.insert(0, str(ROOT / "packages" / "paixu"))


def degrade(text: str) -> str:
    """构造低质量样本：句序打乱 + 去标点 + 重复尾巴。"""
    parts = [p for p in re.split(r"(?<=[。！？])", text) if p.strip()]
    random.Random(len(text)).shuffle(parts)
    merged = "".join(parts).replace("，", "").replace("。", "，")
    return (merged + merged[-12:])[:160]


class PeasyService(Service):
    def __init__(self, ctx, config=None):
        super().__init__(ctx, "peasy")
        self.reviewer = None

    def status(self) -> dict:
        try:
            from easy_ai.ai.neural import NeuralIntentClassifier

            from easy_ai.ai.backend import NativeBackend
            return {"available": True, "backend": NeuralIntentClassifier.__name__,
                    "reviewer": self.reviewer is not None,
                    "native": NativeBackend().available()}
        except Exception as exc:  # noqa: BLE001
            return {"available": False, "error": str(exc)[:160]}

    def train_reviewer(self, human_dir: str, machine_file: str, epochs: int = 60) -> dict:
        from easy_ai.ai.neural import NeuralIntentClassifier

        artifact = ROOT / "data" / "train.jsonl"
        if artifact.is_file():
            rows = [json.loads(line) for line in artifact.read_text("utf-8").splitlines() if line.strip()]
            train = [row for row in rows if row["split"] == "train"]
            val = [row for row in rows if row["split"] == "val"]
            test = [row for row in rows if row["split"] == "test"]
            dataset_sha = json.loads((ROOT / "data" / "manifest.json").read_text("utf-8")).get("sha256")
        else:
            def lines(path):
                result = []
                for raw in Path(path).read_text("utf-8-sig", errors="ignore").splitlines():
                    for sentence in re.split(r"(?<=[。！？])", raw.strip()):
                        sentence = sentence.strip()
                        if 20 <= len(sentence) <= 120 and not sentence.startswith(("#", "|", "**")):
                            result.append(sentence)
                return result

            human = []
            for path in Path(human_dir).rglob("*.md"):
                if "正文" in path.parts:
                    human.extend(lines(path))
            machine = lines(machine_file)
            random.Random(0).shuffle(human)
            n = min(len(human), 300)
            data = [(text, "good") for text in human[:n]] + \
                   [(degrade(text), "bad") for text in human[:n]] + \
                   [(text, "bad") for text in machine[: max(1, n // 3)]]
            random.Random(2).shuffle(data)
            cut1, cut2 = int(len(data) * 0.7), int(len(data) * 0.85)
            train = [{"text": t, "label": y} for t, y in data[:cut1]]
            val = [{"text": t, "label": y} for t, y in data[cut1:cut2]]
            test = [{"text": t, "label": y} for t, y in data[cut2:]]
            dataset_sha = None

        tokenizer = None
        token_path = Path(os.environ.get("AI_DACAO_TOKENIZER", "output/models/tokenizer.json"))
        if token_path.is_file():
            from paixu.textgen.tokenizer import get_tokenizer
            tokenizer = get_tokenizer(str(token_path))

        def score(model, rows):
            return round(sum(model.classify(row["text"])[0] == row["label"] for row in rows) / max(1, len(rows)), 3)

        candidates, best = {}, None
        for mode in ("char", "token", "ast", "hybrid"):
            classifier = NeuralIntentClassifier(num_classes=2, intents=["good", "bad"],
                                               feature_mode=mode, tokenizer=tokenizer)
            classifier.train([row["text"] for row in train], [row["label"] for row in train],
                             epochs=epochs, verbose=False)
            accuracy = score(classifier, val)
            key = f"mlp:{mode}"
            candidates[key] = accuracy
            if best is None or accuracy > best[1]:
                best = (key, accuracy, classifier)
        from easy_ai.ai.linear import LinearTextClassifier
        for mode in ("token", "hybrid"):
            classifier = LinearTextClassifier(feature_mode=mode, tokenizer=tokenizer)
            classifier.fit([row["text"] for row in train], [row["label"] for row in train])
            accuracy = score(classifier, val)
            key = f"linear:{mode}"
            candidates[key] = accuracy
            if best is None or accuracy > best[1]:
                best = (key, accuracy, classifier)

        test_accuracy = score(best[2], test)
        from easy_ai.ai.model_store import load_current, load_meta, save
        model_dir = ROOT / "output" / "models" / "peasy"
        baseline = load_meta(model_dir)
        promote = True
        if baseline and baseline.get("label_mode") == "quality" and baseline.get("test_accuracy") is not None and test_accuracy < baseline["test_accuracy"]:
            loaded = load_current(model_dir, ROOT)
            if loaded is not None:
                self.reviewer = loaded
                promote = False
        if promote:
            best[2]._tokenizer = None
            meta = save(best[2], model_dir, {
                "mode": best[0], "accuracy": best[1], "test_accuracy": test_accuracy,
                "candidates": candidates, "samples": len(rows), "train": len(train),
                "val": len(val), "test": len(test), "label_mode": "quality",
                "dataset_sha256": dataset_sha, "parent": (baseline or {}).get("version"),
            })
            self.reviewer = best[2]
        else:
            meta = baseline
        return {"samples": len(rows), "train": len(train), "val": len(val), "test": len(test),
                "val_accuracy": best[1], "test_accuracy": test_accuracy, "best_mode": best[0],
                "candidates": candidates, "label_mode": "quality", "promoted": promote,
                "baseline_test": (baseline or {}).get("test_accuracy"),
                "version": meta.get("version")}

    def add_feedback(self, role: str = "good", limit: int = 5) -> dict:
        path = ROOT / "output" / "pipeline" / "selected.jsonl"
        if not path.is_file():
            return {"added": 0, "error": "selected.jsonl 不存在"}
        rows = [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]
        rows.sort(key=lambda row: -row.get("p_good", 0))
        chosen = [row for row in rows if row.get("role") in ("top", "audit")][:limit]
        target = ROOT / "output" / "labels" / "quality.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            for row in chosen:
                handle.write(json.dumps({"text": row["text"], "label": "good" if role == "good" else "bad",
                                         "source": "human_feedback"}, ensure_ascii=False) + "\n")
        return {"added": len(chosen), "path": str(target)}

    def route(self, text: str, accept: float | None = None, escalate: float | None = None) -> dict:
        if self.reviewer is None:
            from easy_ai.ai.model_store import load_current, load_meta
            self.reviewer = load_current(ROOT / "output" / "models" / "peasy", ROOT)
            meta = load_meta(ROOT / "output" / "models" / "peasy") or {}
            accept = accept if accept is not None else meta.get("accept_threshold", 0.75)
            escalate = escalate if escalate is not None else meta.get("escalate_threshold", 0.55)
        if accept is None:
            accept = getattr(self.reviewer, "accept_threshold", 0.75)
        if escalate is None:
            escalate = getattr(self.reviewer, "escalate_threshold", 0.55)
        from easy_ai.ai.backend import PeasyBackend, route
        return route(PeasyBackend(self.reviewer), text, accept, escalate).__dict__

    def _rows(self, archive: str):
        rows = []
        for path in Path(archive).glob("*.jsonl"):
            for line in path.read_text("utf-8").splitlines():
                if line.strip():
                    rows.append(json.loads(line))
        return rows

    def review_archive(self, archive: str) -> dict:
        if self.reviewer is None:
            return {"skipped": "reviewer 未训练"}
        rows = self._rows(archive)
        counts = {"good": 0, "bad": 0, "accept": 0, "audit": 0, "negative": 0, "reject": 0}
        for row in rows:
            from easy_ai.ai.decision import decide
            label, confidence = self.reviewer.classify(row.get("text", ""))
            counts[label] = counts.get(label, 0) + 1
            counts[decide(label, confidence)] += 1
        return {"samples": len(rows), **counts}

    def select(self, archive: str, out: str, min_confidence: float = 0.6) -> dict:
        if self.reviewer is None:
            return {"skipped": "reviewer 未训练"}
        selected = []
        scored = []
        for row in self._rows(archive):
            from easy_ai.ai.rules import rule_signal
            if rule_signal(row.get("text", "")).get("reject"):
                selected.append({**row, "peasy": "rule_reject", "confidence": 0.0, "role": "negative"})
                continue
            label, confidence = self.reviewer.classify(row.get("text", ""))
            from easy_ai.ai.decision import decide
            p_good = confidence if label == "good" else 1 - confidence
            role = decide(label, confidence, min_confidence)
            scored.append(({**row, "peasy": label, "confidence": round(confidence, 3), "p_good": round(p_good, 3)}, role))
        top_n = max(1, len(scored) // 10)
        top_ids = {id(row) for row, _ in sorted(scored, key=lambda item: -item[0]["p_good"])[:top_n]}
        for row, role in scored:
            if role == "negative" and id(row) in top_ids:
                role = "top"
            selected.append({**row, "role": role})
        target = Path(out) / "selected.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in selected), encoding="utf-8")
        counts = {"accept": 0, "audit": 0, "negative": 0, "top": 0}
        for row in selected:
            counts[row["role"]] += 1
        return {"selected": len(selected), **counts, "path": str(target)}
