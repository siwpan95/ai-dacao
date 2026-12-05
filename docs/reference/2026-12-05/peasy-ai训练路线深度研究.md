# peasy-ai 训练路线深度研究

## 摘要

结论先行。第一，Gitee 上的 peasy-ai（siwpan98/peasy-ai，v1.14.1，MIT，导入名 easy_ai）目前是"文本质量路由 + 模型工具包"：AICore、pipeline、memory、intent、eval、matchers（Regex/Fuzzy/马尔科夫/神经网络）、responders 齐备，`textcnn.py` 是纯 numpy 手写 TextCNN，核心零依赖、可选 numpy/jieba/scikit-learn，README 与仓库结构中**没有 Transformer 主体和训练循环**[1]。最近提交"added_tokens 纳入 HF 词表，decode 跳过特殊 token"说明它已经踩到 tokenizer↔权重绑定的门口[1]。第二，按 Tokenizer／前向推理／微调／对齐／预训练五层台阶判断，用户已站稳第 1 层、在第 2 层边缘，缺的是"可求导的计算图 + loss + 优化器 + 训练循环"，不是 tokenizer。第三，主路线选 A（纯 PyTorch 手写循环）：它把 Embedding、Block、输出头、loss、优化器全部暴露成可逐层替换的自研组件；B（HF+PEFT/LoRA）只作 30 分钟内验证"数据→loss→checkpoint→生成"链路的对照与过渡。第四，显存量级（经验值/需实测）：自研 10–30M 小 GPT 全参训练 <1–14GB；7B LoRA(bf16) 约16–24GB，7B QLoRA(4bit) 约6GB 起[5][6]；全参 7B 混合精度仅模型状态就约112GB 以上[5]，个人硬件不可行。第五，真正卡住自研路线的不是代码而是数据与算力：Chinchilla 经验约 20×参数量的 token 才"训得饱"[9]，10M 模型约 2 亿 token、30M 约 6 亿 token，个人机只能做"过拟合小数据以验证链路"级别的目标。

## 一、需求澄清结论与坐标判断

本报告按以下五条已澄清的需求展开，不再讨论其他路线：以 Gitee peasy-ai 为基线继续自研，不把"直接借开源小模型 + LoRA"当主路线；脚本给 A（纯 PyTorch 手写训练循环）与 B（HF Transformers + PEFT/LoRA）两版对照并说明 A 为主、B 为对照/过渡；硬件分 16–24G、8–16G、CPU 或 Colab 免费 GPU、多卡/服务器（含 DDP/FSDP 骨架）四档，每档一份完整可独立运行的最小脚本；研究侧重落地路径与坑位、源码级写法、方案对比与成本三者都要。

### 五层台阶：用户卡在"前向推理"到"微调"之间

把大模型工程拆成五层台阶，每层有明确的"通了"信号：

表1：五层台阶与 peasy-ai 当前位置

| 层 | 能力标志 | peasy-ai 现状 | 判定 |
|---|---|---|---|
| 1 Tokenizer | 文本↔id 可逆、特殊 token 可控 | encode/decode 打通，added_tokens 已纳入 HF 词表 | 已站稳 |
| 2 前向推理 | 有可求导模型、logits→概率→采样 | 有 numpy TextCNN 前向，无 auto-grad、无生成式解码 | 边缘 |
| 3 微调 | loss→backward→step→checkpoint→续训 | 无优化器、无训练循环（TRPG"训练器"是规则/随机表工具） | 缺失 |
| 4 对齐 | SFT/偏好数据、指令模板、评测闭环 | intent + pipeline 置信度竞争可充当路由层评测 | 未开始 |
| 5 预训练 | 大规模语料、因果 LM 目标、分布式 | 无 | 远期 |

依据有三条。其一，用户自述"token 到自研 AI 的链路已打通"，对应第 1 层完成；仓库最新提交修的是 added_tokens 与 decode 跳过特殊 token，正是第 1 层的收尾工作[1]。其二，`textcnn.py` 是"手写 TextCNN（仅 numpy）"[1]：numpy 没有 autograd，能前向不能反传，所以第 2 层只有"推理形状"没有"训练形状"。其三，仓库里 matchers 的"神经网络"匹配器与 memory 的"可学习记忆库"属于统计/在线更新式学习，不是梯度下降训练，不能算第 3 层。

这意味着第一步不是写 Transformer，而是把现有 TextCNN 的计算图搬到有 autograd 的容器里（PyTorch），先让**一个 batch 的 loss 能下降并存盘**——这一步通了，第 2、3 层同时跨过。

### 同名项目甄别

检索中出现的 GitHub `easy_ai`（`lib/easy_ai`，Ruby + LibTorch，自训 byte BPE、MLM 预训练、候选监督训练、calibrate/evaluate/predict、`smoke.yml` 约 15.7 万参数、`small.yml` 约 1,148 万参数、checkpoint 含数据 SHA256 与原子 latest 指针）与 Gitee 的 Python 版 peasy-ai 在语言、目录、命令入口、训练体系上均无交集，**疑似同名项目，待用户确认**；本报告只把它当"同类自研训练流程"的对照：它证明了"自训 tokenizer → MLM 预训练 → 监督训练 → 校准 → 评测"这条链路在个人单机上可闭环，且它明确写着"双向 encoder 不能照搬生成式 LLM 的增量前缀 KV cache"，这一点与本报告第五章的 KV Cache 结论一致。它不参与本报告的路线与代码设计。

## 二、peasy-ai 现状与需补模块

peasy-ai 的强项在"决策层"（路由、置信度竞争、会话、记忆、意图），弱项在"表示层"（可训练的连续向量与生成式解码）。从路由/匹配/TextCNN 走向可训练神经网络，要补的不是推倒重来，而是在现有 AICore 下面插一个"可训练模型适配器"。

### 已有什么、缺什么

仓库结构（截至 v1.14.1）[1]：

```
src/easy_ai/
├── ai/core.py          AICore 主入口
├── ai/pipeline.py      响应管道（中间件链 + 置信度竞争）
├── ai/memory.py        可学习记忆库
├── ai/intent.py        意图识别 + 关键词提取
├── ai/textcnn.py       手写 TextCNN（仅 numpy）
├── ai/matchers/        Regex / Fuzzy / 马尔科夫 / 神经网络
├── ai/responders/      时间查询 / 数学计算
├── ai/eval/            分词 / 语料 / perplexity
├── engine/ trpg/ ui/ paotuan/ config/ data/
```

已有：token 编解码与特殊 token 处理、perplexity 评测、TextCNN 的卷积+池化前向、意图标签体系、pipeline 的置信度路由。缺失清单（按依赖顺序）：Embedding 层（含位置编码）、模型主体（ decoder-only Transformer block）、输出头（tie 到 Embedding 或独立 lm_head）、生成解码（temperature/top-k/Stop）、KV Cache、数据管线（JSONL→tokenize→pack→batch）、loss（因果 LM 的 shift、分类 CE、MLM 的 -100 mask）、优化器与调度（AdamW+warmup+cosine）、训练循环（累积、裁剪、AMP、checkpoint、续训）。

