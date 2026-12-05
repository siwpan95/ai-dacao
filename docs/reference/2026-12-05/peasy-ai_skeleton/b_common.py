"""b_common.py — B 版共用训练器：HF Transformers + Trainer + PEFT/LoRA。

只回答一个问题：同一份数据、同一套检查项，成熟栈跑出来是什么样？
它不进入 peasy-ai 生产路径，只做对照基线与调试标尺。
"""
import os
import torch
from transformers import (
    AutoTokenizer, AutoModelForCausalLM, TrainingArguments, Trainer,
    DataCollatorForSeq2Seq, BitsAndBytesConfig,
)


def run(*, base, out, bs, acc, seq, epochs=3, max_steps=-1,
        lr=1e-4, load4bit=False, cpu_smoke=False):
    cuda = torch.cuda.is_available()
    bf16 = cuda and torch.cuda.is_bf16_supported()
    fp16 = cuda and not bf16

    tok = AutoTokenizer.from_pretrained(base, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    # peasy-ai 接入点：把 added_tokens 并进底座词表（对应 v1.14.1 的修法）
    tok.add_tokens(["<intent>", "</intent>", "<slot>", "</slot>"])

    kw = dict(torch_dtype=torch.bfloat16 if bf16 else (torch.float16 if fp16 else torch.float32))
    if load4bit:
        kw = dict(quantization_config=BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.bfloat16 if bf16 else torch.float16,
            bnb_4bit_use_double_quant=True), device_map={"": 0})
    model = AutoModelForCausalLM.from_pretrained(base, trust_remote_code=True, **kw)
    model.resize_token_embeddings(len(tok))  # 新增 token 的行是随机初始化
    model.tie_weights()                      # resize 后要再 tie 一次

    from peft import LoraConfig, get_peft_model
    if load4bit:
        from peft import prepare_model_for_kbit_training
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    else:
        # gradient_checkpointing + LoRA 的必需项，否则输入不参与梯度
        model.enable_input_require_grads()
    model = get_peft_model(model, LoraConfig(
        r=16, lora_alpha=32, lora_dropout=0.05, bias="none", task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj"]))  # 换底座需核对模块名
    model.print_trainable_parameters()

    def synth(n):
        return [{"prompt": f"用户{q}查询订单{1000 + q}状态。\n",
                 "completion": f"<intent>query_order</intent>订单已完成。"}
                for q in range(n)]

    bos = tok.bos_token_id if tok.bos_token_id is not None else tok.eos_token_id

    def enc(r):
        p = tok(r["prompt"], add_special_tokens=False)["input_ids"][:seq // 2]
        c = tok(r["completion"], add_special_tokens=False)["input_ids"][:max(1, seq // 2 - 1)]
        c = c + [tok.eos_token_id]
        ids = [bos] + p + c
        # prompt 与 bos 不参与 loss；pad 由 collator 填 -100
        return {"input_ids": ids, "attention_mask": [1] * len(ids),
                "labels": [-100] * (1 + len(p)) + c}

    ds = [enc(r) for r in synth(64 if cpu_smoke else 512)]
    coll = DataCollatorForSeq2Seq(tok, padding=True, label_pad_token_id=-100,
                                  return_tensors="pt")

    args = TrainingArguments(
        output_dir=out, per_device_train_batch_size=bs,
        gradient_accumulation_steps=acc, num_train_epochs=epochs, max_steps=max_steps,
        learning_rate=lr, lr_scheduler_type="cosine", warmup_ratio=0.03,
        logging_steps=10, save_steps=100, save_total_limit=2,
        bf16=bf16, fp16=fp16, gradient_checkpointing=True,
        gradient_checkpointing_kwargs={"use_reentrant": False},
        optim="adamw_torch", max_grad_norm=1.0, seed=3407, report_to="none",
        remove_unused_columns=False,
    )
    trainer = Trainer(model=model, args=args, train_dataset=ds, data_collator=coll)
    trainer.train(resume_from_checkpoint=os.environ.get("RESUME") or None)

    final = os.path.join(out, "final")
    trainer.model.save_pretrained(final)   # 保存的是 LoRA adapter
    tok.save_pretrained(final)

    # 最小生成验证：必须从 adapter 目录用 AutoPeftModel 加载，
    # 直接把 adapter 目录喂给 pipeline 会因缺底座 config 而失败。
    from peft import AutoPeftModelForCausalLM
    load_kw = {"device_map": "auto"} if (cuda and load4bit) else {}
    m = AutoPeftModelForCausalLM.from_pretrained(final, **load_kw)
    if cuda and not load4bit:
        m = m.to("cuda")
    t2 = AutoTokenizer.from_pretrained(final)
    target = next(m.parameters()).device
    inputs = {k: v.to(target) for k, v in
              t2("用户7查询订单1007状态。\n", return_tensors="pt").items()}
    m.eval()
    with torch.no_grad():
        o = m.generate(**inputs, max_new_tokens=32, do_sample=False,
                       pad_token_id=t2.pad_token_id)
    print("生成:", t2.decode(o[0], skip_special_tokens=True))
