# 风格指纹库（统计量，不含原文）

来源：`guji_puller/kanseki/library`（公有领域库）。**只存统计量**，YAML 里没有任何可还原的正文；
语料版权由 `guji_puller` 的 manifest 标注（均为 `public-domain-claim`）。

## 现代作家（3 个）

语料经 `guji` 正规管线拉取：manifest 登记书目 → `kanseki/pull.py pull`（noveldown 适配器）→ library。
作者均卒满 50 年（中国境内公有领域）；只存统计量。

| id | 作品 | 句数 | 字数 | 平均句长 | CV | 短句 | 长句 | 逗号/千字 |
|---|---|---|---|---|---|---|---|---|
| `modern-luxun` | 鲁迅·呐喊 | 2,201 | 52,358 | 23.8 | 0.74 | 38% | 20% | 70.4 |
| `modern-laoshe` | 老舍·骆驼祥子 | 5,990 | 132,607 | 22.1 | 0.65 | 38% | 15% | 74.0 |
| `modern-zhuqizq` | 朱自清·背影 | 1,916 | 38,040 | 19.9 | 0.63 | 42% | 8% | 62.9 |

## 古籍（5 个）

| id | 书名 | 句数 | 字数 | 平均句长 | CV | 短句(≤15) | 长句(>35) | 逗号/千字 |
|---|---|---|---|---|---|---|---|---|
| `guji-lunyu` | 论语 | 1,567 | 19,763 | 12.6 | 0.52 | 72% | 1% | 78.6 |
| `guji-mengzi` | 孟子 | 2,826 | 42,027 | 14.9 | 0.56 | 63% | 3% | 83.1 |
| `guji-zhouyi` | 周易 | 2,321 | 28,701 | 12.4 | 0.55 | 75% | 1% | 109.0 |
| `guji-hongloumeng` | 红楼梦 | 38,349 | 812,085 | 21.2 | 0.62 | 40% | 12% | 70.2 |
| `guji-tangwen` | 唐文续拾 | 7,341 | 150,878 | 20.6 | 0.95 | 57% | 14% | 94.4 |

## 用法

```bash
paixu-textgen --fingerprint-list --fingerprint-dir fingerprints/classics
paixu-textgen --style-check data/contrast --style-profile fingerprints/classics/guji-hongloumeng.yaml
paixu-textgen --select-style out.txt --fingerprint guji-hongloumeng --fingerprint-dir fingerprints/classics -n 300
```

## 选样有效性（实测）

同一批 800 条生成文本，选 300 条；对比「全量」「随机 300」「按指纹选 300」到目标的距离：

| 目标 | 全量 | 随机 300 | 指纹选 300 | 相对随机 |
|---|---|---|---|---|
| 红楼梦 | 0.384 | 0.417 | **0.338** | −0.079 |
| 鲁迅 | 0.366 | 0.352 | **0.280** | −0.072 |
| 老舍 | 0.374 | 0.360 | **0.333** | −0.027 |
| 朱自清 | 0.415 | 0.408 | **0.294** | −0.114 |

四个目标全部优于随机，说明直方图配额确实在起作用的；但这是**分布层**的验证，
不等于「像某作者」——单句的 Delta 类指标在小样本上本就不稳（<2,000 字），
指纹只对整组有意义。

## 边界

- 这是**古汉语/文言**指纹，与白话文的句长、标点分布不可直接比；评现代稿请用现代语料另建。
- 指纹是相对参考，不是作者鉴定；同一作者不同题材也会漂移。
- 新增书目：`--fingerprint-build <id> --fingerprint-from <文本或目录> --fingerprint-dir fingerprints/classics`，
  并在本表登记来源与许可。

## 重建

```bash
for b in lunyu-dzg mengzi-dzg zhouyi-dzg hlm-xg twxs-zd; do
  paixu-textgen --fingerprint-build "guji-$b" \
    --fingerprint-from "../guji_puller/kanseki/library/$b/全集.md" \
    --fingerprint-dir fingerprints/classics
done
```

（重建前先确认 `guji_puller/kanseki/manifest.json` 里对应书目的 `license` 仍是公有领域。）