### 贴合"零依赖 + numpy"风格的过渡建议

建议分三段走，每段都保持 peasy-ai 核心零依赖：

第一段（纯 numpy，不加依赖）：把 `textcnn.py` 补上反向传播（softmax+CE 的 dlogits、conv 的 dx/dW、max-pool 的 argmax 路由、Adam 的手写矩更新），在 `ai/eval` 里加 train/val loss 曲线。这段的价值是**在零依赖约束下亲手写一遍 autograd**，理解成本最低，但不要在这段上投入超过一周——手写反向的注意力层极易出错且无法验证。

第二段（训练时引入 torch，推理仍可回落 numpy）：新增可选依赖 `peasy-ai[train]`（torch），模型定义在 `easy_ai/nn/`，训练入口 `python -m easy_ai.train`；AICore 通过统一接口 `ModelAdapter.encode()/logits()/generate()` 调用，torch 缺席时自动回落到现有 matchers/TextCNN。这与仓库现有"核心零依赖、可选 numpy/jieba/sklearn"的分层哲学一致[1]，不破坏 `pip install peasy-ai` 的轻量承诺。

第三段（自研组件逐层替换）：先替换 Block 里的归一化（RMSNorm）与位置编码（RoPE），再替换注意力实现（自己写 flush/sdpa 对照），最后才考虑换掉整个 Block。每替换一个组件，用同一 seed、同一 batch 比对 logits 最大绝对误差 <1e-3 作为验收。

### tokenizer 与权重绑定：added_tokens 的正确接法

v1.14.1 把 added_tokens 纳入 HF 词表、decode 跳过特殊 token[1]，这是对的方向，但训练侧还有四个必须锁死的约束：

```python
# 1) 词表大小以"模型 embedding 行数"为准，不以 len(tokenizer) 为准
tok.add_special_tokens({"pad_token": "<pad>"})      # 若底座缺 pad
model.resize_token_embeddings(len(tok))              # 新增行是随机初始化
# 2) tie 之后 lm_head 与 embed_tokens 共享同一张表；resize 要再 tie 一次
model.tie_weights()
assert model.get_output_embeddings().weight.data_ptr() == \
       model.get_input_embeddings().weight.data_ptr()
# 3) 新增 token 的 embedding 别留纯随机大值，用均值初始化更稳
with torch.no_grad():
    emb = model.get_input_embeddings().weight
    emb[old_size:] = emb[:old_size].mean(0) + 0.01 * torch.randn_like(emb[old_size:])
# 4) 训练/推理统一 attention_mask 与 labels 里的特殊 token id
labels[labels == tok.pad_token_id] = -100
labels[labels == tok.bos_token_id] = -100   # 视模板而定
```

自研 MiniGPT（A 版）里没有 HF 的 resize 机制，所以约定单一真源：`VOCAB = tokenizer.vocab_size`（含 added tokens），Embedding 与 lm_head 都按 `VOCAB` 建；tokenizer 一改词表，旧 checkpoint 直接拒绝加载并打印 `ckpt_vocab != tokenizer.vocab_size`。这是个人项目里最高频的"加载成功但输出乱码"根因。

## 三、三条路线对比与成本

三条路线的本质差别是"你买的是能力还是控制力"：路线①买控制力、付数据与算力；路线②买能力、几乎不付算力但放弃主体控制；路线③买反馈速度，是前两条的跳板。

### 显存账怎么算

训练显存 = 权重 + 梯度 + 优化器状态 + 激活。混合精度 AdamW 下全参约需每参数 16–18 字节（bf16 权重2 + bf16 梯度2 + fp32 主权重4 + Adam m/v 各4），再加上与 `batch×seq×layers×hidden` 成正比的激活[5][6]。LoRA 只训 <1% 参数，梯度与优化器状态近乎可忽略，显存主要由冻结底座权重与激活决定。

表2：三条路线量级估算（经验值/需实测，单卡、seq 512–1024、bs 1–8）

| 路线 | 模型规模 | 显存 | 算力/时间 | 数据量 | token 成本 | 效果预期 |
|---|---|---|---|---|---|---|
| ①自研从零预训练 | 10M（6L/384d） | <1GB 实测参考[8] | 单卡分钟级小数据 | 1MB 字符级可出形[8] | 自有语料，0 元 | 模仿格式，无知识 |
| ①自研从零预训练 | 30M（6L/384d+BPE） | 约14GB[8] | 4090 上 20k 步约18分钟[8] | 2.1GB/约6亿 token | 自建，GPU 电费 | 能写完整短文本，有设定矛盾[8] |
| ①自研从零预训练 | 124M（GPT-2 small） | 约16GB/卡[7] | 8×A100 约4天[7] | 约25亿 token（20×N）[9] | 需租多卡，按卡时计 | 接近 GPT-2 下限 |
| ②LoRA 微调底座 | 7B bf16 LoRA | 约16–24GB[5][6] | 千条级数据 0.5–2 小时（需实测） | 1k–100k 条指令 | 本地 0 元；云端按卡时，不报具体价 | 格式/风格稳定，知识来自底座 |
| ②QLoRA 4bit | 7B | 约6GB 起（常见 5–14GB）[5][6] | 比 bf16 LoRA 慢 20–50%（经验） | 同上 | 同上 | 略逊 bf16 LoRA，省显存 |
| ②全参微调 | 7B 混合精度 | 模型状态约112GB 起[5] | 多卡数天 | 同 LoRA | 多卡服务器 | 个人硬件不可行 |
| ③TextCNN/意图微调 | 0.1–2M | <1GB，CPU 可跑 | 秒到分钟 | 数百至数千条标注 | 0 元 | 意图/路由准确率显著提升 |

表中"4090 上 30M 模型 20k 步 18 分钟、显存 14GB；10M 字符模型 1,500 步 25 秒、显存 <1GB"来自公开实跑基准[8]，属单一来源实测，换卡/换实现需实测复现；"8×A100 约 4 天复现 GPT-2 124M"是 nanoGPT 官方配置口径[7]；LoRA/QLoRA/全参显存取 Llama-Factory 与第三方汇总表的交集[5][6]，各表因 seq_len、batch、优化器不同可差 2 倍以上，故给区间。本报告不引用任何具体云价，云端成本一律按"卡时 × 当日牌价"自行折算。

### 路线选择判断

路线③是唯一"今天就能出结果"的：peasy-ai 已有 intent 标签与 TextCNN 前向，把它升级成可训练分类器，几百条标注就能把路由准确率从规则匹配抬到可用水平，且完全零成本。它同时是路线①的数据工厂——训练好的意图模型可以自动给语料打标、做质量过滤。

路线①的现实边界由 Chinchilla 决定：最优 token 数约 20×参数量[9]，10M 需约2亿 token、30M 需约6亿 token、124M 需约25亿 token。个人单卡跑 30M 级别的"能写通顺短文本"是可行目标（有实跑佐证[8]），跑"有知识的中文助手"不现实——知识来自数据规模而非架构。若目标只是"我的模型能按我的格式说话"，10–30M 足够；若目标是"懂中文世界知识"，路线①在个人预算内不成立，应坦白承认可训练底座来自路线②。

