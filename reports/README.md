# reports/ —— chat-eval 评测结果留档

## 这是什么

`chat-eval-*.json` 是对 `ai-dacao` 对话模型做能力评测的**原始运行记录**，共 8 份：

| 文件 | 套件 | 题量 | 通过 | 通过率 | 被评模型 |
|---|---|---|---|---|---|
| `chat-eval-v1.json` | `data/eval_chat_v1.jsonl` | 50 | 44 | 0.88 | `/_models/merged/sft-v2-213` |
| `chat-eval-v1-system2.json` | `data/eval_chat_v1.jsonl` | 50 | 47 | 0.94 | `/_models/merged/sft-system-v2` |
| `chat-eval-v1-selfcheck.json` | `data/eval_chat_v1.jsonl` | 50 | — | — | `/_models/merged/sft-system-v2`（2 轮自检） |
| `chat-eval-system-v1.json` | `data/eval_chat_v1.jsonl` | 50 | 48 | 0.96 | `/_models/merged/sft-system-v1` |
| `chat-eval-v2-baseline.json` | `data/eval_chat_v2.jsonl` | 150 | 126 | 0.84 | `/_models/merged/sft-v2-213` |
| `chat-eval-v2-system.json` | `data/eval_chat_v2.jsonl` | 150 | 133 | 0.8867 | `/_models/merged/sft-system-v1` |
| `chat-eval-v2-system2.json` | `data/eval_chat_v2.jsonl` | 150 | 137 | 0.9133 | `/_models/merged/sft-system-v2` |
| `chat-eval-v2-selfcheck.json` | `data/eval_chat_v2.jsonl` | 150 | — | — | `/_models/merged/sft-system-v2`（2 轮自检） |

## 仅供参考

- 这些是**历史运行的快照**，不是当前环境的可复现基线；模型目录可能已改名或删除。
- `model_dir` 已按铁律 5 **去符盘**（原 `G:/_models/...` → `/_models/...`），`suite` 已改为**仓内相对路径**；原绝对路径不再保留。
- 每份 JSON 顶层带 `_disclaimer` 字段（ASCII 转义存储），内容与本文件同义。
- **唯一可当基线用的是 `chat-eval-v2-baseline.json`**（v2 套件 150 题的基准分 0.84）；其余为对比运行与自检记录。

## 入库说明

这 8 份文件原先为工作区未跟踪产物（从未入库）。2026-12-08 按用户指示入库留档，入库时一并做了路径去符盘与相对化处理。
