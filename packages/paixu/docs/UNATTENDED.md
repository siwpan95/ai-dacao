# 无人值守：把「等人审」从流程里删掉

> 程序化管理的前提是权责清晰：自动评审在自己职权内做 accept/reject/park，不等待、
> 不请示。人只在「park 审计」里出现，且不是必经环节。

## 一轮流程

```
write 索引（40 ms）
  → 生成 N 条 → archive
  → auto_review：规则硬门 + 模型置信度
      + accept / - reject → ledger
      ? park → parked（不阻塞、不进训练）
  → summary.json（覆盖率/接受率/拒绝率）
```

命令：

```bash
python tools/unattended.py --write ../write \
  --model output/model.json --policy output/policy.json -n 20
```

## 本轮实跑

| 项 | 结果 |
|---|---|
| write 资产 | 29 卡 / 25 模板 / 1 润色 profile（索引 40 ms） |
| 生成 | 20 条 |
| 自动评审 | **accept 0 / reject 20 / park 0**，coverage 100% |
| 人工 | **0 次介入** |
| 退出码 | 0，不阻塞 |

## 阈值校准的真相

用「鲁迅（未参与训练）vs 生成稿」做程序化金标：

- 训练 CV 1.0，**留出集只有 0.567** —— CV 是假的（同源泄漏/分组不当）；
- 扫 0.50–0.99，没有任何阈值达到 precision ≥0.95；
- 所以 policy 落到 0.95，实际表现为「全部拒绝」。

这不是流程失败，是**模型不配无人审**。自动评审目前只能当「AI-like 过滤器」，
不能当质量裁判。

补充一次「全校准」的反例：拿全 write（112,225 条人写）对 200 条机器跑，
得到 precision 0.982 / coverage 0.978 / 阈值 0.5 —— 看似完美，其实是
**99.8% 人写基线**的假象：模型全判 human 也能有这个精度。金标必须**平衡**，
且按来源分层；不平衡的 precision 不能用来开 accept。

## 结论

1. **流程已无人阻塞**：没有 review.md、没有等人填的 +/-；
2. **模型层不可信**：留出精度 0.567，不能给 accept；
3. **park 是安全阀**：不确定的不进训练、不挡生产，后续程序抽样审计；
4. 下一步必须换金标：HC3（CC-BY-SA，人 vs ChatGPT）或更多公有领域对照，
   重训 + 重新校准，达标后才开 accept 档。

## 不做的事

- 不把「CV 1.0」当模型能力；
- 不在无人审时放开 accept；
- 不用规则硬门替代质量判断——它只能拦明显坏样本。