路线②对自研主路线的价值是**校准器而非替代品**：用同一个 JSONL 数据集同时跑 A 版 MiniGPT 与 B 版 LoRA，对比 loss 曲线形状、checkpoint 续训是否一致、生成是否复读，能迅速分辨"是我的数据坏了"还是"是我的训练循环坏了"。这是个人开发者最缺的调试信号。

## 四、源码级实现要点

本章给的是可直接粘进 A/B 骨架的关键片段，按"一个张量从文本走到 loss 再走回文本"的顺序排列。

### 数据管线：JSONL→tokenize→pack→batch

```python
import json, torch
from torch.utils.data import Dataset, DataLoader

def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]

def pack(rows, tok, seq_len, field="text"):
    """先逐条 encode，再拼接成定长块；跨样本边界用 eos 分隔，避免串样本学假依赖"""
    ids = []
    for r in rows:
        ids += tok.encode(r[field], add_special_tokens=False) + [tok.eos_token_id]
    n = len(ids) // seq_len * seq_len
    return torch.tensor(ids[:n], dtype=torch.long).view(-1, seq_len)

class PackedLM(Dataset):
    def __init__(self, block): self.block = block
    def __len__(self): return len(self.block)
    def __getitem__(self, i):
        x = self.block[i]
        return {"input_ids": x, "labels": x.clone()}   # causal LM：labels 先等于 ids

def make_batch(batch, pad_id):
    xs = torch.stack([b["input_ids"] for b in batch])
    ys = torch.stack([b["labels"] for b in batch])
    mask = (xs != pad_id).long()
    return xs, mask, ys
```

要点：分词只在预处理做一次，绝不放进 `__getitem__`（否则每 epoch 重切一遍 jieba，比 forward 慢得多）；定长 pack 提高 GPU 利用率，但**要用 eos 分隔并用文档边界 mask 阻止跨文档注意力**（精简版可先只加 eos，长文场景再上 `position_ids` 复位）。

### loss mask 三种写法

```python
# causal LM：logits[t] 预测 ids[t+1]
logits = model(input_ids)                      # [B,T,V]
loss = F.cross_entropy(logits[:, :-1].reshape(-1, V),
                       labels[:, 1:].reshape(-1), ignore_index=-100)

# 指令微调：只算回答段
labels = input_ids.clone()
labels[:, :prompt_len] = -100                  # prompt 不参与 loss
labels[attention_mask == 0] = -100              # padding 绝不参与 loss

# 分类（意图/TextCNN）：单标签
loss = F.cross_entropy(logits, labels)          # labels: [B]
# MLM：只在被 mask 的位置算
labels = torch.full_like(input_ids, -100)
labels[masked_pos] = input_ids[masked_pos]
```

`ignore_index=-100` 是 HF 与 PyTorch 的共同约定；忘记给 padding 打 -100 会让模型学"预测 pad"，表现为 loss 降到很低但生成全是 pad。

### 优化器、调度、AMP、累积、裁剪

```python
opt = torch.optim.AdamW(model.parameters(), lr=3e-4, betas=(0.9,0.95), weight_decay=0.1)
total = steps * accum
sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s:
    (s+1)/warmup if s < warmup else 0.1 + 0.9*0.5*(1+math.cos(math.pi*(s-warmup)/max(1,total-warmup))))
scaler = torch.amp.GradScaler("cuda", enabled=(amp_dtype==torch.float16))
for it in range(steps):
    opt.zero_grad(set_to_none=True)
    for micro in range(accum):
        x, m, y = next(batches)
        with torch.autocast(device_type=dev, dtype=amp_dtype, enabled=amp_dtype!=torch.float32):
            logits = model(x)
            loss = ce(logits, y) / accum
        scaler.scale(loss).backward()
    scaler.unscale_(opt)                       # fp16 必须先 unscale 再裁剪
    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
    scaler.step(opt); scaler.update(); sched.step()
```

三条硬规则（PyTorch 官方 amp 文档明示）：梯度裁剪必须在 `unscale_` 之后；累积期间 scale 保持不变、step/NaN 检查按有效 batch 粒度做；bf16 不需要 GradScaler（动态范围够），fp16 必须要[2]。Ampere 及以上（3090/4090/A100）优先 bf16，T4/老卡用 fp16。

### checkpoint 与断点续训

```python
def save(step, model, opt, sched, scaler, tok, path):
    torch.save({"step": step, "model": model.state_dict(), "opt": opt.state_dict(),
                "sched": sched.state_dict(), "scaler": scaler.state_dict(),
                "vocab": tok.vocab_size, "cfg": cfg, "rng": torch.get_rng_state()}, path)
def load(path, model, opt, sched, scaler, tok):
    c = torch.load(path, map_location="cpu", weights_only=False)
    assert c["vocab"] == tok.vocab_size, "词表已变更，拒绝加载"
    model.load_state_dict(c["model"]); opt.load_state_dict(c["opt"])
    sched.load_state_dict(c["sched"]); scaler.load_state_dict(c["scaler"])
    torch.set_rng_state(c["rng"])          # 数据顺序也要续上，否则等于换了一份数据
    return c["step"]
```

务必存 optimizer 的 m/v 与 step：只存模型权重后续训，前几个 step 的 lr 与动量从零开始，loss 会先反弹再降，常被误判为"训练崩了"。

### KV Cache 与解码

```python
@torch.no_grad()
def generate(model, tok, prompt, max_new=64, temp=0.8, top_k=40):
    ids = tok.encode(prompt).unsorted if False else tok.encode(prompt)
    x = torch.tensor([ids], device=next(model.parameters()).device)
    for _ in range(max_new):
        logits, past = model(x, past_key_values=None)   # 首轮全量
        logits = logits[:, -1, :] / temp
        top = logits.topk(top_k).values[:, -1:]
        logits = logits.masked_fill(logits < top, -float("inf"))
        nxt = torch.multinomial(logits.softmax(-1), 1)
        if nxt.item() == tok.eos_token_id: break
        x = nxt                                          # 之后只喂 1 个 token
        past = update(past, nxt)                         # 拼接新 K/V，不重算前缀
        yield tok.decode(x.tolist(), skip_special_tokens=True)
```

KV Cache 只对**因果（decoder-only）**模型成立：前缀的 K/V 不随新 token 改变。TextCNN、BERT 类双向 encoder 追加 token 会改变已有位置的表示，只能缓存整段 hidden memory，不能套前缀 KV（同名 Ruby 项目的实现说明也明确点了这一点）。Cache 显存 = `2 × layers × kv_heads × head_dim × seq × batch × bytes`，长上下文时它比权重涨得更快，是推理 OOM 的头号来源。

### 常见失败点速查

表3：失败症状→根因→最小修复

