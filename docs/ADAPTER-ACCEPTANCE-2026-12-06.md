# AI 增强落地验收（2026-12-06，@DESKTOP-8RSV60V）

> 承接 peasy-ai `ENHANCEMENT-PLAN-2026-12-06.md` 的 A/B/C 三阶段。本文记 **B1 / C1 / C2** 实测；
> A 阶段（hf_local embed/rerank）见 peasy-ai `docs/MODEL-USAGE-GUIDE.md` §2.5 与提交 `b0dfc21`。

## B1 —— Qwen3-4B-Instruct-2507 本地部署（PASS）

- 环境：`G:\Python314`（Python 3.14.7 / torch 2.13.0+cu126 / transformers 5.15.1），
  **RTX 3060 12GB CUDA 可用**——正是 HANDOFF §2.3 的现役实测环境（不要新建 venv 装 CPU torch）。
- 模型：`Qwen/Qwen3-4B-Instruct-2507`（ModelScope safetensors 8GB，`G:\repos\_models\modelscope\...`）。
- 验证：`HFLocalProvider(mode=chat, dtype=float16)` 真生成，问“用一句话说明什么是神经网络的训练”
  → 回复内容正确（调整权重偏置、迭代优化、最小化误差）；36 tokens，383s（含 5m33s 权重加载）。
- 结论：**4B 在本机 GPU 可跑**；首次加载慢是磁盘→显存瓶颈，非推理慢。

## B2 —— ms-swift QLoRA 长文写作小样训练（PASS，管线验证口径）

- 环境：本机 python 基座的独立 venv `ai-dacao/.venv-swift`（`--system-site-packages` 共享
  torch 2.13+cu126 / transformers 5.15.1）+ ms-swift 4.6.1 + peft 0.20 + bitsandbytes 0.50.2。
- 配方：Qwen3-4B-Instruct-2507 本地快照 + `swift/longwriter-6k-filtered#64`，
  `--tuner_type lora --quant_method bnb --quant_bits 4 --lora_rank 8 --target_modules all-linear
  --max_length 2048 --num_train_epochs 2 --per_device_train_batch_size 1 --gradient_accumulation_steps 8`。
- 结果（exit=0，8m37s 含 4bit 加载）：**4 steps**，train_loss **2.212 → 2.084**，
  token_acc **0.5104 → 0.5319**；可训练参数 16.5M（0.74%）；checkpoint-4 落
  `G:\repos\_models\runs\longwriter-4b-qlora\v1-20261206-180029`（仓外，不入库）。
- **口径如实**：`max_length 2048` + `truncation_strategy=delete` 把 64 条长文样本滤到 **12 条有效**——
  本次是「QLoRA 管线在本机跑通」的验证，不是长文写作效果结论（官方 666 条 + `long-ce` +
  28672 max_length 的配方需更大显存，留待后续）。

## C1 —— MacBERT4CSC 审校 adapter（PASS）

- 模型：`Macadam/macbert4mdcspell_v2`（ModelScope，Apache-2.0，409MB）。
- 实现：`adapters/corrector_macbert.py` —— `CorrectorPort` 薄壳；零硬依赖惰性导入；
  env `MACBERT_CORRECT_DIR` 指模型目录；只做等长字级替换，阈值 0.7 防过纠。
- 验收：自造 50 条中文错字集（同音/形近 + 无错防过纠样本）：
  **TP=10 / FP=0 / FN=4 / TN=36 → precision 1.000 / recall 0.714 / F1 0.833**（阈值 0.75，通过）。
- 未修样本为边界个例（如“我们门一起去”）；**零过纠**（FP=0）是阈值策略的直接收益。

## C2 —— RaNER 设定实体抽取（adapter 可用，域外效果为零，不入库管线）

- 模型：`iic/nlp_raner_named-entity-recognition_chinese-base-finance`（ModelScope，Apache-2.0，409MB）。
- 实现：`adapters/ner_raner.py` —— modelscope pipeline 惰性导入；env `RANER_MODEL_DIR`。
- 域外自测：20 条小说句子（林川/北京地铁站、郭靖/襄阳城、史莱克学院…）→
  **0/20 抽出实体**。金融垂类模型对小说文本完全失效，与模型卡片「垂类域外衰减」声明一致。
- **结论（如实记账）**：按 ENHANCEMENT-PLAN §C2 判据「先自测 20 条再决定是否入库」——
  adapter 保留为可替换实现，但**不接入 ai-dacao 设定管理管线**；
  后续需换通用 NER 或少量标注微调（ms-swift NER 样例现成）再复测。

## 环境纪律（踩坑沉淀）

1. **本机 Python 就是 `G:\Python314`**（HANDOFF §2.3 基线）——不要新建 venv 装 CPU 版 torch。
   WorkBuddy 托管 python 与本机是两个环境；GPU 依赖必须落在本机解释器。
2. ms-swift 用**本机 python 基座的独立 venv**（`ai-dacao/.venv-swift`，`--system-site-packages`
   共享 torch/transformers），避免污染现役基线；bitsandbytes 单独补装。
3. ms-swift 4.6 对 Qwen3 **必须显式 `--model_type qwen3` 与 `--template qwen3_nothinking`**
   （两个 ValueError：model_type 多候选 qwen3/qwen3_emb/qwen3_reranker；
   template 多候选 qwen3/deepseek_r1/qwen3_thinking/…）。2507-Instruct 是 non-thinking 版本。
4. ModelScope 大文件下载**可能停在 `*.incomplete`**——`fetch_model.py` 完整性判据须含
   `*.safetensors` **与** `*.bin`，且排除 `.incomplete`；断点续传重跑即可补齐。
5. 长任务（模型下载 / swift 训练）走**显式 `run_in_background=true` 且 `timeout=600000`**——
   只开后台不传 timeout 会用默认 120s 把进程截断；8GB 下载实测 12m38s、QLoRA 训练实测 8m37s。

---
*验收：WorkBuddy 会话 2026-12-06-10-17-28；判据以本文件为准。*
