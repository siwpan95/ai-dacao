# 物理拆仓执行方案（2026-12-06）

> **取代** `docs/REPO-SPLIT-DECISION.md` 的「暂不物理拆仓」结论。
> 那份写于 2026-12-05，**前提是方法论还在 `packages/write/` 里**——拆 write 会把方法论一起带走，
> 所以当时判「暂不拆」是对的。2026-12-05 晚方法论已上提到 `packages/methods/`，
> **前提反转，结论也该反转**：现在拆，方法论留在主仓，只把内容仓分出去。

## 一、为什么现在是对的时机

| 时点 | write 里有什么 | 拆仓后果 | 结论 |
|---|---|---|---|
| 12-05 早 | 内容 + 工具 + **方法论四包** | 方法论被一起带走 | 暂不拆 ✅ |
| **12-06 现在** | 内容 + 内容工具 + PKM | **方法论留在 `packages/methods/`** | **可以拆** ✅ |

方法论已独立成库（219 文件 / 3.9MB），不再随 write 移动——这正是「拆仓」的前置条件。

## 二、实测数据（本机 @SIWPAN，2026-12-06）

| 项 | 实测 |
|---|---|
| `git subtree split --prefix=packages/write` | 处理 **146** 次提交，**55 秒** |
| 拆出的独立历史 | **25 个 commit**（只有触及 write 的提交） |
| 拆出内容体量 | **2669 文件 / 92.5 MB** |
| write 独立后能否跑 | ✅ `pkm_cli.py build` 成功：docs 1764，断链 311（指向方法论的链接，预期） |
| **submodule 在 `git archive` 里的表现** | **只输出空目录，不含内容**（小实验实测：`a.txt` 未进归档） |

### 预期收益

| 项 | 拆前 | 拆后 |
|---|---:|---:|
| tag 自动归档（Gitee 生成） | **149 MB** | **≈ 55 MB** |
| 再移走 `bundles/`（46MB 旧仓回退源） | — | **≈ 9 MB** |
| 源码 release 包（白名单） | 3.97 MB | 3.97 MB（不变） |
| 克隆 | 一把梭 | `--recurse-submodules` |

## 三、执行步骤（五步）

```bash
# 1 拆出独立历史（本地，可回滚）
git subtree split --prefix=packages/write -b tmp/write-split

# 2 建 write 独立仓并推送（**外部动作**：Gitee 新建 public 仓）
git remote add write-origin https://gitee.com/siwpan98/ai-dacao-write
git push write-origin tmp/write-split:master

# 3 主仓转 submodule（保持路径 packages/write 不变 → 训练管线零改动）
git rm -r --cached packages/write
rm -rf packages/write                      # 工作区由 submodule 重建
git submodule add https://gitee.com/siwpan98/ai-dacao-write packages/write
git commit -m "refactor: write 拆为 submodule，方法论留在主仓"

# 4 验证（11 项门禁 + 训练链路）
cd packages/write && npm run check            # 内容侧闸门
cd ../.. && python main.py status             # 四行 + peasy.available
python tools/build_lm_corpus.py --dry-run     # 训练语料仍能抽
python tools/check_methods_registry.py        # 方法论注册表

# 5 发版
python tools/make_source_release.py --tag v1.2.0
python tools/publish_gitee_release.py --tag v1.2.0
```

## 四、必须接受的三个代价

| 代价 | 影响 | 缓解 |
|---|---|---|
| **克隆要递归** | `git clone --recurse-submodules`，否则 `packages/write` 是空目录 | README 写清；CI 加 `GIT_SUBMODULE_STRATEGY: recursive` |
| **write 独立后跨根链接断** | 311 条指向方法论的链接解析不到（PKM 降级单根，**不崩**） | ①接受；②或 write 仓也挂 methods submodule（形成 methods ← write ← ai-dacao 三层） |
| **主仓历史仍含 write** | 旧 tag `v1.0.0` / `v1.1.0` 的自动归档仍 149MB，删不掉 | 可接受：历史不可改；新 tag 才是干净起点 |

## 五、不做什么

- **不用 `gitignore`**：对已跟踪文件无效（实测：加 ignore 后 `ls-files` 仍 2669、`archive` 仍 92.5MB）。
- **不用 `git rm --cached` 了事**：那样 write 直接脱离版本控制，**正文失去 git 历史**。
- **不用 Git LFS**：正文是纯文本 md，LFS 适合二进制；且 LFS 有配额。
- **不做 `filter-repo` 重写主仓历史**：会改所有 commit hash，收益（旧 tag 变干净）不值风险。

## 六、回滚

前三步全部可在本地撤销：

```bash
# 若第 3 步后发现问题
git reset --hard HEAD~1                    # 回到 submodule 之前
rm -rf packages/write .gitmodules
git checkout -- packages/write             # 恢复原目录
```

第 2 步推送到新仓是**只增不改**（新仓），不影响主仓；即使后悔，删掉新仓即可。

## 七、待确认

1. 独立仓名字：`ai-dacao-write`（建议）还是别的？
2. 跨根链接断链：**接受**，还是给 write 也挂 methods submodule（三层）？
3. 是否同步移走 `bundles/`（46MB 旧仓回退源）？拆仓后它的价值下降。