| 症状 | 根因 | 修复 |
|---|---|---|
| CUDA OOM | batch/seq/激活过大 | bs=1、seq 减半、grad_accum 加倍、开 checkpointing[3] |
| loss 恒为常数 | lr 过大或 labels 全 -100 | 打印 `(labels!=-100).sum()`；lr 降一个量级 |
| loss 降但输出全 pad | padding 参与 loss | `labels[mask==0]=-100` |
| 加载后输出乱码 | 词表与权重不对齐 | 断言 `ckpt_vocab==tok.vocab_size`，重新 tie_weights |
| fp16 下 grad 全 0/NaN | 未 scale 就裁剪 | `unscale_` 后裁剪，或改 bf16[2] |
| 验证集虚高 | 近重复文本跨 train/val | 按 md5/SimHash 去重后再按文档切分 |
| 每次结果不同 | 未固定 seed | `torch.manual_seed/ torch.cuda.manual_seed_all` + DataLoader worker 种子 |
| 续训第一步 loss 反弹 | 未存 optimizer/rng | 按上节 checkpoint 全量存读 |

## 五、A 版：纯 PyTorch 手写训练循环（主路线）

A 版的核心设计是"一个文件、一个 MiniGPT、一个循环"，所有组件都在你手里：换掉 `Block` 就是换架构，换掉 `embed` 就是接 peasy-ai 的词表。四个档位共用同一份模型与循环，只改配置区与分布式包装，便于逐层替换成自研组件。

### A 版共用模型与循环（A1–A4 的 `minigpt.py`）

```python
# minigpt.py —— 零第三方依赖（除 torch），可直接放进 easy_ai/nn/
import math, torch
import torch.nn as nn
import torch.nn.functional as F

class RMSNorm(nn.Module):
    def __init__(s, d): super().__init__(); s.w = nn.Parameter(torch.ones(d))
    def forward(s, x): return x * torch.rsqrt(x.pow(2).mean(-1, keepdim=True) + 1e-6) * s.w

class Block(nn.Module):
    def __init__(s, d, h, seq):
        super().__init__(); s.h = h; s.d = d
        s.qkv = nn.Linear(d, 3*d, bias=False); s.proj = nn.Linear(d, d, bias=False)
        s.mlp = nn.Sequential(nn.Linear(d, 4*d), nn.GELU(), nn.Linear(4*d, d))
        s.n1 = RMSNorm(d); s.n2 = RMSNorm(d)
        s.register_buffer("mask", torch.tril(torch.ones(seq, seq)).bool())
    def forward(s, x):
        B, T, _ = x.shape
        q, k, v = s.qkv(x).chunk(3, -1)
        q = q.view(B, T, s.h, -1).transpose(1, 2)
        k = k.view(B, T, s.h, -1).transpose(1, 2)
        v = v.view(B, T, s.h, -1).transpose(1, 2)
        y = F.scaled_dot_product_attention(q, k, v, is_causal=True)   # 可换成自研 attention
        x = x + s.proj(y.transpose(1, 2).contiguous().view(B, T, s.d))
        return x + s.mlp(s.n2(x))

class MiniGPT(nn.Module):
    def __init__(s, vocab, seq=256, d=256, h=4, layers=4, tie=True):
        super().__init__(); s.seq = seq
        s.embed = nn.Embedding(vocab, d); s.pos = nn.Embedding(seq, d)
        s.blocks = nn.ModuleList([Block(d, h, seq) for _ in range(layers)])
        s.norm = RMSNorm(d); s.lm_head = nn.Linear(d, vocab, bias=False)
        if tie: s.lm_head.weight = s.embed.weight          # 权重绑定，与 HF tie 语义一致
        s.apply(s.init)
    def init(s, m):
        if isinstance(m, (nn.Linear, nn.Embedding)): nn.init.normal_(m.weight, 0, 0.02)
    def forward(s, idx):
        t = torch.arange(idx.size(1), device=idx.device)
        x = s.embed(idx) + s.pos(t)
        for b in s.blocks: x = b(x)
        return s.lm_head(s.norm(x))
```

### A1：单卡 16–24G（3090/4090/A10，主力档）

```python
# a1_train.py  运行：python a1_train.py
# 依赖：pip install torch numpy（可选 transformers，仅为接入 peasy-ai 的 HF 词表）
# 档位配置：bf16 | bs 8 | seq 512 | accum 4 | d 768 h 12 layers 12（约85M，经验估算，需实测显存）
import os, math, json, torch, torch.nn.functional as F
from minigpt import MiniGPT

torch.manual_seed(3407)
DEV = "cuda"; AMP = torch.bfloat16
CFG = dict(vocab=4096, seq=512, d=768, h=12, layers=12, bs=8, accum=4, steps=400, lr=3e-4)

class ToyTok:  # 接 peasy-ai tokenizer 的接口：把 encode/decode 换成 easy_ai 的即可
    eos_token_id, pad_token_id, vocab_size = 2, 0, CFG["vocab"]
    def encode(s, t, add_special_tokens=True):
        return [3 + (ord(c) % (s.vocab_size - 4)) for c in t] + ([s.eos_token_id] if add_special_tokens else [])
    def decode(s, ids, skip_special_tokens=True):
        return "".join(chr(i - 3) for i in ids if i >= 3 or not skip_special_tokens)
tok = ToyTok()
# peasy-ai 接入点（真实用法）：
# from easy_ai.ai.core import AICore; tok = AICore.from_config("config.json").tokenizer
# assert tok.vocab_size == CFG["vocab"]

def synth(n=2048):  # 合成数据：零下载即可跑通；换成 load_jsonl("data.jsonl") 即可
    rows = [{"text": f"用户{q}查询订单{1000+q}状态为已完成。"} for q in range(n)]
    ids = []
    for r in rows: ids += tok.encode(r["text"]) 
    x = torch.tensor(ids[: len(ids)//CFG["seq"]*CFG["seq"]]).view(-1, CFG["seq"])
    return x
data = synth(); vi = torch.randperm(len(data)); data = data[vi]
model = MiniGPT(tok.vocab_size, CFG["seq"], CFG["d"], CFG["h"], CFG["layers"]).to(DEV)
opt = torch.optim.AdamW(model.parameters(), lr=CFG["lr"], betas=(0.9, 0.95), weight_decay=0.1)
warm = 40
sch = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: (s+1)/warm if s < warm else
      0.1 + 0.9*0.5*(1+math.cos(math.pi*(s-warm)/max(1, CFG["steps"]-warm))))
step, acc, ptr = 0, 0, 0
def batch():
    global ptr
    out = data[ptr:ptr+CFG["bs"]]; ptr += CFG["bs"]
    if ptr + CFG["bs"] > len(data): ptr = 0
    return out.to(DEV)
model.train()
while step < CFG["steps"]:
    opt.zero_grad(set_to_none=True)
    for _ in range(CFG["accum"]):
        x = batch(); y = x
        with torch.autocast("cuda", dtype=AMP):
            logits = model(x)
            loss = F.cross_entropy(logits[:, :-1].reshape(-1, logits.size(-1)), y[:, 1:].reshape(-1)) / CFG["accum"]
        loss.backward()
    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
    opt.step(); sch.step(); step += 1
    if step % 50 == 0:
        print(f"step {step} loss~{loss.item()*CFG['accum']:.4f} lr {sch.get_last_lr()[0]:.2e}")
os.makedirs("ckpt", exist_ok=True)
torch.save({"step": step, "model": model.state_dict(), "opt": opt.state_dict(), "vocab": tok.vocab_size,
            "cfg": CFG}, "ckpt/a1.pt")   # 续训：torch.load 后 load_state_dict 即可（见第四章）
model.eval()
with torch.no_grad():
    x = torch.tensor([tok.encode("用户1查询")]).to(DEV)
    for _ in range(32):
        lg = model(x)[:, -1] / 0.8
        lg = lg.masked_fill(lg < lg.topk(40).values[:, -1:], -float("inf"))
        nxt = torch.multinomial(lg.softmax(-1), 1)
        if nxt.item() == tok.eos_token_id: break
        x = torch.cat([x, nxt], 1)
    print("生成:", tok.decode(x[0].tolist()))
```

