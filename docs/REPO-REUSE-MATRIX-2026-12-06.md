# 全仓复用决策矩阵（64 仓，2026-12-06）

> 触发：用户指出「那么多项目，你只查了点名的 superengine」。本文件是对 `G:\repos` 下
> **全部 64 个 git 仓**的逐仓扫描结论（README 首段 + 关键符号 grep + 必要时读源码），
> 按「对本项目训练链的用途」分级。**不是所有仓都相关**，无关的明确列为 D 类，不硬凑。

## A 类：直接补训练链（可立即用）

| 仓 | 实测证据 | 用途 | 状态 |
|---|---|---|---|
| **webcopier** | README v5.3：6 种正文提取 + 反爬（ddddocr 验证码、curl_cffi TLS、身份池轮换） | **解决正文语料缺失**：抓目标域（仙侠/克苏鲁）小说正文，补 `packages/write/正文` 之外的独立语料，绕开 submodule 依赖 | 管道现成，未接 |
| **guji_puller** | 实测 `1910-1917/markdown/` **1008 篇**、`1950-1953` 235 篇，中位 **205 字/篇**（段落级） | 造 `continue` 任务的段落语料（本仓现有语料全是 28 字单句，continue=0 的根因） | 语料在，**域是文史非小说**，需标 domain 单独存放 |
| **allin-PKM** | 知识库 + catalog（含 `repos/ai-dacao.md`） | 训练数据资产台账：把 sft_v1 / preferences / 冻结集登记为可检索资产 | 可接 |

## B 类：范式可迁移（方法论，已部分落地）

| 仓 | 可迁移的范式 | 落地情况 |
|---|---|---|
| **superengine** | `visualgate` 三纪律：只比数据层 / 分项报差异 / **失败绝不自动更新基线** | ✅ 已落 `tools/eval_gate.py` |
| **govrule** | **基线棘轮**（ratchet）：判据基线只能单调不降 | ✅ 已落 `eval_gate --force-reset` 例外机制（实测：0.90→0.80 被拒） |
| **lab** | 跨语言**循环赛 runner**（`tournament/`）+ 每日 03:00 自动化 + 黄金值/不变量测试 | 待迁移：可作 pass^3 多任务基准的 runner 骨架（20 任务 × 3 次） |
| **weiqi_lab** | `ENGINE_STRENGTH.md` 强度评估 + 移植不变量 | 待迁移：能力回退判据的「不变量」写法 |
| **allin-governance** | 可执行门禁 + 仓库体检 + 机器事实采集 | ✅ 已在用（CI 门禁） |
| **four-repo-env** | 三层路由 + VM 冒烟 + 会话内复制文件 | ✅ 已用（65 轮 soak） |

## C 类：场景与数据生成（间接，做 SFT/偏好对的场景来源）

| 仓 | 潜在用途 | 注意 |
|---|---|---|
| **roleplayer** | 跑团模拟器：天然的多轮对话 + 规则判定场景 | 可生成「选择分支」→ 真实玩家选择即偏好对，比人工构造的句序打乱更贴近真实偏好 |
| **running-group-simulator / skyrim-lifeline / tavern-rogue / novel-reader** | 叙事/角色扮演场景 | 同上；但都需人工确认输出质量，不能直接当金标 |
| **worldbuilder** | 纯 numpy 程序化生成（地名/地形/生物） | 可作 SFT 的 prompt 种子（「根据这个设定写一段」），不是语料 |
| **agent** | 总控契约 / 五仓 contract | ✅ 已用 |

## D 类：与本训练链无关（明确排除，避免下次再扫）

3dworld / 3dworld-demos / 3dworld-globe / an-engine / anatomy3d / art_video_gen /
audio-pipeline / audio-separator / backroom / bilibili-helper-py / bloodmusic /
board-replay / cordis-browser / cordis-py / cordis-snake / cordis-table-app /
cordis-text-game / csmusic / d20-table-link / dev-toolkit / dict-scene-engine /
docx-converter / dsh-release-archiver / dungeon / dwarf-scrolls / game-prototypes /
magic-tower / markdown / media-prototypes / mirsolo / moba_battle_platform /
music-prototypes / musickit / niulai / particlefx / piano / players-unified /
pluginplayer / private-radio-stations / pywallpaper / radio_special_instruments /
remix / sin-virtue-cordis-host / video-generator / worldwright

（引擎/音频/视频/3D/游戏/工具类，与「中文文本 SFT + 偏好对齐 + 评测门禁」无交集。）

## 立即执行顺序（按对训练链的解锁价值）

1. **webcopier 抓目标域正文** → 补 `continue` 语料（当前最大缺口：0 条续写样本）
2. **guji_puller 段落语料**做辅助域 continue（标 domain=literature/history，不进主集）
3. **lab tournament 骨架** → pass^3 多任务基准（报告要求 20 任务含 1 个故意失败）
4. **roleplayer 分支选择** → 真实偏好对（替代当前「句序打乱」的构造负例）

## 本次已落地的两件

- `eval_gate` 加**基线棘轮**（govrule 范式）：`--record` 时若新准确率低于旧基线则拒绝，
  必须 `--force-reset --reason`；实测 0.90→0.80 被拒、force 后写入 `ratchet.previous_accuracy` 与 `reset_reason`。
- 逐仓矩阵本文件（64 仓全覆盖，A/B/C/D 四级）。

---
*扫描：WorkBuddy 会话 2026-12-06-10-17-28；证据以各仓 README/源码实测为准。*
