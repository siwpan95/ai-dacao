"""peasy-ai 服务：质量标签训练 / 评审 / 选样。"""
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
            if "正文" not in path.parts:
                continue
            human.extend(lines(path))
        machine = lines(Path(machine_file))
        random.Random(0).shuffle(human)
        random.Random(1).shuffle(machine)
        n = min(len(human), 300)
        feedback_path = ROOT / "output" / "labels" / "quality.jsonl"
        accepted, rejected = [], []
        if feedback_path.is_file():
            for line in feedback_path.read_text("utf-8").splitlines():
                if line.strip():
                    item = json.loads(line)
                    (accepted if item.get("label") == "good" else rejected).append(item["text"])
        positives = human[:n] + accepted
        machine_slice = machine[: max(1, n // 3)]
        degraded = [degrade(text) for text in human[: n - len(machine_slice)]]
        negatives = machine_slice + degraded + rejected
        random.Random(3).shuffle(negatives)
        negatives = negatives[:n]
        rows = [(text, "good") for text in positives] + [(text, "bad") for text in negatives]
        random.Random(2).shuffle(rows)
        cut = int(len(rows) * 0.8)
        train, test = rows[:cut], rows[cut:]

        tokenizer = None
        token_path = Path("F:/models/deepseek-r1-1.5b-tokenizer.json")
        if token_path.is_file():
            from paixu.textgen.tokenizer import get_tokenizer
            tokenizer = get_tokenizer(str(token_path))

        candidates, best = {}, None
        for mode in ("char", "token", "ast", "hybrid"):
            classifier = NeuralIntentClassifier(num_classes=2, intents=["good", "bad"],
                                               feature_mode=mode, tokenizer=tokenizer)
            classifier.train([text for text, _ in train], [label for _, label in train],
                             epochs=epochs, verbose=False)
            correct = sum(1 for text, label in test if classifier.classify(text)[0] == label)
            accuracy = round(correct / len(test), 3) if test else None
            key = f"mlp:{mode}"
            candidates[key] = accuracy
            if best is None or (accuracy or 0) > (best[1] or 0):
                best = (key, accuracy, classifier)
        from easy_ai.ai.linear import LinearTextClassifier
        for mode in ("token", "hybrid"):
            classifier = LinearTextClassifier(feature_mode=mode, tokenizer=tokenizer)
            classifier.fit([text for text, _ in train], [label for _, label in train])
            correct = sum(1 for text, label in test if classifier.classify(text)[0] == label)
            accuracy = round(correct / len(test), 3) if test else None
            key = f"linear:{mode}"
            candidates[key] = accuracy
            if best is None or (accuracy or 0) > (best[1] or 0):
                best = (key, accuracy, classifier)

        try:
            import numpy as np
            from easy_ai.ai.calibration import apply_temperature, fit_temperature, operating_threshold
            probs = np.asarray([best[2].predict_proba(text) for text, _ in test])
            labels = np.asarray([0 if label == "good" else 1 for _, label in test])
            best[2].temperature = fit_temperature(probs, labels)
            calibrated = apply_temperature(probs, best[2].temperature)
            operating = operating_threshold(calibrated, labels, 0.9)
            best[2].accept_threshold = operating["threshold"]
            best[2].escalate_threshold = round(operating["threshold"] * 0.7, 3)
            best[2].operating = operating
        except Exception:
            best[2].temperature = 1.0

        from easy_ai.ai.model_store import load_current, load_meta, save

        model_dir = ROOT / "output" / "models" / "peasy"
        baseline = load_meta(model_dir)
        promoted = True
        if baseline and baseline.get("label_mode") == "quality" and (best[1] or 0) < (baseline.get("accuracy") or 0):
            loaded = load_current(model_dir, ROOT)
            if loaded is not None:
                self.reviewer = loaded
                promoted = False
        if promoted:
            best[2]._tokenizer = None
            meta = save(best[2], model_dir, {
                "mode": best[0], "accuracy": best[1], "candidates": candidates,
                "samples": len(rows), "test": len(test), "label_mode": "quality",
                "temperature": getattr(best[2], "temperature", 1.0),
                "accept_threshold": getattr(best[2], "accept_threshold", 0.75),
                "escalate_threshold": getattr(best[2], "escalate_threshold", 0.55),
                "operating": getattr(best[2], "operating", {}),
                "parent": (baseline or {}).get("version"),
            })
            self.reviewer = best[2]
        else:
            meta = baseline
        return {"samples": len(rows), "test": len(test), "accuracy": best[1],
                "best_mode": best[0], "candidates": candidates, "label_mode": "quality",
                "promoted": promoted, "baseline": (baseline or {}).get("accuracy"),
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
