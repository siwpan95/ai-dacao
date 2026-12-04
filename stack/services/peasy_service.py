"""peasy-ai 服务：质量训练 / 路由 / 评审 / 选样。

判定与训练全部走 `peasy.quality.v1` 契约（进程内 facade），不再 import
`easy_ai.ai.*` 的私有模块。这样 peasy 内部怎么重构（P8 收口到 `packs/quality`）
都不影响这里，只要契约版本还是 v1。

数据集构造留在本仓：从哪里取样、怎么合成负样本是「大操练」的业务，
peasy 只负责按 dataset_ref 训练。
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
import time
from pathlib import Path

from cordis import Service

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

MODEL_DIR = ROOT / "output" / "models" / "peasy"
DATASET_DIR = ROOT / "data" / "quality"
DEFAULT_MODES = ("char", "token", "hybrid")


def degrade(text: str) -> str:
    """构造低质量样本：句序打乱 + 去标点 + 重复尾巴。"""
    parts = [p for p in re.split(r"(?<=[。！？])", text) if p.strip()]
    random.Random(len(text)).shuffle(parts)
    merged = "".join(parts).replace("，", "").replace("。", "，")
    return (merged + merged[-12:])[:160]


class PeasyService(Service):
    def __init__(self, ctx, config=None):
        super().__init__(ctx, "peasy")
        # 只依赖端口，不 import easy_ai.quality：
        # 换 transport（进程内 ↔ stdio）改 app/wiring.py，这里不动。
        import sys as _sys

        for path in (ROOT, ROOT / "src"):
            if str(path) not in _sys.path:
                _sys.path.insert(0, str(path))
        from app.wiring import build_quality

        self._peasy_config = None
        try:
            from easy_ai.kernel import Config

            self._peasy_config = Config.load()
        except Exception:  # noqa: BLE001 - 配置读不到就按环境变量/默认走
            self._peasy_config = None
        self.quality = build_quality(
            str(MODEL_DIR), self._peasy_config, transport=(config or {}).get("transport"))

    # ------------------------------------------------------------------
    def status(self) -> dict:
        try:
            manifest = self.quality.manifest()
            ready = bool(self.quality.available)
            return {
                "available": True,
                "contract": manifest.get("schema"),
                "backend": "NeuralIntentClassifier" if ready else "none",
                "model_ready": ready,
                "model_version": manifest.get("model_version", ""),
                "labels": manifest.get("labels", []),
                "tokenizer": (manifest.get("tokenizer") or {}).get("kind", ""),
            }
        except Exception as exc:  # noqa: BLE001 - 服务健康检查不该抛
            return {"available": False, "error": str(exc)[:160]}

    # ------------------------------------------------------------------
    def _dataset(self) -> Path:
        """优先用已存在的 data/train.jsonl；否则从人写正文与机器稿合成一份。"""
        fixed = ROOT / "data" / "train.jsonl"
        if fixed.is_file():
            return fixed

        def lines(path: Path):
            result = []
            for raw in path.read_text("utf-8-sig", errors="ignore").splitlines():
                for sentence in re.split(r"(?<=[。！？])", raw.strip()):
                    sentence = sentence.strip()
                    if 20 <= len(sentence) <= 120 and not sentence.startswith(("#", "|", "**")):
                        result.append(sentence)
            return result

        human = []
        for path in (ROOT / "packages" / "write").rglob("*.md"):
            if "正文" in path.parts:
                human.extend(lines(path))
        machine_file = ROOT / "output" / "dacao-gen.txt"
        machine = lines(machine_file) if machine_file.is_file() else []
        random.Random(0).shuffle(human)
        n = min(len(human), 300)
        data = [(text, "good") for text in human[:n]]
        data += [(degrade(text), "bad") for text in human[:n]]
        data += [(text, "bad") for text in machine[: max(1, n // 3)]]
        random.Random(2).shuffle(data)

        DATASET_DIR.mkdir(parents=True, exist_ok=True)
        target = DATASET_DIR / "dataset.jsonl"
        with target.open("w", encoding="utf-8") as handle:
            for text, label in data:
                handle.write(json.dumps({"text": text, "label": label}, ensure_ascii=False) + "\n")
        return target

    CANDIDATES = "candidates.json"

    def _candidates(self) -> list:
        path = MODEL_DIR / self.CANDIDATES
        if not path.is_file():
            return []
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - 历史坏了不该阻断训练
            return []

    def _record_candidate(self, record: dict) -> None:
        path = MODEL_DIR / self.CANDIDATES
        rows = self._candidates()
        rows.append(record)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rows[-10:], ensure_ascii=False, indent=1), encoding="utf-8")

    def gold_path(self) -> Path:
        """当前使用的金标：v2 存在就用 v2。

        v2 是「含真实生成文本」的那份（125 条，未人工复核）；v1 是 32 条构造退化。
        在一个模型上挂两套金标会导致「训练用 v1、回归用 v2」的双标，
        所以统一在这里决定，训练门与评测门共用。
        """
        v2 = ROOT / "eval" / "gold.v2.jsonl"
        return v2 if v2.is_file() else ROOT / "eval" / "gold.jsonl"

    def _gold(self, version: str | None = None) -> dict:
        """跑一次金标，拿当前现役模型的真实指标。

        为什么用子进程而不是 import：eval_gold 里带着「金标 → 指标」的完整口径
        （规则门、ECE、tokenizer 标记），复制一份到服务里迟早会漂移。
        """
        import subprocess

        args = [sys.executable, str(ROOT / "tools" / "eval_gold.py"),
                "--gold", str(self.gold_path()), "--no-report"]
        if version:
            args += ["--model-version", version]
        result = subprocess.run(
            args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        for line in reversed((result.stdout or "").splitlines()):
            if line.startswith("{"):
                return json.loads(line)
        return {"accuracy": 0.0, "error": (result.stderr or "")[-200:]}

    def train_reviewer(self, human_dir: str, machine_file: str, epochs: int = 60) -> dict:
        # 训练前先量一次金标：训练会改变现役模型，事后无法再测「旧模型」的指标。
        before = self._gold()
        dataset = self._dataset()
        modes = tuple(
            item.strip()
            for item in os.environ.get("AI_DACAO_MODES", ",".join(DEFAULT_MODES)).split(",")
            if item.strip()
        )
        # promote=never：候选只落 versions/，不动 current。
        # 晋级由本仓用金标决定 —— peasy 内部的「不低于历史最优 test」是棘轮，
        # 会让任何改进都上不了线（历史最优永远来自同一份数据）。
        result = self.quality.train(
            str(dataset),
            {"epochs": epochs, "modes": list(modes), "promote": "never"},
        )
        metrics = result.get("metrics") or {}
        candidate = result.get("version", "")

        # 晋升否决：peasy 的 train() 用验证集择优，而验证集来自同一份构造数据集，
        # 与金标不同源。实测出现过「val 0.874 / test 0.888 但金标 0.781 → 0.750」的晋级，
        # 等于每次跑 pipeline 都可能悄悄换掉一个更差的现役模型。
        #
        # 容差 0.02 的来历：125 条金标上 1 条样本 = 0.008，所以小于 0.02 的差异
        # （约 2.5 条样本）分不清是改进还是抖动。容差取 0.005 时实测放行过一次
        # +0.008 的晋级，等于让噪声改模型。金标扩到 300 条后可收到 0.01。
        rejected = None
        if candidate and candidate != before.get("model_version"):
            after = self._gold(candidate)
            delta = after.get("accuracy", 0.0) - before.get("accuracy", 0.0)
            history = self._candidates()

            # 晋级分三种情况：
            # 1. 金标提升 >= 0.02（125 条上约 2.5 条样本）→ 明确改进，直接保留；
            # 2. 否则看最近三次训练是否都优于现役 → 连续优于说明方向稳定，保留；
            # 3. 都不满足 → 视为噪声，回滚。
            # 只做「不低于」的旧判据会放过 +0.008 的抖动（实测发生过一次）。
            if delta >= 0.02:
                decision = "promoted"
            else:
                recent = history[-2:] + [{"gold": after.get("accuracy", 0.0)}]
                stable = (len(recent) >= 3
                          and all(row.get("gold", 0.0) > before.get("accuracy", 0.0) for row in recent))
                decision = "promoted" if stable else "held"

            record = {
                "version": candidate,
                "gold": after.get("accuracy"),
                "delta": round(delta, 3),
                "decision": decision,
                "at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            self._record_candidate(record)

            if decision == "promoted":
                from easy_ai.packs.quality.model_store import promote as promote_version

                promote_version(MODEL_DIR, candidate)
                result["promoted"] = True
                result["promoted_version"] = candidate
            else:
                # 候选留在 versions/，现役不动。不是回滚 —— 从来没有改过 current。
                rejected = {
                    "reason": "提升幅度不足且未连续三次优于现役",
                    "before_accuracy": before.get("accuracy"),
                    "after_accuracy": after.get("accuracy"),
                    "delta": round(delta, 3),
                    "before_version": before.get("model_version"),
                    "candidate_version": candidate,
                    "kept": "candidate in versions/, current unchanged",
                }
                result["promoted"] = False
                result["rejected_by_gold"] = rejected
        candidates = metrics.get("candidates") or {}
        best = max(candidates, key=candidates.get) if candidates else ""
        return {
            "samples": int(metrics.get("train", 0)) + int(metrics.get("val", 0)) + int(metrics.get("test", 0)),
            "train": metrics.get("train", 0),
            "val": metrics.get("val", 0),
            "test": metrics.get("test", 0),
            "val_accuracy": metrics.get("val_accuracy", 0.0),
            "test_accuracy": metrics.get("test_accuracy", 0.0),
            "best_mode": best.split(":", 1)[-1] if best else "",
            "candidates": candidates,
            "label_mode": (result.get("manifest") or {}).get("label_mode", "quality"),
            "promoted": result.get("promoted", False),
            "rejected_by_gold": rejected,
            "gold_before": before.get("accuracy"),
            "version": result.get("version", ""),
            "dataset": str(dataset),
        }

    # ------------------------------------------------------------------
    def route(self, text: str, accept: float | None = None, escalate: float | None = None) -> dict:
        return self.quality.route(text, accept, escalate)

    def _rows(self, archive: str):
        rows = []
        for path in Path(archive).glob("*.jsonl"):
            for line in path.read_text("utf-8").splitlines():
                if line.strip():
                    rows.append(json.loads(line))
        return rows

    def review_archive(self, archive: str) -> dict:
        result = self.quality.review(path=archive)
        if result.get("skipped"):
            return {"skipped": result["skipped"]}
        return {"samples": result["samples"], **result["counts"]}

    def select(self, archive: str, out: str, min_confidence: float = 0.6) -> dict:
        result = self.quality.select(archive, out, min_confidence)
        if result.get("skipped"):
            return {"skipped": result["skipped"]}
        counts = {"accept": 0, "audit": 0, "negative": 0, "top": 0}
        counts.update({key: value for key, value in (result.get("counts") or {}).items() if key in counts})
        return {"selected": result.get("selected", 0), **counts, "path": result.get("path", "")}

    # ------------------------------------------------------------------
    def audit_list(self, limit: int = 20) -> list[dict]:
        """列出待人工看的 audit 档（`select` 分出来但没定性的那批）。"""
        path = ROOT / "output" / "pipeline" / "selected.jsonl"
        if not path.is_file():
            return []
        rows = [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]
        # 去重是防御性的：正常情况下 select 已经去过重，但历史文件可能还带着重复
        seen, pending = set(), []
        for row in rows:
            if row.get("role") != "audit":
                continue
            key = str(row.get("id") or "")
            if key in seen:
                continue
            seen.add(key)
            pending.append(row)
        return pending[:limit]

    def audit_set(self, item_id: str, decision: str) -> dict:
        """把一条 audit 定性为 accept 或 negative，写回 `selected.jsonl`。

        只改 `role` 字段，其余字段原样保留 —— 这一步的产出会同时被 `adopt`
        （落采纳目录）与 `evolve`（统计）读到，所以不能重写整行。
        """
        if decision not in ("accept", "negative"):
            raise ValueError(f"decision 只能是 accept / negative，收到 {decision}")
        path = ROOT / "output" / "pipeline" / "selected.jsonl"
        if not path.is_file():
            return {"updated": 0, "error": "selected.jsonl 不存在"}
        lines = path.read_text("utf-8").splitlines()
        updated, found = 0, None
        out = []
        for line in lines:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("id") == item_id:
                if row.get("role") != "audit":
                    raise ValueError(f"{item_id} 的 role 是 {row.get('role')}，不是 audit")
                row["role"] = decision
                row["audited_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                updated = 1
                found = row
            out.append(json.dumps(row, ensure_ascii=False))
        if not updated:
            return {"updated": 0, "error": f"未找到 {item_id}"}
        path.write_text("\n".join(out) + "\n", encoding="utf-8")
        return {"updated": 1, "id": item_id, "role": found.get("role"),
                "template": found.get("template")}

    def add_feedback(self, role: str = "good", limit: int = 5) -> dict:
        path = ROOT / "output" / "pipeline" / "selected.jsonl"
        if not path.is_file():
            return {"added": 0, "error": "selected.jsonl 不存在"}
        rows = [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]
        rows.sort(key=lambda row: -row.get("p_good", 0))
        chosen = [row for row in rows if row.get("role") in ("top", "audit")][:limit]
        target = ROOT / "output" / "labels" / "quality.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        from contracts import guard

        with target.open("a", encoding="utf-8") as handle:
            for row in chosen:
                record = {"text": row["text"], "label": "good" if role == "good" else "bad",
                          "source": "human_feedback"}
                guard("label", record)
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        return {"added": len(chosen), "path": str(target)}