### A2：单卡 8–16G（3060 12G/4060/T4）

与 A1 同一文件，只替换配置与精度：

```python
# a2_train.py：复制 a1_train.py，改以下三行即可（其余完全一致）
DEV = "cuda"; AMP = torch.float16          # T4/图灵用的是 fp16，必须 GradScaler
CFG = dict(vocab=4096, seq=256, d=384, h=6, layers=6, bs=4, accum=8, steps=400, lr=3e-4)
scaler = torch.amp.GradScaler("cuda")      # fp16 专用；bf16 不需要
# 循环内改为：
#   scaler.scale(loss).backward()
#   scaler.unscale_(opt); clip_grad_norm_(...); scaler.step(opt); scaler.update()
```

30M 级（6L/6H/384d）在 4090 上实测约 14GB、20k 步约 18 分钟[8]；在 12G 卡上把 seq 降到 256、bs 降到 4、开 `torch.utils.checkpoint` 包住每个 Block 即可放下（经验估算，需实测）。再不够就降 `d=256, layers=4`（约 4M 参数，CPU 都能跑）。

### A3：CPU 或 Colab 免费 GPU（T4，16G 但算力弱）

```python
# a3_train.py  CPU/Colab 免费档：python a3_train.py（Colab 选 T4 即可自动走 cuda）
import os, math, torch, torch.nn.functional as F
from minigpt import MiniGPT
DEV = "cuda" if torch.cuda.is_available() else "cpu"
AMP = torch.bfloat16 if DEV == "cuda" else torch.float32   # CPU 用 fp32，别开 amp
CFG = dict(vocab=512, seq=128, d=128, h=4, layers=2, bs=16, accum=2, steps=200, lr=1e-3)
torch.set_num_threads(os.cpu_count() or 4)
torch.manual_seed(3407)
class CharTok:
    eos_token_id, pad_token_id, vocab_size = 1, 0, CFG["vocab"]
    def encode(s, t, add_special_tokens=True):
        return [2 + ord(c) % (s.vocab_size-3) for c in t] + ([1] if add_special_tokens else [])
    def decode(s, ids, skip_special_tokens=True):
        return "".join(chr(i-2) for i in ids if i >= 2)
tok = CharTok()
text = ("用户查询订单状态。订单已完成。查询天气。今天晴天。退出对话。" * 400)
ids = tok.encode(text); x = torch.tensor(ids[:len(ids)//CFG["seq"]*CFG["seq"]]).view(-1, CFG["seq"])
model = MiniGPT(tok.vocab_size, CFG["seq"], CFG["d"], CFG["h"], CFG["layers"]).to(DEV)
opt = torch.optim.AdamW(model.parameters(), lr=CFG["lr"], weight_decay=0.1)
warm = 20
sch = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: (s+1)/warm if s < warm else
      0.1+0.9*0.5*(1+math.cos(math.pi*(s-warm)/CFG["steps"])))
ptr = 0; model.train()
for step in range(CFG["steps"]):
    opt.zero_grad(set_to_none=True)
    for _ in range(CFG["accum"]):
        xb = x[ptr:ptr+CFG["bs"]].to(DEV); ptr = (ptr+CFG["bs"]) % (len(x)-CFG["bs"])
        with torch.autocast(DEV, dtype=AMP, enabled=AMP != torch.float32):
            lg = model(xb)
            loss = F.cross_entropy(lg[:, :-1].reshape(-1, lg.size(-1)), xb[:, 1:].reshape(-1)) / CFG["accum"]
        loss.backward()
    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0); opt.step(); sch.step()
    if step % 20 == 0: print(step, round(loss.item()*CFG["accum"], 4))
torch.save({"model": model.state_dict(), "vocab": tok.vocab_size, "cfg": CFG}, "ckpt/a3.pt")
model.eval()
with torch.no_grad():
    xb = torch.tensor([tok.encode("用户查询")]).to(DEV)
    for _ in range(24):
        nxt = model(xb)[:, -1:].argmax(-1)
        if nxt.item() == tok.eos_token_id: break
        xb = torch.cat([xb, nxt], 1)
    print("生成:", tok.decode(xb[0].tolist()))
```

字符级 10M 以内模型在 CPU 上分钟级可出形（nanoGPT  Shakespeare 字符配置 CPU 约 5 分钟口径[7]；本骨架约 0.5M 参数，更快）。这一档的定位是**验链路不是验效果**：能跑通 loss 下降 + 存盘 + 生成，就够。

### A4：多卡/服务器（DDP 为主，附 FSDP 切换）

