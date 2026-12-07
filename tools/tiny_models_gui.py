#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tkinter 小工具：直接加载本地模型（不启服务、不 subprocess）。

    .venv-swift/Scripts/python.exe tools/tiny_models_gui.py

为什么用 .venv-swift：仓库 .venv 的 Python 没有 tkinter；.venv-swift 同时带
tkinter 9.0 与 torch 2.13+cu126，能直接 in-process 加载 char-GPT、quality pkl
和 ms-swift 的 HF/LoRA 模型。

三个页签：
- 生成式 LM：扫描 output/lm/**/gpt-*.pt，选模型 → 输入 prompt → 采样。
- HF / LoRA：类型下拉支持 chat / embedding / rerank / ner / spell，
  另预留 image / audio / ocr / tts（当前无模型，不报错）。
- 质量判定：加载 output/models/peasy，做 classify / route / manifest。

路径口径：仓内路径由 __file__ 推导；模型库根按 AI_DACAO_HF_ROOT 覆盖，
默认取仓库父级的父级下的 _models（当前布局即 G:/_models）。peasy-ai 按
PEASY_SRC / 同级仓 / 约定位置解析。args.json 里的旧路径 G:\\repos\\_models
不采信，底座一律显式传入。
"""
from __future__ import annotations

import hashlib
import json
import os
import queue
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any

import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "packages" / "paixu"))

LM_ROOT = ROOT / "output" / "lm"
QUALITY_DIR = ROOT / "output" / "models" / "peasy"
CORPUS_PATH = LM_ROOT / "corpus.npy"


def hf_root() -> Path:
    """模型库根：可由 AI_DACAO_HF_ROOT 覆盖，默认 <repo>/../.. / _models。"""
    env = os.environ.get("AI_DACAO_HF_ROOT", "").strip()
    if env:
        return Path(env).expanduser()
    return ROOT.parent.parent / "_models"


def resolve_peasy_src(explicit: str | None = None) -> Path | None:
    candidates: list[Path] = []
    env = os.environ.get("PEASY_SRC", "").strip()
    if env:
        candidates.append(Path(env).expanduser())
    if explicit and explicit.strip():
        candidates.append(Path(explicit).expanduser())
    candidates.append(ROOT.parent / "peasy-ai" / "src")
    for path in candidates:
        if (path / "easy_ai" / "quality" / "facade.py").is_file():
            return path.resolve()
    return None


_CORPUS: Any = None


def get_corpus() -> Any:
    global _CORPUS
    if _CORPUS is None and CORPUS_PATH.is_file():
        import numpy as np

        _CORPUS = np.load(CORPUS_PATH)
    return _CORPUS


def discover_lm() -> list[dict[str, str]]:
    """只读取 checkpoint 元数据，mmap 打开，不把权重读进内存。"""
    import torch

    rows: list[dict[str, str]] = []
    for path in sorted(LM_ROOT.glob("**/gpt-*.pt")):
        rel = path.relative_to(LM_ROOT).as_posix()
        try:
            payload = torch.load(path, map_location="cpu", weights_only=False, mmap=True)
            cfg = payload["config"]
            params = float(payload.get("params", 0))
            label = (
                f"{rel}  |  {cfg['n_layer']}L/{cfg['n_embd']}D/"
                f"ctx{cfg['ctx']}  |  {params / 1e6:.1f}M  |  step {payload.get('step')}"
            )
        except Exception as exc:  # 单个坏文件不能挡住列表
            label = f"{rel}  |  读取失败: {exc}"
        rows.append({"label": label, "path": str(path)})
    if not rows:
        rows.append({"label": "（未找到 checkpoint）", "path": ""})
    return rows


def load_lm(checkpoint: str, device_pref: str) -> dict[str, Any]:
    """按 sample_lm.py 同口径加载：词表哈希断言 + id 映射 + eos 处理。"""
    import torch
    from paixu.textgen.tokenizer import Tokenizer
    from train_lm import GPT

    path = Path(checkpoint)
    payload = torch.load(path, map_location="cpu", weights_only=False)
    cfg = payload["config"]

    vocab_path = Path(payload.get("vocab_path", ""))
    if not vocab_path.is_file():
        raise RuntimeError(f"checkpoint 记录的词表不存在：{vocab_path}")
    saved_sha = str(payload.get("vocab_sha256", ""))
    if saved_sha:
        current = hashlib.sha256(vocab_path.read_bytes()).hexdigest()
        if current != saved_sha:
            raise RuntimeError(
                f"词表哈希不符：checkpoint 记录 {saved_sha[:16]}...，"
                f"当前 {current[:16]}...，拒绝加载（id 映射会整体错位）"
            )

    new_to_old = payload["new_to_old"]
    old_to_new = {int(old): int(new) for new, old in new_to_old.items()}

    model = GPT(
        int(cfg["vocab"]), int(cfg["n_layer"]), int(cfg["n_head"]),
        int(cfg["n_embd"]), int(cfg["ctx"]), float(cfg.get("dropout", 0.0)),
    )
    model.load_state_dict(payload["state_dict"])
    model.eval()

    if device_pref == "cuda" and torch.cuda.is_available():
        device = "cuda"
    elif device_pref == "cpu":
        device = "cpu"
    else:
        device = "cuda" if torch.cuda.is_available() else "cpu"
    model.to(device)

    tokenizer = Tokenizer(str(vocab_path))
    meta_path = path.parent.parent / "meta.json"
    if not meta_path.is_file():
        meta_path = path.parent / "meta.json"
    eos_new = None
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        eos_old = meta.get("eos")
        if eos_old is not None:
            eos_new = old_to_new.get(int(eos_old))

    return {
        "model": model,
        "tokenizer": tokenizer,
        "device": device,
        "config": cfg,
        "params": float(payload.get("params", 0)),
        "step": payload.get("step"),
        "new_to_old": new_to_old,
        "old_to_new": old_to_new,
        "eos_new": eos_new,
    }


def sample_texts(
    entry: dict[str, Any], prompt: str, count: int, tokens: int,
    temperature: float, top_k: int, seed: int,
) -> str:
    import numpy as np
    import torch

    tokenizer = entry["tokenizer"]
    old_to_new = entry["old_to_new"]
    new_to_old = entry["new_to_old"]
    model = entry["model"]

    np.random.seed(seed)
    seed_ids = [] if not prompt.strip() else [
        int(old_to_new[int(t)]) for t in tokenizer.encode(prompt) if int(t) in old_to_new
    ]

    lines: list[str] = []
    for index in range(count):
        torch.manual_seed(seed + index)
        if seed_ids:
            start = seed_ids
        else:
            corpus = get_corpus()
            if corpus is not None and len(corpus) > 8:
                begin = int(np.random.randint(0, len(corpus) - 8))
                start = [
                    int(old_to_new[int(t)]) for t in corpus[begin:begin + 6]
                    if int(t) in old_to_new
                ] or [0]
            else:
                start = [0]
        idx = torch.tensor([start], device=entry["device"])
        produced = model.sample(idx, int(tokens), float(temperature), int(top_k), entry["eos_new"])
        ids = [new_to_old[int(t)] for t in produced[0].tolist() if int(t) in new_to_old]
        text = tokenizer.decode(ids).strip()
        lines.append(f"[{index + 1}] {text[:1000]}")
    return "\n\n".join(lines)


MODEL_KINDS = ["chat", "embedding", "rerank", "ner", "spell", "image", "audio", "ocr", "tts"]
TASK_HINTS: dict[str, str] = {
    "embedding": "向量：末 token 池化 + L2 归一；可选 query/document 指令前缀",
    "rerank": "打分：主文本框填 query，第二文本框填 document，输出 yes/no 概率",
    "ner": "实体抽取：领域模型，通用文本可能低置信度",
    "spell": "逐字 MASK 纠错：最多处理前 80 字，输出疑似错字",
    "image": "暂未发现图像模型（预留类型）",
    "audio": "暂未发现音频模型（预留类型）",
    "ocr": "暂未发现 OCR 模型（预留类型）",
    "tts": "暂未发现语音合成模型（预留类型）",
}


def discover_hf(kind: str = "chat") -> list[dict[str, str]]:
    """按类型扫描模型库；底座路径一律显式绑定，不采信 args.json 里的旧路径。"""
    root = hf_root()
    rows: list[dict[str, str]] = []
    merged = root / "merged"
    modelscope = root / "modelscope"

    if kind == "chat":
        if merged.is_dir():
            for path in sorted(merged.iterdir()):
                if path.is_dir() and (path / "config.json").is_file():
                    rows.append({
                        "label": f"[merged] {path.relative_to(root).as_posix()}",
                        "path": str(path), "base": str(path), "adapter": "", "kind": kind,
                    })
        raw_base = modelscope / "Qwen__Qwen3-4B-Instruct-2507"
        if raw_base.is_dir() and (raw_base / "config.json").is_file():
            rows.append({
                "label": "[base]   modelscope/Qwen__Qwen3-4B-Instruct-2507",
                "path": str(raw_base), "base": str(raw_base), "adapter": "", "kind": kind,
            })
        runs = root / "runs"
        if runs.is_dir():
            seen: set[str] = set()
            for path in sorted(runs.glob("**/checkpoint-*")):
                if not (path / "adapter_model.safetensors").is_file():
                    continue
                resolved = str(path.resolve())
                if resolved in seen:
                    continue
                seen.add(resolved)
                recorded = ""
                cfg_path = path / "adapter_config.json"
                if cfg_path.is_file():
                    try:
                        recorded = str(json.loads(cfg_path.read_text(encoding="utf-8")).get(
                            "base_model_name_or_path", ""))
                    except Exception:
                        pass
                base = merged / "sft-v2-213" if "merged" in recorded else raw_base
                rows.append({
                    "label": f"[lora]   {path.relative_to(root).as_posix()}  ->  {base.name}",
                    "path": str(path), "base": str(base), "adapter": str(path), "kind": kind,
                })
    elif kind in ("embedding", "rerank", "ner", "spell"):
        pattern = {
            "embedding": "embedding", "rerank": "reranker",
            "ner": "raner", "spell": "macbert",
        }[kind]
        if modelscope.is_dir():
            for path in sorted(modelscope.iterdir()):
                if path.is_dir() and pattern in path.name.lower() and (path / "config.json").is_file():
                    rows.append({
                        "label": f"[{kind}]  {path.name}",
                        "path": str(path), "base": str(path), "adapter": "", "kind": kind,
                    })
    else:
        rows.append({
            "label": f"（{kind} 类型暂无模型）",
            "path": "", "base": "", "adapter": "", "kind": kind,
        })

    if not rows:
        rows.append({
            "label": f"（{kind} 类型未发现模型）",
            "path": "", "base": "", "adapter": "", "kind": kind,
        })
    return rows


def load_hf_engine(base: str, adapter: str) -> Any:
    """按训练时口径加载：qwen3_nothinking + 4bit bnb（非 merged 底座）。"""
    from swift.infer_engine import TransformersEngine

    kwargs: dict[str, Any] = {
        "template_type": "qwen3_nothinking",
        "model_type": "qwen3",
        "device_map": "auto",
    }
    if adapter:
        kwargs["adapters"] = [adapter]
    # merged/sft-v2-213 的 config.json 自带 bnb 4bit 配置；ModelScope 原始
    # 快照没有，需要显式给，否则 4B bf16 会挤爆 12GB 卡。
    if "merged" not in Path(base).parts:
        import torch
        from transformers import BitsAndBytesConfig

        kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.bfloat16,
            bnb_4bit_use_double_quant=True,
        )
    return TransformersEngine(base, **kwargs)


def chat_hf(engine: Any, message: str, max_tokens: int, temperature: float,
            top_p: float, seed: int) -> str:
    from swift.infer_engine import InferRequest, RequestConfig

    req = InferRequest(messages=[{"role": "user", "content": message}])
    out = engine.infer([req], RequestConfig(
        max_tokens=int(max_tokens), temperature=float(temperature),
        top_p=float(top_p), seed=int(seed), stream=False,
    ))[0]
    return str(out.choices[0].message.content or "")


def load_task_model(kind: str, path: str) -> dict[str, Any]:
    """加载非生成式模型：embedding / rerank / ner / spell。"""
    import torch
    from transformers import (
        AutoModel, AutoModelForCausalLM, AutoModelForMaskedLM, AutoTokenizer, pipeline,
    )

    if kind == "embedding":
        tokenizer = AutoTokenizer.from_pretrained(path)
        model = AutoModel.from_pretrained(path, dtype=torch.bfloat16, device_map="auto").eval()
    elif kind == "rerank":
        tokenizer = AutoTokenizer.from_pretrained(path, padding_side="left")
        model = AutoModelForCausalLM.from_pretrained(path, dtype=torch.bfloat16, device_map="auto").eval()
    elif kind == "ner":
        tokenizer = None
        model = pipeline(
            "ner", model=path, tokenizer=path, aggregation_strategy="simple",
            device=0 if torch.cuda.is_available() else -1,
        )
    elif kind == "spell":
        tokenizer = AutoTokenizer.from_pretrained(path)
        model = AutoModelForMaskedLM.from_pretrained(path, dtype=torch.float32, device_map="auto").eval()
    else:
        raise RuntimeError(f"未实现的模型类型：{kind}")
    return {"kind": kind, "path": path, "model": model, "tokenizer": tokenizer}


def run_task(entry: dict[str, Any], message: str, document: str, role: str) -> str:
    import torch
    import torch.nn.functional as F

    kind = entry["kind"]
    model = entry["model"]
    tokenizer = entry["tokenizer"]

    if kind == "embedding":
        instruction = "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:"
        text = (instruction if role == "query" else "") + message
        x = tokenizer(text, return_tensors="pt", truncation=True, max_length=512).to(model.device)
        hidden = model(**x).last_hidden_state
        last = x["attention_mask"].sum(1) - 1
        vector = hidden[torch.arange(hidden.size(0)), last].detach().float()
        vector = F.normalize(vector, p=2, dim=-1)[0]
        preview = [round(float(v), 4) for v in vector[:16]]
        return f"dim={len(vector)}\nnorm={float(vector.norm()):.4f}\nrole={role}\nfirst16={preview}"

    if kind == "rerank":
        prefix = (
            "<|im_start|>system\nJudge whether the Document meets the requirements based on "
            "the Query and the Instruct provided. Note that the answer can only be "
            "\"yes\" or \"no\".<|im_end|>\n<|im_start|>user\n"
        )
        suffix = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
        body = (
            "<Instruct>: Given a web search query, retrieve relevant passages that answer the query\n"
            f"<Query>: {message}\n<Document>: {document}"
        )
        ids = tokenizer.encode(prefix + body, add_special_tokens=False)
        ids += tokenizer.encode(suffix, add_special_tokens=False)
        x = tokenizer.pad({"input_ids": [ids]}, padding=True, return_tensors="pt").to(model.device)
        logits = model(**x).logits[:, -1, :]
        yes = tokenizer.convert_tokens_to_ids("yes")
        no = tokenizer.convert_tokens_to_ids("no")
        score = torch.softmax(torch.stack([logits[:, no], logits[:, yes]], 1), dim=1)[:, 1].detach()
        return f"score={float(score[0]):.4f}\nquery={message}\ndocument={document[:120]}"

    if kind == "ner":
        rows = []
        for item in model(message):
            rows.append({
                "entity": item.get("entity_group", ""),
                "word": item.get("word", ""),
                "score": round(float(item.get("score", 0)), 4),
            })
        return json.dumps(rows, ensure_ascii=False, indent=2)

    if kind == "spell":
        fixes: list[dict[str, str]] = []
        for index, char in enumerate(message[:80]):
            masked = message[:index] + tokenizer.mask_token + message[index + 1:]
            x = tokenizer(masked, return_tensors="pt").to(model.device)
            position = (x["input_ids"][0] == tokenizer.mask_token_id).nonzero().flatten()[0]
            logits = model(**x).logits[0, position]
            top = torch.topk(logits, 1).indices[0].item()
            predicted = tokenizer.decode([top]).strip()
            if predicted and predicted != char and predicted != "[UNK]":
                fixes.append({"pos": str(index), "orig": char, "pred": predicted})
        return json.dumps({"text": message, "fixes": fixes}, ensure_ascii=False, indent=2)

    raise RuntimeError(f"未实现的模型类型：{kind}")


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("ai-dacao · tiny models")
        self.geometry("1000x700")
        self.minsize(860, 580)

        self.msg_queue: queue.Queue[tuple[str, bool, dict[str, Any]]] = queue.Queue()
        self.lm_cache: dict[tuple[str, str], dict[str, Any]] = {}
        self.quality_cache: dict[tuple[str, str], Any] = {}
        self.hf_cache: dict[tuple[str, str], Any] = {}
        self.task_cache: dict[tuple[str, str], dict[str, Any]] = {}
        self.lm_rows: list[dict[str, str]] = []
        self.hf_rows: list[dict[str, str]] = []
        self.busy = False

        self._build_lm_tab()
        self._build_quality_tab()
        self._build_hf_tab()
        self._refresh_models()
        self._refresh_hf()
        self.after(120, self._poll)

    # ---------------- UI ----------------
    def _build_lm_tab(self) -> None:
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=8, pady=8)
        tab = ttk.Frame(nb)
        nb.add(tab, text="生成式 LM")
        self.nb = nb

        row0 = ttk.Frame(tab)
        row0.pack(fill="x", padx=10, pady=(10, 4))
        ttk.Label(row0, text="模型：").pack(side="left")
        self.lm_combo = ttk.Combobox(row0, state="readonly", width=92)
        self.lm_combo.pack(side="left", fill="x", expand=True, padx=4)
        ttk.Button(row0, text="刷新", command=self._refresh_models, width=8).pack(side="left")

        self.lm_info = ttk.Label(tab, text="", foreground="#555")
        self.lm_info.pack(fill="x", padx=10)

        row1 = ttk.Frame(tab)
        row1.pack(fill="x", padx=10, pady=6)
        ttk.Label(row1, text="提示词：").pack(side="left")
        self.prompt_var = tk.StringVar(value="他推开门")
        ttk.Entry(row1, textvariable=self.prompt_var).pack(side="left", fill="x", expand=True)

        row2 = ttk.Frame(tab)
        row2.pack(fill="x", padx=10, pady=4)
        fields = [
            ("条数", "count_var", "2", 1, 10),
            ("token", "tokens_var", "80", 1, 800),
            ("温度", "temp_var", "0.9", 0.1, 2.0),
            ("top_k", "topk_var", "40", 0, 1000),
            ("seed", "seed_var", "7", 0, 999999),
        ]
        for text, attr, default, lo, hi in fields:
            ttk.Label(row2, text=text).pack(side="left", padx=(6, 2))
            var = tk.StringVar(value=default)
            setattr(self, attr, var)
            if isinstance(lo, int) and isinstance(hi, int) and text in ("条数", "token", "top_k", "seed"):
                spin = tk.Spinbox(row2, from_=lo, to=hi, textvariable=var, width=7)
            else:
                spin = tk.Spinbox(row2, from_=lo, to=hi, increment=0.1, format="%.2f", textvariable=var, width=7)
            spin.pack(side="left")

        ttk.Label(row2, text="设备").pack(side="left", padx=(10, 2))
        self.device_var = tk.StringVar(value="auto")
        ttk.Combobox(
            row2, textvariable=self.device_var, state="readonly",
            values=["auto", "cuda", "cpu"], width=7,
        ).pack(side="left")

        row3 = ttk.Frame(tab)
        row3.pack(fill="x", padx=10, pady=6)
        self.gen_btn = ttk.Button(row3, text="生成", command=self._on_generate)
        self.gen_btn.pack(side="left")
        self.lm_status = ttk.Label(row3, text="就绪", foreground="#0a6")
        self.lm_status.pack(side="left", padx=12)

        self.lm_out = scrolledtext.ScrolledText(tab, wrap="word", height=20, font=("Consolas", 10))
        self.lm_out.pack(fill="both", expand=True, padx=10, pady=(2, 10))

    def _build_quality_tab(self) -> None:
        tab = ttk.Frame(self.nb)
        self.nb.add(tab, text="质量判定")

        paths = ttk.Frame(tab)
        paths.pack(fill="x", padx=10, pady=(10, 4))
        ttk.Label(paths, text="模型目录：").pack(side="left")
        self.q_dir_var = tk.StringVar(value=str(QUALITY_DIR))
        ttk.Entry(paths, textvariable=self.q_dir_var, width=62).pack(side="left", padx=4)
        ttk.Label(paths, text="peasy src：").pack(side="left", padx=(10, 2))
        detected = resolve_peasy_src()
        self.q_src_var = tk.StringVar(value=str(detected) if detected else "")
        ttk.Entry(paths, textvariable=self.q_src_var, width=42).pack(side="left", fill="x", expand=True)

        text_row = ttk.Frame(tab)
        text_row.pack(fill="x", padx=10, pady=6)
        ttk.Label(text_row, text="文本：").pack(side="left")
        self.q_text = tk.Text(text_row, height=4, wrap="word")
        self.q_text.pack(side="left", fill="x", expand=True)

        btn_row = ttk.Frame(tab)
        btn_row.pack(fill="x", padx=10, pady=6)
        self.q_classify_btn = ttk.Button(btn_row, text="classify", command=lambda: self._on_quality("classify"))
        self.q_classify_btn.pack(side="left")
        self.q_route_btn = ttk.Button(btn_row, text="route", command=lambda: self._on_quality("route"))
        self.q_route_btn.pack(side="left", padx=6)
        ttk.Button(btn_row, text="manifest", command=lambda: self._on_quality("manifest")).pack(side="left")
        ttk.Label(btn_row, text="accept").pack(side="left", padx=(14, 2))
        self.accept_var = tk.StringVar(value="")
        ttk.Entry(btn_row, textvariable=self.accept_var, width=7).pack(side="left")
        ttk.Label(btn_row, text="escalate").pack(side="left", padx=(8, 2))
        self.escalate_var = tk.StringVar(value="")
        ttk.Entry(btn_row, textvariable=self.escalate_var, width=7).pack(side="left")
        self.q_status = ttk.Label(btn_row, text="就绪", foreground="#0a6")
        self.q_status.pack(side="left", padx=12)

        self.q_out = scrolledtext.ScrolledText(tab, wrap="word", height=22, font=("Consolas", 10))
        self.q_out.pack(fill="both", expand=True, padx=10, pady=(2, 10))

    def _build_hf_tab(self) -> None:
        tab = ttk.Frame(self.nb)
        self.nb.add(tab, text="HF / LoRA")

        row0 = ttk.Frame(tab)
        row0.pack(fill="x", padx=10, pady=(10, 4))
        ttk.Label(row0, text="类型：").pack(side="left")
        self.hf_kind_var = tk.StringVar(value="chat")
        kind_combo = ttk.Combobox(
            row0, textvariable=self.hf_kind_var, state="readonly",
            values=MODEL_KINDS, width=10,
        )
        kind_combo.bind("<<ComboboxSelected>>", lambda event: self._on_hf_kind())
        kind_combo.pack(side="left", padx=(2, 8))
        ttk.Label(row0, text="模型：").pack(side="left")
        self.hf_combo = ttk.Combobox(row0, state="readonly", width=85)
        self.hf_combo.pack(side="left", fill="x", expand=True, padx=4)
        self.hf_combo.bind("<<ComboboxSelected>>", self._on_hf_selected)
        ttk.Button(row0, text="刷新", command=self._refresh_hf, width=8).pack(side="left")

        self.hf_info = ttk.Label(tab, text="", foreground="#555")
        self.hf_info.pack(fill="x", padx=10)

        row1 = ttk.Frame(tab)
        row1.pack(fill="x", padx=10, pady=6)
        ttk.Label(row1, text="消息：").pack(side="left")
        self.hf_text = tk.Text(row1, height=4, wrap="word")
        self.hf_text.insert("1.0", "中国的首都是哪里？")
        self.hf_text.pack(side="left", fill="x", expand=True)

        row_doc = ttk.Frame(tab)
        row_doc.pack(fill="x", padx=10, pady=(0, 6))
        ttk.Label(row_doc, text="文档(rerank)：").pack(side="left")
        self.hf_doc_text = tk.Text(row_doc, height=2, wrap="word")
        self.hf_doc_text.insert("1.0", "北京是中国的首都。")
        self.hf_doc_text.pack(side="left", fill="x", expand=True)

        row2 = ttk.Frame(tab)
        row2.pack(fill="x", padx=10, pady=4)
        fields = [
            ("max_tokens", "hf_tokens_var", "96", 1, 2048),
            ("温度", "hf_temp_var", "0.0", 0.0, 2.0),
            ("top_p", "hf_topp_var", "1.0", 0.0, 1.0),
            ("seed", "hf_seed_var", "7", 0, 999999),
        ]
        for text, attr, default, lo, hi in fields:
            ttk.Label(row2, text=text).pack(side="left", padx=(6, 2))
            var = tk.StringVar(value=default)
            setattr(self, attr, var)
            integer = text in ("max_tokens", "seed")
            if integer:
                spin = tk.Spinbox(row2, from_=int(lo), to=int(hi), textvariable=var, width=8)
            else:
                spin = tk.Spinbox(row2, from_=lo, to=hi, increment=0.1, format="%.2f",
                                  textvariable=var, width=8)
            spin.pack(side="left")

        ttk.Label(row2, text="向量角色").pack(side="left", padx=(10, 2))
        self.hf_role_var = tk.StringVar(value="query")
        ttk.Combobox(
            row2, textvariable=self.hf_role_var, state="readonly",
            values=["query", "document"], width=10,
        ).pack(side="left")

        row3 = ttk.Frame(tab)
        row3.pack(fill="x", padx=10, pady=6)
        self.hf_btn = ttk.Button(row3, text="发送", command=self._on_hf)
        self.hf_btn.pack(side="left")
        self.hf_status = ttk.Label(row3, text="就绪", foreground="#0a6")
        self.hf_status.pack(side="left", padx=12)

        self.hf_out = scrolledtext.ScrolledText(tab, wrap="word", height=20, font=("Consolas", 10))
        self.hf_out.pack(fill="both", expand=True, padx=10, pady=(2, 10))

    # ---------------- actions ----------------
    def _refresh_models(self) -> None:
        self.lm_status.config(text="扫描 checkpoint...")
        self.update_idletasks()
        try:
            self.lm_rows = discover_lm()
        except Exception as exc:
            self.lm_status.config(text=f"扫描失败：{exc}", foreground="#c00")
            return
        self.lm_combo["values"] = [row["label"] for row in self.lm_rows]
        preferred = next(
            (i for i, row in enumerate(self.lm_rows) if "a2best-20261207" in row["path"]),
            0,
        )
        self.lm_combo.current(preferred)
        self.lm_status.config(text=f"找到 {len(self.lm_rows)} 个 checkpoint", foreground="#0a6")

    def _hf_row(self) -> dict[str, str] | None:
        selected = self.hf_combo.get()
        return next((row for row in self.hf_rows if row["label"] == selected), None)

    def _on_hf_selected(self, event: Any = None) -> None:
        row = self._hf_row()
        if not row or not row["path"]:
            self.hf_info.config(text=TASK_HINTS.get(self.hf_kind_var.get(), ""))
            return
        kind = row.get("kind", "chat")
        if kind == "chat":
            label = "LoRA 适配器" if row["adapter"] else "HF 权重"
            detail = f"底座：{row['base']}"
            if row["adapter"]:
                detail += f"\n适配器：{row['adapter']}"
        else:
            label = kind
            detail = f"模型：{row['path']}\n{TASK_HINTS.get(kind, '')}"
        self.hf_info.config(text=f"{label} · {detail}")

    def _on_hf_kind(self) -> None:
        self._refresh_hf()

    def _refresh_hf(self) -> None:
        kind = self.hf_kind_var.get()
        self.hf_status.config(text=f"扫描 {kind}...", foreground="#c60")
        self.update_idletasks()
        try:
            self.hf_rows = discover_hf(kind)
        except Exception as exc:
            self.hf_status.config(text=f"扫描失败：{exc}", foreground="#c00")
            return
        self.hf_combo["values"] = [row["label"] for row in self.hf_rows]
        preferred = next((i for i, row in enumerate(self.hf_rows) if row["path"]), 0)
        self.hf_combo.current(preferred)
        self._on_hf_selected()
        count = sum(1 for row in self.hf_rows if row["path"])
        if count:
            self.hf_status.config(text=f"{kind}: {count} 个模型", foreground="#0a6")
        else:
            self.hf_status.config(text=f"{kind}: {TASK_HINTS.get(kind, '暂无模型')}", foreground="#c60")

    def _on_hf(self) -> None:
        row = self._hf_row()
        if not row or not row["path"]:
            messagebox.showwarning("没有模型", f"类型 {self.hf_kind_var.get()} 下没有可用模型", parent=self)
            return
        message = self.hf_text.get("1.0", "end").strip()
        if not message:
            messagebox.showwarning("缺少文本", "请输入要处理的内容", parent=self)
            return
        kind = row.get("kind", "chat")
        if kind == "chat":
            try:
                tokens = int(self.hf_tokens_var.get())
                temperature = float(self.hf_temp_var.get())
                top_p = float(self.hf_topp_var.get())
                seed = int(self.hf_seed_var.get())
            except ValueError:
                messagebox.showwarning("参数错误", "max_tokens / seed 需为整数，温度和 top_p 为小数", parent=self)
                return
            self._set_busy(True)
            self.hf_status.config(text="加载/推理中（首次约 1 分钟）...", foreground="#c60")
            threading.Thread(
                target=self._hf_worker,
                args=(row["base"], row["adapter"], message, tokens, temperature, top_p, seed),
                daemon=True,
            ).start()
        else:
            document = self.hf_doc_text.get("1.0", "end").strip()
            role = self.hf_role_var.get()
            self._set_busy(True)
            self.hf_status.config(text=f"{kind} 推理中（首次加载中）...", foreground="#c60")
            threading.Thread(
                target=self._task_worker,
                args=(kind, row["path"], message, document, role),
                daemon=True,
            ).start()

    def _hf_worker(self, base: str, adapter: str, message: str, tokens: int,
                   temperature: float, top_p: float, seed: int) -> None:
        started = time.time()
        try:
            key = (base, adapter)
            engine = self.hf_cache.get(key)
            loaded = engine is not None
            if engine is None:
                engine = load_hf_engine(base, adapter)
                self.hf_cache[key] = engine
            text = chat_hf(engine, message, tokens, temperature, top_p, seed)
            self.msg_queue.put(("hf", True, {
                "text": text,
                "loaded": loaded,
                "secs": time.time() - started,
                "base": base,
                "adapter": adapter,
            }))
        except Exception as exc:
            self.msg_queue.put(("hf", False, {
                "error": f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-700:]}",
            }))

    def _task_worker(self, kind: str, path: str, message: str,
                     document: str, role: str) -> None:
        started = time.time()
        try:
            key = (kind, path)
            entry = self.task_cache.get(key)
            loaded = entry is not None
            if entry is None:
                entry = load_task_model(kind, path)
                self.task_cache[key] = entry
            text = run_task(entry, message, document, role)
            self.msg_queue.put(("task", True, {
                "text": text,
                "loaded": loaded,
                "secs": time.time() - started,
                "kind": kind,
            }))
        except Exception as exc:
            self.msg_queue.put(("task", False, {
                "error": f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-700:]}",
            }))

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        for btn in (self.gen_btn, self.q_classify_btn, self.q_route_btn, self.hf_btn):
            btn.config(state=state)

    def _on_generate(self) -> None:
        selected = self.lm_combo.get()
        row = next((r for r in self.lm_rows if r["label"] == selected), None)
        if not row or not row["path"]:
            messagebox.showwarning("没有模型", "output/lm 下没有可用 checkpoint", parent=self)
            return
        try:
            count = int(self.count_var.get())
            tokens = int(self.tokens_var.get())
            temperature = float(self.temp_var.get())
            top_k = int(self.topk_var.get())
            seed = int(self.seed_var.get())
        except ValueError:
            messagebox.showwarning("参数错误", "条数 / token / top_k / seed 需为整数，温度为小数", parent=self)
            return

        self._set_busy(True)
        self.lm_status.config(text="加载/生成中...", foreground="#c60")
        threading.Thread(
            target=self._lm_worker,
            args=(row["path"], self.prompt_var.get(), count, tokens, temperature, top_k,
                  seed, self.device_var.get()),
            daemon=True,
        ).start()

    def _lm_worker(
        self, checkpoint: str, prompt: str, count: int, tokens: int,
        temperature: float, top_k: int, seed: int, device: str,
    ) -> None:
        started = time.time()
        try:
            key = (checkpoint, device)
            entry = self.lm_cache.get(key)
            loaded = entry is not None
            if entry is None:
                entry = load_lm(checkpoint, device)
                self.lm_cache[key] = entry
            text = sample_texts(entry, prompt, count, tokens, temperature, top_k, seed)
            self.msg_queue.put(("lm", True, {
                "text": text,
                "loaded": loaded,
                "secs": time.time() - started,
                "device": entry["device"],
                "params": entry["params"] / 1e6,
                "step": entry["step"],
            }))
        except Exception as exc:
            self.msg_queue.put(("lm", False, {
                "error": f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-700:]}",
            }))

    def _on_quality(self, action: str) -> None:
        try:
            accept = float(self.accept_var.get()) if self.accept_var.get().strip() else None
            escalate = float(self.escalate_var.get()) if self.escalate_var.get().strip() else None
        except ValueError:
            messagebox.showwarning("参数错误", "accept / escalate 需为小数", parent=self)
            return
        text = self.q_text.get("1.0", "end").strip()
        if action in ("classify", "route") and not text:
            messagebox.showwarning("缺少文本", "请先输入要判定的文本", parent=self)
            return
        self._set_busy(True)
        self.q_status.config(text="推理中...", foreground="#c60")
        threading.Thread(
            target=self._quality_worker,
            args=(action, text, self.q_dir_var.get(), self.q_src_var.get(), accept, escalate),
            daemon=True,
        ).start()

    def _quality_worker(
        self, action: str, text: str, model_dir: str, peasy_src: str,
        accept: float | None, escalate: float | None,
    ) -> None:
        started = time.time()
        try:
            src = resolve_peasy_src(peasy_src)
            if src is None:
                raise RuntimeError("找不到 peasy-ai 的 src：设 PEASY_SRC 或在页签里填写")
            if str(src) not in sys.path:
                sys.path.insert(0, str(src))
            from easy_ai.quality.facade import QualityService

            key = (model_dir, str(src))
            service = self.quality_cache.get(key)
            loaded = service is not None
            if service is None:
                service = QualityService(model_dir=model_dir)
                if not service.available:
                    raise RuntimeError(f"质量模型未就绪：{model_dir}")
                self.quality_cache[key] = service

            if action == "manifest":
                result: Any = service.manifest()
            elif action == "classify":
                result = service.classify(text)
            else:
                result = service.route(text, accept=accept, escalate=escalate)
            self.msg_queue.put(("quality", True, {
                "text": json.dumps(result, ensure_ascii=False, indent=2),
                "loaded": loaded,
                "secs": time.time() - started,
                "version": service.version,
            }))
        except Exception as exc:
            self.msg_queue.put(("quality", False, {
                "error": f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-700:]}",
            }))

    # ---------------- queue ----------------
    def _poll(self) -> None:
        try:
            while True:
                kind, ok, payload = self.msg_queue.get_nowait()
                self._set_busy(False)
                if kind == "lm":
                    if ok:
                        self.lm_out.delete("1.0", "end")
                        self.lm_out.insert("end", payload["text"])
                        state = "首次加载" if not payload["loaded"] else "缓存命中"
                        self.lm_status.config(
                            text=f"OK · {state} · {payload['device']} · "
                                 f"{payload['params']:.1f}M · step {payload['step']} · {payload['secs']:.1f}s",
                            foreground="#0a6",
                        )
                    else:
                        self.lm_status.config(text="失败", foreground="#c00")
                        self.lm_out.insert("end", "\n[错误] " + payload["error"] + "\n")
                        messagebox.showerror("生成失败", payload["error"], parent=self)
                elif kind == "quality":
                    if ok:
                        self.q_out.delete("1.0", "end")
                        self.q_out.insert("end", payload["text"])
                        state = "首次加载" if not payload["loaded"] else "缓存命中"
                        self.q_status.config(
                            text=f"OK · {state} · {payload['version']} · {payload['secs']:.2f}s",
                            foreground="#0a6",
                        )
                    else:
                        self.q_status.config(text="失败", foreground="#c00")
                        self.q_out.insert("end", "\n[错误] " + payload["error"] + "\n")
                        messagebox.showerror("判定失败", payload["error"], parent=self)
                else:
                    if ok:
                        self.hf_out.delete("1.0", "end")
                        self.hf_out.insert("end", payload["text"])
                        state = "首次加载" if not payload["loaded"] else "缓存命中"
                        self.hf_status.config(
                            text=f"OK · {state} · {payload['secs']:.1f}s",
                            foreground="#0a6",
                        )
                    else:
                        self.hf_status.config(text="失败", foreground="#c00")
                        self.hf_out.insert("end", "\n[错误] " + payload["error"] + "\n")
                        messagebox.showerror("HF 推理失败", payload["error"], parent=self)
        except queue.Empty:
            pass
        self.after(120, self._poll)


if __name__ == "__main__":
    App().mainloop()
