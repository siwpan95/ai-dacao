# 接入一个新品类（三步）

> 为什么有这一页：这个包以前只服务一本书，`config.base.json` 里躺着一整套
> 那本书的实测值（每章 3000 字、六条文风红线、指纹词库）。新品类一 `use`
> 就会**静默继承别人的规矩**——名义通用，实际是照抄一本书。
> 2026-12-05 起这些值全部下移到 `profiles/<品类>/`，本目录给新品类一个明确起点。

## 三步

```bash
cd packages/methods/通用润色包

# 1 复制模板
cp -r profiles/_template profiles/<品类名>      # 小写+连字符，如 xianxia、short-story

# 2 填参数（至少填 min_han，否则 use 会被拒绝）
#    打开 profiles/<品类名>/profile.json，按 _字段说明 逐项填

# 3 切换并自检
python tools/profile.py use <品类名>
bash tools/selftest.sh
```

## 必填与建议

| 级别 | 字段 | 说明 |
|---|---|---|
| **必填** | `min_han` | 每章汉字下限。**按品类平台要求定**，不是通用值 |
| 建议 | `target_han` | 目标带，brief 算扩写量用 |
| 建议 | `forbid_fullwidth_paren` | 网文平台常禁；文学刊物不禁 |
| 建议 | `style` / `quality` / `deslop` / `voice` / `endhook` | 都要用**本品类 30+ 章实测**填，不要沿用别的品类 |

缺 `min_han` 时 `profile.py use` 会直接报错并指出文件位置——这是故意的，
避免工具的兜底默认（3000）悄悄生效。

## 参数从哪来

- **平台规则**：字数下限、括号/标点禁令、章末钩子强度（问平台编辑或看投稿要求）
- **本品类实测**：`style` / `quality` 的阈值，拿 30+ 章原稿跑 `tools/stats.py` 取分位数
- **不要**：从 `profiles/shushan/profile.json` 抄。那是《凡人登天路漫漫》一本书的基线

## 参考

- `profiles/shushan/` —— 一个填满的实例（蜀山，网文品类）
- `docs/20-多项目配置分层.md` —— 分层机制的设计说明
- `tools/profile.py list` —— 看现有品类