```python
# a4_train.py  运行：torchrun --standalone --nproc_per_node=4 a4_train.py
# 依赖：pip install torch numpy；单机多卡用 DDP（模型放得下时最快），
#       放不下时把 wrap() 换成 fully_shard（FSDP2），见下方注释
import os, math, torch, torch.distributed as dist, torch.nn.functional as F
from torch.nn.parallel import DistributedDataParallel as DDP
from minigpt import MiniGPT
dist.init_process_group("nccl")
rank = dist.get_rank(); dev = f"cuda:{rank}"; torch.manual_seed(3407 + rank)
CFG = dict(vocab=8192, seq=1024, d=1024, h=16, layers=24, bs=4, accum=4, steps=1000, lr=3e-4)  # 约300M+，需按卡显存实测
class ToyTok:
    eos_token_id, pad_token_id, vocab_size = 2, 0, CFG["vocab"]
    def encode(s, t, add_special_tokens=True):
        return [3 + ord(c) % (s.vocab_size-4) for c in t] + ([2] if add_special_tokens else [])
    def decode(s, ids, skip_special_tokens=True):
        return "".join(chr(i-3) for i in ids if i >= 3)
tok = ToyTok()
ids = tok.encode("用户查询订单状态。订单已完成。" * 20000)
x = torch.tensor(ids[:len(ids)//CFG["seq"]*CFG["seq"]]).view(-1, CFG["seq"])
model = MiniGPT(tok.vocab_size, CFG["seq"], CFG["d"], CFG["h"], CFG["layers"]).to(dev)
def wrap(m):
    return DDP(m, device_ids=[rank])          # DDP：每卡持有完整权重，梯度 all-reduce
    # FSDP2 替代（模型单卡放不下时）：
    # from torch.distributed.fsdp import fully_shard, MixedPrecisionPolicy
    # mp = MixedPrecisionPolicy(param_dtype=torch.bfloat16, reduce_dtype=torch.float32)
    # for b in m.blocks: fully_shard(b, mp_policy=mp)
    # fully_shard(m, mp_policy=mp); return m
model = wrap(model)
opt = torch.optim.AdamW(model.parameters(), lr=CFG["lr"], betas=(0.9, 0.95))
sch = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1, (s+1)/50))
ptr, step = 0, 0
model.train()
while step < CFG["steps"]:
    opt.zero_grad(set_to_none=True)
    for _ in range(CFG["accum"]):
        xb = x[ptr:ptr+CFG["bs"]].to(dev); ptr = (ptr+CFG["bs"]) % (len(x)-CFG["bs"])
        with torch.autocast("cuda", dtype=torch.bfloat16):
            lg = model(xb); loss = F.cross_entropy(lg[:, :-1].reshape(-1, lg.size(-1)), xb[:, 1:].reshape(-1)) / CFG["accum"]
        loss.backward()
    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0); opt.step(); sch.step(); step += 1
    if step % 50 == 0 and rank == 0: print(step, round(loss.item()*CFG["accum"], 4))
if rank == 0:   # DDP 存 rank0 的 state_dict 即可（参数各 rank 一致）；FSDP 要用 sharded state_dict
    torch.save({"model": model.module.state_dict(), "opt": opt.state_dict(), "vocab": tok.vocab_size,
                "cfg": CFG}, "ckpt/a4.pt")
dist.barrier(); dist.destroy_process_group()
if rank == 0:   # 最小生成验证（单卡加载）
    m = MiniGPT(tok.vocab_size, CFG["seq"], CFG["d"], CFG["h"], CFG["layers"]).to(dev)
    m.load_state_dict(torch.load("ckpt/a4.pt", map_location="cpu", weights_only=False)["model"]); m.eval()
    xb = torch.tensor([tok.encode("用户查询")]).to(dev)
    with torch.no_grad():
        for _ in range(24): xb = torch.cat([xb, m(xb)[:, -1:].argmax(-1)], 1)
    print("生成:", tok.decode(xb[0].tolist()))
```

DDP 与 FSDP 的分界：模型+优化器状态能放进单卡就用 DDP（通信只有一次 all-reduce，最快）；放不下才用 FSDP2 把参数/梯度/优化器状态按 rank 切分，计算前 all-gather、反向后 reduce-scatter，官方建议梯度用 fp32 reduce 保数值稳定[4]。梯度累积下 DDP 要用 `model.no_sync()` 包住非最后一次 micro-batch 省通信（骨架里为简洁未加，大规模时补上）。

## 六、B 版：HF Transformers + PEFT/LoRA（对照与过渡）

B 版只回答一个问题："同一份数据、同一套检查项，成熟栈跑出来是什么样？"它代码最短、显存最省，但主体不是你的——因此它永远不进 peasy-ai 的生产路径，只做对照基线与调试标尺。

### B 版共用训练器（B1–B4 的 `b_train.py`）

```python
# b_train.py —— 运行见各档命令
# 依赖：pip install torch transformers peft datasets accelerate bitsandbytes(仅 4bit 档)
import os, json, torch
from transformers import AutoTokenizer, AutoModelForCausalLM, TrainingArguments, Trainer, DataCollatorForSeq2Seq
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training

BASE = os.environ.get("BASE_MODEL", "Qwen/Qwen2.5-0.5B-Instruct")  # 小底座；换 7B 改这里
LOAD4BIT = os.environ.get("LOAD4BIT", "0") == "1"
tok = AutoTokenizer.from_pretrained(BASE, trust_remote_code=True)
if tok.pad_token is None: tok.pad_token = tok.eos_token
# peasy-ai 接入点：把 added_tokens 并进底座词表（对应 v1.14.1 的修法）
tok.add_tokens(["<intent>", "</intent>", "<slot>", "</slot>"])   # 来自 easy_ai tokenizer.added_tokens

kw = dict(torch_dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16)
if LOAD4BIT:
    from transformers import BitsAndBytesConfig
    kw = dict(quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
              bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True), device_map={"": 0})
model = AutoModelForCausalLM.from_pretrained(BASE, trust_remote_code=True, **kw)
model.resize_token_embeddings(len(tok)); model.tie_weights()      # 新增 token 与权重对齐
if LOAD4BIT: model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, bias="none",
    task_type="CAUSAL_LM", target_modules=["q_proj", "k_proj", "v_proj", "o_proj"]))
model.print_trainable_parameters()

def synth(n=512):   # 零下载合成数据；换成 load_jsonl 的 [{"prompt":..,"completion":..}]
    return [{"prompt": f"用户{q}查询订单{1000+q}状态。\n", "completion": f"<intent>query_order</intent>订单已完成。"} for q in range(n)]
rows = synth()
def enc(r):
    p = tok(r["prompt"], add_special_tokens=False)["input_ids"]
    c = tok(r["completion"], add_special_tokens=False)["input_ids"] + [tok.eos_token_id]
    ids = [tok.bos_token_id or tok.eos_token_id] + p + c
    return {"input_ids": ids, "attention_mask": [1]*len(ids),
            "labels": [-100]*(1+len(p)) + c}      # prompt 与 bos 不参与 loss
ds = list(map(enc, rows))
coll = DataCollatorForSeq2Seq(tok, padding=True, label_pad_token_id=-100, return_tensors="pt")
BS   = int(os.environ.get("BS", "4")); ACC = int(os.environ.get("ACC", "4"))
args = TrainingArguments(output_dir="out_lora", per_device_train_batch_size=BS,
    gradient_accumulation_steps=ACC, num_train_epochs=3, learning_rate=1e-4,
    lr_scheduler_type="cosine", warmup_ratio=0.03, logging_steps=10, save_steps=100,
    bf16=torch.cuda.is_bf16_supported(), fp16=not torch.cuda.is_bf16_supported(),
    gradient_checkpointing=True, optim="adamw_torch", max_grad_norm=1.0,
    seed=3407, report_to="none", save_total_limit=2)
trainer = Trainer(model=model, args=args, train_dataset=ds, data_collator=coll)
trainer.train(resume_from_checkpoint=os.environ.get("RESUME") or None)   # 断点续训
trainer.model.save_pretrained("out_lora/final"); tok.save_pretrained("out_lora/final")
# 最小生成验证
from transformers import pipeline as hpipe
gen = hpipe("text-generation", model="out_lora/final", tokenizer="out_lora/final", device=0 if torch.cuda.is_available() else -1)
print(gen("用户7查询订单1007状态。\n", max_new_tokens=32, do_sample=False)[0]["generated_text"])
```

