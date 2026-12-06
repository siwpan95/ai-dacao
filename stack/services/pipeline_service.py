"""pipeline 服务：显式阶段 + 检查点 + 幂等。

阶段：scan → generate → check → span。每阶段写 state.json；失败不重跑上游。
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from cordis import Service
from stack.services.feedback_core import select_feedback
from stack.services.lock import PipelineLock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# L2 规则版的 UNK 告警阈值。40% 是实测的目标域水平（正文语料），
# 阈值定 0.2 是为了「域一换就报警」，而不是等到一半的字认不出才说。
UNK_WARN = 0.2

# stage 名与说明：顺序即执行顺序，改动这里就改了流水线
STAGE_SPECS = [
    ("scan", "内容库扫描"),
    ("generate", "生成 n 条"),
    ("annotate", "L1/L2 标注产物（可选，默认关）"),
    ("check", "世界观 SSOT 校验"),
    ("gate", "write 工具链内容门（fast 档）"),
    ("train", "训练并过金标门"),
    ("eval", "金标评测"),
    ("review", "逐条评审"),
    ("select", "按置信度分档选样"),
    ("adopt", "采纳：accept 的文本落到指定目录（幂等）"),
    ("feedback", "回训：高置信 accept 进质量正样本（幂等、限量）"),
    ("evolve", "写进化信号"),
    ("span", "坐标/卡片校验"),
]


class PipelineService(Service):
    inject = ["write", "paixu", "peasy", "span", "evolve"]

    def __init__(self, ctx, config=None):
        super().__init__(ctx, "pipeline")
        self.config = dict(config or {})
        self.out = Path(self.config.get("out", "output/pipeline")).resolve()
        # 观测：一次 pipeline 一条 trace，每个 stage 一个 span。
        # 用 peasy 的 telemetry 而不是自建：trace 格式与 `peasy-ai trace doctor` 通用，
        # 排障时不用在两套格式之间对照。
        from easy_ai.telemetry import JsonlExporter, NullExporter, Tracer

        cfg = config or {}
        trace_path = Path(cfg.get("trace_path") or (ROOT / "output" / "traces.jsonl"))
        if cfg.get("trace", True):
            trace_path.parent.mkdir(parents=True, exist_ok=True)
            self.tracer = Tracer(JsonlExporter({"path": str(trace_path), "capture_content": False}))
        else:
            self.tracer = Tracer(NullExporter())
        self.trace_path = trace_path

    def _save(self, state: dict) -> None:
        # 落盘前过契约：state.json 是所有 stage 的交接面，写坏了后面的 resume 就是错的。
        # 默认只告警（改造期兼容旧结构），PEASY_STRICT=1 时抛错终止。
        from contracts import guard

        guard("pipeline-state", state)
        self.out.mkdir(parents=True, exist_ok=True)
        target = self.out / "state.json"
        temp = self.out / "state.json.tmp"
        temp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temp, target)

    def _fingerprint(self, n: int, seed: int) -> str:
        digest = hashlib.sha1(f"{n}:{seed}".encode())
        gold = ROOT / "eval" / "gold.jsonl"
        if gold.is_file():
            digest.update(gold.read_bytes())
        try:
            digest.update(subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).strip())
        except Exception:
            digest.update(b"no-git")
        return digest.hexdigest()[:12]

    def _file_sha(self, path: pathlib.Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.is_file() else "missing"

    def _dir_sha(self, directory: pathlib.Path) -> str:
        """目录下所有 jsonl 的聚合哈希。

        产物按日期分文件（`products-20261205.jsonl`），所以按固定文件名取哈希
        永远是 "missing" —— 实测 T15 写的 `archive/gen.jsonl` 早就不存在了，
        等于 review / select 的输入哈希从上线起就没变过，改了产物也不会重跑。
        """
        if not directory.is_dir():
            return "missing"
        digest = hashlib.sha256()
        for path in sorted(directory.glob("*.jsonl")):
            digest.update(path.name.encode("utf-8"))
            digest.update(path.read_bytes())
        return digest.hexdigest()[:16]

    def _model_version(self) -> str:
        from app.paths import quality_model_dir

        meta = quality_model_dir(ROOT) / "meta.json"
        if not meta.is_file():
            return "none"
        try:
            return json.loads(meta.read_text(encoding="utf-8")).get("version", "none")
        except Exception:  # noqa: BLE001
            return "unreadable"

    def _input_hash(self, name: str, n: int, seed: int) -> str:
        """每个 stage 的输入指纹。

        为什么必须逐 stage：旧实现只有一个全局 fingerprint，且不含训练集。
        后果是「改了 data/train.jsonl 后 --resume 跳过 train，继续用旧模型」——
        没有任何提示。逐 stage 之后，改数据只会重跑依赖数据的 stage，
        生成与扫描仍可跳过。
        """
        digest = hashlib.sha1(name.encode())
        if name == "generate":
            digest.update(f"{n}:{seed}".encode())
        elif name == "train":
            digest.update(self._file_sha(ROOT / "data" / "train.jsonl").encode())
        elif name == "eval":
            digest.update(self._file_sha(ROOT / "eval" / "gold.jsonl").encode())
            digest.update(self._model_version().encode())
        elif name in ("review", "select"):
            # 跟生成模式走：skeleton 产物在 archive-skeleton，读错目录等于永远不重跑
            digest.update(self._dir_sha(self._archive_dir()).encode())
        elif name == "evolve":
            digest.update(self._dir_sha(self.out).encode())
        return digest.hexdigest()[:12]

    def _eval(self) -> dict:
        """评测 stage 只做**回归门**，不做绝对门。

        绝对门（accuracy >= 0.75）是发布门，属于人的决定；pipeline 每次跑都卡它，
        会让「模型还没达标」变成「流水线不能用」。回归门管的是另一件事：
        这次比上次差了吗。两者分开，各自的失败才有明确含义。

        绝对门仍可用 `python main.py eval` 手动跑（默认 0.75）。
        """
        args = [sys.executable, str(ROOT / "tools" / "eval_gold.py"),
                "--gold", str(self.ctx.peasy.gold_path()), "--min-accuracy", "0"]
        baseline = ROOT / "output" / "eval" / "baseline.json"
        if baseline.is_file():
            args += ["--baseline", str(baseline)]
        result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip().splitlines()[-2:]
            raise RuntimeError(f"gold eval failed(rc={result.returncode}): {' / '.join(detail)}")
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        self._record_eval_history(payload)
        return payload

    def _record_eval_history(self, payload: dict) -> None:
        """阶段 3：记录冻结 eval 历史；连续两轮下降 → 写飞轮刹车（stop_training）。

        口径（承接报告阶段 3 与「飞轮反转」风险条）：连续两轮冻结 eval 下降时，
        正确动作是停训、改判据、缩小数据，而不是加大训练量。
        """
        history_path = ROOT / "output" / "labels" / "eval_history.jsonl"
        history_path.parent.mkdir(parents=True, exist_ok=True)
        accuracy = payload.get("accuracy")
        if accuracy is None:
            return
        record = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "accuracy": float(accuracy),
                  "eval_set": payload.get("eval_set") or "gold"}
        with history_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        rows = []
        for line in history_path.read_text("utf-8").splitlines():
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        tail = rows[-3:]
        gate = {"checked_at": record["at"], "history_tail": tail, "stop_training": False}
        if len(tail) >= 3 and tail[-1]["accuracy"] < tail[-2]["accuracy"] < tail[-3]["accuracy"]:
            gate["stop_training"] = True
            gate["reason"] = "连续两轮冻结 eval 下降：停训、改判据、缩小数据（不得加大训练量）"
        gate_path = ROOT / "output" / "labels" / "flywheel_gate.json"
        gate_path.write_text(json.dumps(gate, ensure_ascii=False, indent=1), encoding="utf-8")

    def _gate(self) -> dict:
        result = self.ctx.write.full_check()
        if not result.get("ok"):
            raise RuntimeError(f"write gate failed: {result.get('tail')}")
        return result

    def run(self, n: int = 5, seed: int = 1, resume: bool = False,
            only: list[str] | None = None) -> dict:
        with PipelineLock(self.out / "state.lock"):
            return self._run(n, seed, resume, only)

    # cordis 的 traceable 会把方法包成「传 self」的调用，staticmethod 会在那里报
    # TypeError（takes 0 positional arguments but 1 was given）。所以这里用模块级常量
    # + 实例方法，别改成 staticmethod。
    def _stage_specs(self):
        """stage 名与说明。顺序即执行顺序。"""
        return STAGE_SPECS

    def stage_names(self) -> list[str]:
        return [name for name, _ in STAGE_SPECS]

    # ------------------------------------------------------------------
    # stage 实现：每个 stage 一个有名字的方法，可单独调用（便于单测与 --stage）。
    # 没有拆成 app/stages/*.py：9 个 5–10 行的函数分成 9 个文件，导入链更长、
    # 收益只是形式上的；等 stage 真的长出依赖或需要独立测试时再拆。
    # ------------------------------------------------------------------
    def _stage_scan(self, params: dict):
        return self.ctx.paixu.scan().splitlines()[0]

    def _stage_generate(self, params: dict):
        """两种生成模式，用 `generate_mode` 切。

        - `template`（默认）：paixu 的 33 个手写模板 + 手写词库，写的是职场段子域；
        - `skeleton`：`tools/skeleton_gen.py`，骨架与槽位都从 `skeleton_corpus` 指向的
          那本书统计，换书即换域（实测 5/5 条语法通顺，见 docs/PIPELINE-GAPS.md）。

        默认仍是 template：切模式会改变产出分布，不应该是隐式的。
        """
        mode = str(self.config.get("generate_mode") or "template").lower()
        if mode == "skeleton":
            corpus = self.config.get("skeleton_corpus")
            if not corpus:
                return {"skipped": "skeleton 模式需要 skeleton_corpus"}
            # 与 template 模式的产物分开存：混在一个目录里，review/select 会把两种
            # 分布的文本一起分档，统计就没意义了（实测 37 条里混进了 5 条骨架产物）
            archive = self._archive_dir()
            archive.mkdir(parents=True, exist_ok=True)
            result = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "skeleton_gen.py"),
                 "-n", str(params["n"]), "--seed", str(params["seed"]),
                 "--corpus", str(corpus), "--json"],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            if result.returncode != 0:
                raise RuntimeError(f"skeleton 生成失败：{(result.stderr or '')[-200:]}")
            payload = json.loads(result.stdout)
            items = payload.get("items") or []
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            target = archive / f"skeleton-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
            with target.open("w", encoding="utf-8") as handle:
                for item in items:
                    handle.write(json.dumps({
                        "id": item["id"], "ts": stamp, "seed": params["seed"],
                        "fingerprint": "", "template": f"skeleton:{item['skeleton']}",
                        "skeleton": item["skeleton"], "text": item["text"], "slots": {},
                        "ngram_score": item.get("score"),
                        "same_paragraph": item.get("same_paragraph"),
                    }, ensure_ascii=False) + "\n")
            return {"mode": "skeleton", "corpus": str(corpus),
                    "paragraphs": payload.get("paragraphs"),
                    "shapes": payload.get("shapes"),
                    "shape_index": payload.get("shape_index"),
                    "max_clauses": payload.get("max_clauses"),
                    # 产出率是否参与了抽骨架：adjusted_shapes > 0 才说明
                    # selected.jsonl 里的反馈真的回到了生成侧
                    "weighting": payload.get("weighting"),
                    "written": len(items), "path": str(target)}

        return self.ctx.paixu.generate(params["n"], params["seed"], str(self.out / "archive"))

    def _mode(self) -> str:
        return str(self.config.get("generate_mode") or "template").lower()

    def _archive_dir(self) -> Path:
        """当前生成模式对应的产物目录。

        generate / review / select 三处必须用同一个目录，否则闭环是断的：
        实测 skeleton 产物写进 archive-skeleton，而 review 与 select 还在读
        archive —— 骨架产物从来没被分档过，产出率权重自然永远拿不到证据。
        """
        return self.out / ("archive-skeleton" if self._mode() == "skeleton" else "archive")

    def _stage_check(self, params: dict):
        return self.ctx.write.check_world()

    def _stage_gate(self, params: dict):
        return self._gate()

    def _stage_train(self, params: dict):
        """训练 stage：**先消费飞轮刹车，再决定是否训练**（2026-12-06 复核 2.5）。

        两道门（报告 262 行与 328 行是两个不同判据，不合并）：
        1. 回滚门（rollback）：单轮冻结 eval 下降 → 不回滚权重，但**本轮不训练**，
           保持现役权重（对应报告 262「下降即自动回滚权重」的保守实现：
           `train_reviewer` 本身是增量训练，不训练即等于保留旧权重）；
        2. 停训门（stop_training）：连续两轮下降 → 停训并回报原因，等人工改判据/缩数据。
        """
        gate_path = ROOT / "output" / "labels" / "flywheel_gate.json"
        gate = {}
        if gate_path.is_file():
            try:
                gate = json.loads(gate_path.read_text("utf-8"))
            except (OSError, ValueError):
                gate = {}
        if gate.get("stop_training"):
            return {"skipped": "飞轮停训门生效（连续两轮冻结 eval 下降）",
                    "reason": gate.get("reason"), "gate": gate.get("history_tail")}
        tail = gate.get("history_tail") or []
        if len(tail) >= 2 and tail[-1].get("accuracy", 1) < tail[-2].get("accuracy", 1):
            return {"skipped": "回滚门生效（本轮冻结 eval 下降）：保留现役权重不训练",
                    "history_tail": tail}

        corpus = ROOT / "output" / "dacao-gen.txt"
        if not corpus.is_file():
            return {"skipped": "训练语料缺失"}
        return self.ctx.peasy.train_reviewer(str(ROOT / "packages" / "write"), str(corpus))

    def _stage_eval(self, params: dict):
        return self._eval()

    def _stage_review(self, params: dict):
        return self.ctx.peasy.review_archive(str(self._archive_dir()))

    # role 的优先级：同一个 id 被多次选出时，保留最能代表它的那条
    ROLE_RANK = {"accept": 3, "top": 2, "audit": 1, "negative": 0}

    def _dedupe_selected(self) -> dict:
        """按 id 去重 `selected.jsonl`。

        为什么需要：`archive/` 会累积多轮产物，同一个 seed 生成同样的文本也就同样的 id，
        `select` 每次都把它们全读一遍再写出来。实测 24 行里只有 4 个唯一 id ——
        `audit list` 会重复显示，`audit_set` 会改到多行。
        去重规则：同 id 保留 role 优先级最高的；同级保留 ts 最新的。
        """
        path = self.out / "selected.jsonl"
        if not path.is_file():
            return {"before": 0, "after": 0}
        rows = []
        for line in path.read_text("utf-8").splitlines():
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        best: dict[str, dict] = {}
        for row in rows:
            key = str(row.get("id") or "")
            if not key:
                continue
            current = best.get(key)
            rank = (self.ROLE_RANK.get(str(row.get("role")), -1), str(row.get("ts") or ""))
            if current is None or rank > (self.ROLE_RANK.get(str(current.get("role")), -1),
                                          str(current.get("ts") or "")):
                best[key] = row
        if len(best) != len(rows):
            path.write_text(
                "\n".join(json.dumps(row, ensure_ascii=False) for row in best.values()) + "\n",
                encoding="utf-8",
            )
        return {"before": len(rows), "after": len(best)}

    def _stage_select(self, params: dict):
        """分档并落到**模式专属**的 selected 文件。

        peasy.select 只会写 `<out>/selected.jsonl`，两个模式共用一份就会互相覆盖：
        实测跑一次 template，20 条骨架证据全没了，产出率权重又回到 0。
        所以先让 peasy 写到 staging 目录，再落到 selected_io 指定的文件。
        """
        from stack import selected_io

        mode = self._mode()
        staging = self.out / f".select-{mode}"
        result = self.ctx.peasy.select(str(self._archive_dir()), str(staging))
        produced = staging / "selected.jsonl"
        if produced.is_file():
            rows = [json.loads(line) for line in produced.read_text("utf-8").splitlines()
                    if line.strip()]
            target = selected_io.save(self.out, mode, rows)
            result["path"] = str(target)
            imported = staging / "__imported__"
            imported.parent.mkdir(parents=True, exist_ok=True)
            produced.replace(imported)
        result["dedupe"] = self._dedupe_selected()
        return result

    def _stage_adopt(self, params: dict):
        """把 select 里 accept/top 的文本落到采纳目录。

        **幂等**：按 id 去重，重复跑不会写两遍。
        落点可配（`adopt_dir`），默认 `output/pipeline/accepted/`。
        为什么不默认写进内容库：写进哪本书、哪个目录属于内容结构决策，
        代码只负责「有落点、不重复、可追溯」，落点由配置决定。
        """
        from stack import selected_io

        rows = selected_io.load(self.out)
        if not rows:
            return {"skipped": "没有 selected 记录"}
        accepted = [row for row in rows if row.get("role") in ("accept", "top")]
        if not accepted:
            return {"accepted": 0, "added": 0}

        target_dir = Path(self.config.get("adopt_dir") or (self.out / "accepted"))
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{time.strftime('%Y-%m-%d')}.jsonl"

        seen = set()
        if target.is_file():
            for line in target.read_text("utf-8").splitlines():
                if line.strip():
                    try:
                        seen.add(json.loads(line).get("id"))
                    except json.JSONDecodeError:
                        continue

        added = 0
        with target.open("a", encoding="utf-8") as handle:
            for row in accepted:
                if row.get("id") in seen:
                    continue
                record = {key: row.get(key) for key in
                          ("id", "ts", "seed", "fingerprint", "template", "skeleton",
                           "text", "slots", "peasy", "confidence", "p_good", "role")}
                record["adopted_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                added += 1
        return {"accepted": len(accepted), "added": added, "target": str(target)}

    def _stage_feedback(self, params: dict):
        """阶段 3（2026-12-06）：好样本 + 被 reject 的差样本 → 偏好对，并过冻结 eval 门禁。

        改造要点（承接《AI能力缺口评估与改造路线》阶段 3）：
        1. **正负都收**：accept/top（p_good≥0.8）为 chosen，reject（p_good≤0.4）为 rejected，
           同 seed 配对成偏好对写 `output/labels/preferences.jsonl`（供 DPO）；
        2. **冻结 eval 门禁**：候选文本与 `eval/eval_frozen_v1` 做 8-gram 检查，命中即剔除；
        3. **飞轮反转刹车**：连续两轮冻结 eval 下降 → `stop_training=true`，写
           `output/labels/flywheel_gate.json`，下一轮 pipeline 自动跳过 train stage；
        4. 好样本仍写 quality.jsonl（兼容既有训练路径），但不再限制 5 条。
        """
        from stack import selected_io

        rows = selected_io.load(self.out)
        if not rows:
            return {"skipped": "没有 selected 记录"}

        # 飞轮反转刹车：连续两轮下降则停训
        gate_path = ROOT / "output" / "labels" / "flywheel_gate.json"
        if gate_path.is_file():
            try:
                gate = json.loads(gate_path.read_text("utf-8"))
            except (OSError, ValueError):
                gate = {}
            if gate.get("stop_training"):
                return {"skipped": "飞轮门禁：连续两轮冻结 eval 下降，已停训",
                        "gate": gate}

        frozen_grams: set[str] = set()
        frozen = ROOT / "eval" / "eval_frozen_v1.jsonl"
        if frozen.is_file():
            for line in frozen.read_text("utf-8").splitlines():
                if line.strip():
                    s = "".join(str(json.loads(line).get("text", "")).split()).lower()
                    frozen_grams |= {s[i:i + 8] for i in range(max(0, len(s) - 8 + 1))}

        def _clean(text: str) -> bool:
            s = "".join(text.split()).lower()
            return not ({s[i:i + 8] for i in range(max(0, len(s) - 8 + 1))} & frozen_grams)

        good_ids = {id(r) for r in select_feedback(rows, role="good")}
        bad_ids = {id(r) for r in select_feedback(rows, role="bad")}
        good = [r for r in rows if id(r) in good_ids and _clean(str(r.get("text", "")))]
        bad = [r for r in rows if id(r) in bad_ids and _clean(str(r.get("text", "")))]

        # 1) 好样本 → quality.jsonl（兼容既有训练）
        target = ROOT / "output" / "labels" / "quality.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        seen = set()
        if target.is_file():
            for line in target.read_text("utf-8").splitlines():
                if line.strip():
                    seen.add(hashlib.sha256(json.loads(line)["text"].encode()).hexdigest()[:16])

        from contracts import guard

        added = 0
        with target.open("a", encoding="utf-8") as handle:
            for row in good:
                key = hashlib.sha256(row["text"].encode()).hexdigest()[:16]
                if key in seen:
                    continue
                record = {"text": row["text"], "label": "good", "source": "pipeline_accept",
                          "at": time.strftime("%Y-%m-%d %H:%M:%S")}
                guard("label", record)
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                seen.add(key)
                added += 1

        # 2) 偏好对 → preferences.jsonl（供 DPO）
        pref_path = ROOT / "output" / "labels" / "preferences.jsonl"
        pairs = 0
        if good and bad:
            bad_pool = sorted(bad, key=lambda r: float(r.get("p_good") or 0))[:max(1, len(bad) // 2)]
            seen_pairs = set()
            if pref_path.is_file():
                for line in pref_path.read_text("utf-8").splitlines():
                    if line.strip():
                        item = json.loads(line)
                        seen_pairs.add((hashlib.sha256(str(item.get("chosen", "")).encode()).hexdigest()[:16],
                                        hashlib.sha256(str(item.get("rejected", "")).encode()).hexdigest()[:16]))
            with pref_path.open("a", encoding="utf-8") as handle:
                for index, chosen in enumerate(good):
                    rejected = bad_pool[index % len(bad_pool)]
                    pair_key = (hashlib.sha256(chosen["text"].encode()).hexdigest()[:16],
                                hashlib.sha256(rejected["text"].encode()).hexdigest()[:16])
                    if pair_key in seen_pairs or chosen["text"] == rejected["text"]:
                        continue
                    record = {
                        "prompt": str(chosen.get("seed") or chosen.get("template") or ""),
                        "chosen": chosen["text"],
                        "rejected": rejected["text"],
                        "reason": f"accept(p_good={chosen.get('p_good')}) vs reject(p_good={rejected.get('p_good')})",
                        "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    }
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                    seen_pairs.add(pair_key)
                    pairs += 1

        return {"accepted": len(good), "added": added, "preference_pairs": pairs,
                "rejected_pool": len(bad), "frozen_eval_filtered": True}

    def _stage_evolve(self, params: dict):
        return self.ctx.evolve.step()

    def _stage_span(self, params: dict):
        return self.ctx.span.check_file(str(self.ctx.write.root / "零件库" / "02-制度型零件.md"))

    def _stage_annotate(self, params: dict):
        """对最新一批产物做 L1 切分 + L2 标注，输出结构统计。

        **默认关**（`config.annotate.enabled`）。关着时返回 skipped、零开销；
        开着才真正跑。provider 由 `config.annotate.pos` 决定：
        `rule`（零依赖）/ `hanlp` / `ltp`（需自装，未装会明确报错而不是静默降级）。
        """
        spec = (self.config.get("annotate") or {})
        if not spec.get("enabled"):
            return {"skipped": "annotate 关闭（config.annotate.enabled）"}

        from paixu.textpipe.provider import available_providers, get_provider, run_provider
        from paixu.textpipe.segment import build_document, verify_spans

        name = spec.get("pos", "rule")
        info = available_providers().get(name)
        if info is None or not info.available:
            return {"skipped": f"provider {name} 不可用",
                    "reason": (info.reason if info else "未注册"),
                    "可选": sorted(available_providers())}

        files = sorted(self._archive_dir().glob("*.jsonl"))[-1:]
        if not files:
            return {"skipped": "没有产物可标注"}
        rows = [json.loads(line) for line in files[0].read_text("utf-8").splitlines()
                if line.strip()]
        if not rows:
            return {"skipped": "产物为空"}

        provider = get_provider(name)
        pos_counts: dict[str, int] = {}
        chunk_counts: dict[str, int] = {}
        problems: list[str] = []
        splits = skipped = sentences = clauses = tokens = 0

        for row in rows:
            document = build_document(row.get("text", ""))
            stats = run_provider(document, provider)
            splits += stats["splits"]
            skipped += stats["skipped"]
            problems.extend(verify_spans(document))
            structure = document.stats()
            sentences += structure["sentences"]
            clauses += structure["clauses"]
            for sentence in document.sentences():
                for clause in sentence.clauses:
                    for token in clause.tokens:
                        tokens += 1
                        pos_counts[token.pos or "UNK"] = pos_counts.get(token.pos or "UNK", 0) + 1
                for chunk in sentence.chunks:
                    chunk_counts[chunk.kind] = chunk_counts.get(chunk.kind, 0) + 1

        unknown = pos_counts.get("UNK", 0)
        unknown_rate = round(unknown / tokens, 4) if tokens else 0.0
        result = {
            "provider": name,
            "items": len(rows),
            "sentences": sentences,
            "clauses": clauses,
            "tokens": tokens,
            "pos": dict(sorted(pos_counts.items(), key=lambda kv: -kv[1])),
            "chunks": chunk_counts,
            "splits": splits,
            "skipped_fragments": skipped,
            "span_problems": problems[:5],
            "unk_rate": unknown_rate,
        }
        # 规则版的覆盖高度依赖词表与语料是否同域。实测：gold 1.5%、正文 40.2%、产物 46.5%。
        # 超过阈值必须明说「标签不可信」，否则下游会把 UNK 当成「模型认为是名词」。
        if unknown_rate > UNK_WARN:
            result["warning"] = (
                f"UNK 占 {unknown_rate:.1%}（阈值 {UNK_WARN:.0%}）：当前语料超出 "
                f"{name} 的词表覆盖，标签不可信。要么扩词表，要么换 provider。")
        return result

    def stages_map(self) -> dict:
        """stage 名 → 实现。顺序由 STAGE_SPECS 决定，不靠字典序。"""
        return {
            "scan": self._stage_scan,
            "generate": self._stage_generate,
            "annotate": self._stage_annotate,
            "check": self._stage_check,
            "gate": self._stage_gate,
            "train": self._stage_train,
            "eval": self._stage_eval,
            "review": self._stage_review,
            "select": self._stage_select,
            "adopt": self._stage_adopt,
            "feedback": self._stage_feedback,
            "evolve": self._stage_evolve,
            "span": self._stage_span,
        }

    def _run(self, n: int = 5, seed: int = 1, resume: bool = False,
             only: list[str] | None = None) -> dict:
        known = self.stage_names()
        if only:
            unknown = [name for name in only if name not in known]
            if unknown:
                raise ValueError(f"未知 stage：{unknown}（可用：{'/'.join(known)}）")
        fingerprint = self._fingerprint(n, seed)
        previous = {}
        # 只跑部分 stage 时必须沿用已有 state：否则 --stage eval 会把其他 stage 的记录抹掉。
        if (resume or only) and (self.out / "state.json").is_file():
            previous = json.loads((self.out / "state.json").read_text("utf-8"))
            if not only and previous.get("fingerprint") != fingerprint:
                previous = {}
        state = previous or {"run_id": time.strftime("%Y%m%d-%H%M%S"), "stages": {},
                             "ok": False, "fingerprint": fingerprint}
        stages = [(name, (lambda fn=fn: fn({"n": n, "seed": seed})))
                  for name, fn in self.stages_map().items()]
        for name, fn in stages:
            if only and name not in only:
                continue
            input_hash = self._input_hash(name, n, seed)
            previous = state.get("stages", {}).get(name, {})
            if resume and previous.get("ok") and previous.get("input_hash") == input_hash:
                previous["status"] = "skipped"
                state["stages"][name] = previous
                continue
            started_at = time.strftime("%H:%M:%S")
            clock = time.perf_counter()
            try:
                with self.tracer.span(f"pipeline.{name}", "step",
                                      **{"stage": name, "run_id": state["run_id"]}) as span:
                    result = fn()
                    span.set(**{"stage.ok": True, "stage.ms": round((time.perf_counter() - clock) * 1000, 1)})
                state["stages"][name] = {
                    "status": "ok", "ok": True, "result": result,
                    "started": started_at, "ended": time.strftime("%H:%M:%S"),
                    "input_hash": input_hash,
                    "ms": round((time.perf_counter() - clock) * 1000, 1),
                }
            except Exception as exc:  # noqa: BLE001
                # span 已经在 with 块里按异常自动标 error（Tracer 的实现），这里只记 state
                state["stages"][name] = {
                    "status": "failed", "ok": False, "error": str(exc)[:300],
                    "started": started_at, "ended": time.strftime("%H:%M:%S"),
                    "input_hash": input_hash,
                    "ms": round((time.perf_counter() - clock) * 1000, 1),
                }
                self._save(state)
                return state
            self._save(state)
        # 只跑部分 stage 时不改全局 ok：局部成功不等于全链通过。
        if only:
            state["partial"] = sorted(only)
        else:
            state["ok"] = True
            state.pop("partial", None)
        self._save(state)
        return state