`DataCollatorForSeq2Seq` 负责 pad 且把 pad 的 labels 填 -100；自定义 loss 时记得接 `num_items_in_batch` 参数，否则 Trainer 按 `gradient_accumulation_steps` 而不是 token 数归一化[2]。梯度累积只在大 batch 放不下时用，它不提升吞吐[2]；显存仍不够就先开 `gradient_checkpointing`、再缩 `cutoff_len`[3]。

### B1–B4 档位与一行命令

表4：B 版四档配置（底座可换，显存为公开表区间，需实测）

| 档 | 底座 | 精度 | BS×ACC | seq | 显存经验值 |
|---|---|---|---|---|---|
| B1 16–24G | 7B/8B Instruct | bf16 LoRA | 4×4 | 1024 | 约16–24GB[5][6] |
| B2 8–16G | 0.5B–1.5B bf16 LoRA，或 7B 4bit | bf16/fp16 或 nf4 | 2×8 | 512–1024 | 0.5B 约4–6GB；7B QLoRA 约6GB 起[5] |
| B3 CPU/免费 T4 | 0.5B，CPU 只做 smoke | fp32(CPU)/fp16(T4) | 1×8 | 256 | T4 约6–8GB（需实测） |
| B4 多卡 | 7B–14B LoRA，或全参小模型 | bf16 | 4×4/卡 | 1024–2048 | 随卡数线性下降 |

```bash
# B1（单卡 24G，7B bf16 LoRA）
BASE_MODEL=Qwen/Qwen2.5-7B-Instruct BS=4 ACC=4 python b_train.py
# B2a（12G 卡，小底座 bf16 LoRA）
BASE_MODEL=Qwen/Qwen2.5-1.5B-Instruct BS=2 ACC=8 python b_train.py
# B2b（8–12G 卡跑 7B：QLoRA 4bit）
BASE_MODEL=Qwen/Qwen2.5-7B-Instruct LOAD4BIT=1 BS=1 ACC=16 python b_train.py
# B3（Colab 免费 T4；无 GPU 时把 BS=1 ACC=1 且只跑 2 步做 smoke）
BASE_MODEL=Qwen/Qwen2.5-0.5B-Instruct BS=1 ACC=8 python b_train.py
# B4（4 卡 DDP，accelerate 自动起多进程）
accelerate launch --multi_gpu --num_processes 4 --mixed_precision bf16 b_train.py
# 续训
RESUME=out_lora/checkpoint-100 python b_train.py
```

B4 若走全参而非 LoRA，用 `accelerate launch --use_fsdp --fsdp_sharding_strategy FULL_SHARD`（或 DeepSpeed ZeRO-3 + CPU offload）；全参 7B 仍需约112GB 以上聚合显存[5]，个人多卡（4×24G=96G）不够，老老实实 LoRA 或换 ≤1B 全参。

## 七、跨档对比与两版差异

跨档的唯一变量是"每卡能放多少激活"，两版的唯一差异是"模型主体在不在你手里"。把这两件事分开看，选档与选版就不会混。

表5：A/B 两版 × 四档跨档对比（经验估算，需实测）

| 档位 | A 版模型 | A 精度/bs×accum/seq | B 版底座 | B 精度/bs×accum | 单步耗时量级 |
|---|---|---|---|---|---|
| ①16–24G | 12L/768d，约85M | bf16，8×4，512 | 7B LoRA | bf16，4×4 | A 约0.1–0.3s；B 约1–3s（需实测） |
| ②8–16G | 6L/384d，约30M | fp16，4×8，256 | 0.5–1.5B LoRA 或 7B QLoRA | bf16/nf4，1–2×8–16 | A 约0.05s；B 0.5–2s |
| ③CPU/免费 T4 | 2L/128d，约0.5M | fp32(CPU)/bf16(T4)，16×2，128 | 0.5B | fp16，1×8 | CPU 秒级/步；T4 约1s |
| ④多卡 | 24L/1024d，约300M+ | bf16，4×4/卡，1024，DDP/FSDP | 7–14B LoRA | bf16，4×4/卡，DDP | 随卡数近线性加速（通信占比上升后递减） |

A 版选它的三个硬理由：其一，peasy-ai 的路线是"自研主体"，LoRA 冻结的底座永远不是你的权重，LoRA 适配器离开底座毫无意义；其二，手写循环里 forward/loss/step/checkpoint 每一行都可见，换 RMSNorm→自研_norm、换 SDPA→自研 attention 只改一处，HF Trainer 的抽象层反而挡路；其三，依赖只有 torch（连 numpy 都可省），与仓库"核心零依赖"的气质一致，日后把训练产物回落成 numpy 推理也容易。

B 版的两个正确使用方式：一是**同一数据集并行跑 A1 与 B1**，若 B 的 loss 正常下降而 A 不降，问题在 A 的模型/loss mask；若两者都不降，问题在数据或标签；二是**用 B 产出教师信号**（伪标签、蒸馏目标）喂给 A 的小模型训练，这是个人开发者把"自研小模型效果太差"往前推一步的现实手段，代价是承认底座参与了训练链路（需在论文/README 里写明）。

成本上，A 版的边际成本只有电费与你的时间；B 版本地同样零现金成本，但一旦上 7B 以上或多卡云，就按卡时付费，本报告不报具体价格，按"卡时 × 当日牌价"折算。时间上，A 版从零到"能按自己格式说话"是数小时到数天（30M 级有实跑佐证[8]）；B 版从零到"能按指令输出 intent 标签"是几十分钟。

## 八、分阶段落地路线图

路线图的原则是"每步都有一个能证伪的验收信号"，不达标不进入下一步，避免在错误层上堆复杂度。

表6：分阶段路线图与验收标准

| 阶段 | 动作 | 验收标准 | 预计投入 |
|---|---|---|---|
| P0 今天 | 跑 A3（CPU 字符级 200 步） | loss 从约 ln(V) 降至其 1/2 以下；存盘后重载生成不报错 | 30 分钟 |
| P1 本周 | A3 换成 peasy-ai tokenizer，断言 vocab 对齐 | encode→decode 往返一致；special token 不出现在生成文本 | 半天 |
| P2 本周 | 把 TextCNN 意图分类搬进 PyTorch，用 A 版循环微调 | 自建 300 条标注 val 准确率高于 Regex 匹配器 | 1–2 天 |
| P3 下周 | A1/A2 跑 MiniGPT，接入 JSONL pack 管线 | 续训第 1 步 loss 与中断前相差 <5%；loss 曲线写盘 | 2–3 天 |
| P4 并行 | B1/B2 用同一 JSONL 跑 LoRA 作对照 | A/B 两边 loss 趋势同向；记录 diff 到 README | 半天 |
| P5 2–4 周 | 逐层替换：RMSNorm→自研、RoPE→自研、attention→自研 | 同 seed 同 batch logits 最大误差 <1e-3 | 每周一个组件 |
| P6 视目标 | 换数据（扩到千万 token 级领域语料）或上全参 | val loss 连续 2 个 epoch 不降才换；全参仅在 ≥112GB 聚合显存时考虑 | 视资源 |

### 何时换架构、换数据、上全参

换架构的信号是"容量不够"而非"loss 不降"：在小数据上已能过拟合（train loss→接近 0）但 val 早停且加数据无效，说明是数据问题不是架构问题；只有在固定大数据上 train loss 也降不动、且加大 d/layers 明显改善时，才值得换架构。换数据的信号是 val loss 与 train loss 长期平行不收敛（欠拟合数据多样性），或生成内容重复度高——这时加 10× 干净数据比加 2× 参数划算，符合 Chinchilla 的比例直觉[9]。上全参的信号最严格：LoRA 在 r=64、target 全线性层后仍明显跟不上任务，且你有 ≥16 字节×参数量的聚合显存[5]；否则正确做法是继续 LoRA 或换更小底座全参（≤1B 全参在 24G 上可行，约16–18GB 模型状态加激活，需实测）。

对齐（第 4 层）放到 P4 之后：先用 peasy-ai 现有 intent + pipeline 置信度竞争做规则化对齐（输出走 `<intent>...</intent>` 模板、越界走 fallback responder），等 SFT 数据过千条再考虑偏好数据/DPO；RL 在"有明确候选标签"阶段是浪费，交叉熵就是直接可用的目标。预训练（第 5 层）在个人预算内只做到"30M 级、千万 token 领域语料、能自洽生成"为止，更大的预训练应明确外包给开源底座并通过 B 版接入。

## 九、成本与风险小结

### 数据截止与口径

本报告事实截止 2026年12月5日。仓库状态取自 Gitee 页面显示的 v1.14.1 与最新提交信息[1]；显存表取 Llama-Factory 估算表与第三方多表汇总的交集[5][6]；AMP/梯度累积/checkpointing/FSDP 规则取 PyTorch 与 HF 官方文档[2][3][4]；中文 token 效率取公开实测：Qwen/DeepSeek 类词表中文约 1.1–1.3 字符/token，Llama 3、cl100k 约 0.7–1.0 字符/token[10]；小模型实跑取单一公开基准[8]，nanoGPT 配置取官方仓库口径[7]；Chinchilla 20× 为论文经验法则[9]。

### 哪些是估算、哪些必须实测

表7：数字性质分级

| 数字 | 性质 | 处理 |
|---|---|---|
| MiniGPT 各档参数量 | 按 d/layers 手算，经验估算 | 脚本里打印 `sum(p.numel())` 核实 |
| A 版各档显存与 step 耗时 | 经验估算 | 必测：`torch.cuda.max_memory_allocated()` + 计时 100 步 |
| LoRA 16–24GB / QLoRA 约6GB | 公开表区间，随 seq/bs 变化大 | 必测，先 bs=1 探底再上调 |
| 全参 7B ≥112GB | 按 16 字节/参数推算[5] | 不必测，公式可靠 |
| 云端价格 | 本报告未引用 | 按卡时×当日牌价自算 |
| 30M 模型 18 分钟/14GB | 单一来源实跑[8] | 换卡换实现需复现 |

显式不确定项：peasy-ai 的 tokenizer 具体算法（BPE/字符/词级）、`textcnn.py` 的反向是否已有实现、memory"可学习"的更新规则，公开页面未展开，接入前需读源码确认；GitHub 同名 Ruby 项目与本项目无代码关联证据，标注"疑似同名项目，待用户确认"。

### 自研路线的现实边界

第一，自研的价值在"结构可控、可逐层替换、产物可回落 numpy"，不在"效果超过开源底座"——10–30M 从零训练的模型在中文知识、指令跟随上不可能追上 0.5B 预训练模型，这是数据规模决定的，不是代码决定的[9]。第二，自研最容易被低估的成本是调试基础设施：loss 曲线、续训一致性、词表版本断言、数据去重，这些不写就永远在"loss 不降"里打转；本报告第四章的速查表就是最小集合。第三，中文 token 效率直接决定你的数据账：同样一段中文，选 Qwen 类词表约 1.1–1.3 字/token，选 Llama 3/cl100k 只有 0.7–1.0 字/token[10]，同等语料下有效 token 数差三成以上；自训词表若做到 8k–32k 且偏中文，能显著省算力，但词表越大 Embedding+lm_head 越吃显存（32k×768×2×2 字节约 94MB，小模型里占比不小），需要实测权衡。第四，风险最高的一步是"词表变更后续训旧权重"，务必把 `vocab_size + tokenizer 文件 hash` 写进 checkpoint 并硬断言。第五，若三个月后目标变成"产品级对话"，诚实的选择是把 B 版底座放进 peasy-ai 的 ModelAdapter，自研部分退到路由、记忆、评测与安全层——那依然是自研，只是自研在了正确的一层。

## 引用来源

[1] https://gitee.com/siwpan98/peasy-ai
> peasy-ai 1.14.1 · added_tokens 纳入 HF 词表 ... fix: 1.14.1（added_tokens 纳入 HF 词表，decode 跳过特殊 token）... textcnn.py # 手写 TextCNN（仅 numpy）

[2] https://pytorch.ac.cn/docs/stable/notes/amp_examples.html
> scaler.unscale_(optimizer) unscales gradients held by optimizer's assigned parameters. ... Gradient accumulation adds gradients over an effective batch of size batch_per_iter * iters_to_accumulate

[3] https://huggingface.tw/docs/transformers/trainer_recipes
> activations scale with batch size and sequence length. Gradient checkpointing only saves certain activations and discards the rest.

[4] https://pytorch.ac.cn/docs/stable/fsdp.html?ref=alexdremov.me
> fully_shard registers forward/backward hooks to all-gather parameters before computation, and reshards parameters after computation.

[5] https://llamafactory.app/gpu-and-vram-requirements.html
> Full (bf16 or fp16 mixed) 32 120 GB ... Freeze / LoRA ... 16 16 GB ... QLoRA / QOFT 4 6 GB

[6] https://quantacloud.net/guides/lora-qlora-full-fine-tuning-vram
> Full fine-tuning with mixed-precision Adam needs 16 to 18 bytes per parameter before activations ... LoRA on a 16-bit base needs 16 to 24 GB at 8B

[7] https://github.com/karpathy/nanoGPT
> GPT-2 (124M) ... batch_size 12 gradient_accumulation_steps 5 * 8 ... Training time: 4 days (8 A100)

[8] https://robertsong2019.github.io/posts/nanogpt-scaling-benchmark-10m-30m-4090-2026-07.html
> 30M (TinyStories) ... 20000 ... 18 分钟 ... 55 ms ... 显存 14 GB

[9] https://boots-coder.github.io/LLM-101-CN/architecture/scaling-laws.html
> Chinchilla 最优比例 经验法则：最优训练 token 数 ≈ 20 × 参数量

[10] https://masonailab.com/insights/token-efficiency/
> Qwen 系列 ~4.8 ~1.1–1.3 ... Llama 3 系列 ~5.3 ~1.0 ... GPT-4 / cl100k_base ~5.4 ~0.7–0.8
