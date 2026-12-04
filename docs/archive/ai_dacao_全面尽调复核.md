# ai-dacao 全面尽调复核与跨仓一致性研究（siwpan98/ai-dacao @ master，截至2026年12月5日）

## 摘要

结论先行：**结构可信、可安装性不可信、评测尚不能作决策依据；值得继续投入，但下一阶段必须是「收口证据」而不是「再加功能」**。

1. 架构不是空壳。`stack/cordis.yml` 配置树 + `stack/registry.py` 白名单 + 六个服务 + `app/wiring.py` 端口化装配是真实源码，pipeline 实为 10 阶段（scan/generate/check/gate/train/eval/review/select/evolve/span），`state.json` 原子写（`os.replace`）+ `PipelineLock`（`O_EXCL` + PID 存活探测）+ 每阶段 `input_hash` 跳过逻辑均逐行可见[2][3]。这是本项目工程水准最高的部分。
2. 但「装得上、跑得起来」这条链有三处断点：`pyproject.toml` 的 `packages` 只声明 `stack`、`stack.services`，`packages/{write,paixu,peasy-ai}` 三个子包与 `app/`、`adapters/`、`ports/` 均未被 setuptools 声明；quality 实际经 `adapters.quality_inproc` 直接 `from easy_ai.quality import QualityService`，stdio 分支起 `python -m easy_ai quality serve`，**两种 transport 都硬依赖 `easy_ai` 可导入**，而 `peasy-ai>=1.8,<2` 是否真在 PyPI 发布本轮无法证实（PyPI 页面被 CAPTCHA 拦截）[4][5]。
3. CI 绿灯证明力接近于零。`tools/eval_gold.py --check-only` 只统计金标条数与 good/bad 分布后 `return 0`，不加载模型、不算指标；CI 全量只跑 status + check-only + `packages/paixu/tests`，不跑 ai-dacao 自身 pytest，也不跑 eval[6][1]。
4. 跨仓出现一条**硬性不符**：README/HANDOFF/RETROSPECTIVE 均称「旧三仓远端已删并复核 404」，但本轮 `siwpan98/peasy-ai` 页面可正常抓取，已推 v1.13.0、最新提交「刚刚」[10]。「旧仓 siwpan/easy-ai 删仓重建为 peasy-ai」与「ai-dacao 的三个旧仓远端删除」被混写成同一件事，实际不是。
5. 实跑验证为**零**。clone / archive / raw / OpenAPI 全部 403（`policy_default_denied`），与上轮 peasy-ai 完全一致；所有 rc=0、bundle verify、479/127、0.924 等数字一律「待本地复现」。

与上轮 peasy-ai 的异同：相同点是「结构真实、文档跑在证据前面、双路径 siwpan/siwpan98、实跑为零」；不同点是 ai-dacao 的**状态机与原子写比 peasy-ai 的 checkpoint 更完整**（有 per-stage input_hash），但**安装与依赖链更脆**（peasy-ai 零依赖 vs ai-dacao 硬依赖一个未能证实已发布的 PyPI 包），且新增了「远端已删」这一类可被外部一条 URL 直接推翻的事实性声明。

## 一、复核范围、证据口径与限制

本次复核对象是 Gitee `https://gitee.com/siwpan98/ai-dacao` 的 master 分支，页面显示所有者 `siwpan / ai-dacao`、克隆地址 `siwpan98`；用户快照为 21 次提交、最新 `a8d69a6`，本轮抓取期间仓库仍在推进（bundles 目录页已显示 60 次提交，`data/ledger.json` 的 `generated_at` 为 2026年12月5日 00:58:30）[9][12]。复核覆盖委托给定的四条主线：落地度与自洽性、技术实现质量、评测可复现性、与 peasy-ai 的跨仓一致性，并沿用上轮 peasy-ai 报告的证据分级与「声明→证据→判定」写法。

### 证据分级（沿用上轮，四级）

- **源码可见**：经 Gitee blob 页面读到真实代码行，可判断「代码里写了什么」，不能判断「跑起来是什么结果」。
- **页面可见**：首屏、目录树、文件清单、提交说明，只证明文件存在与归属，不证明正确。
- **作者自述**：README、HANDOFF、docs/、BASELINE 中的陈述，包括「实测 rc=0」「verify 通过」，一律是声明。
- **实跑验证**：本轮为**零**。任何「status rc=0」「git bundle verify 通过」「accept 0 / audit 1」「0.924 → fast_accept」都不是本次测得。

### 出站限制（与上轮完全一致）

`git clone https://gitee.com/siwpan98/ai-dacao.git` → 403；`repository/archive/master.zip` → 403，body 为 `{"title":"Request denied","status":403,"detail":"No policy rule matched the request","reason":"policy_default_denied"}`；`raw/master/README.md` → 403；`api/v5/repos/siwpan98/ai-dacao` 与 `/contents/pyproject.toml` → 403；PyPI 项目页返回 CAPTCHA 挑战页；`siwpan/peasy-ai`（无 98）与 `packages/peasy-ai` 目录页均不可获取。唯一可用通道是 `blob/master/<path>` 与 `tree/master/<path>` 页面原文。因此**未执行**任何 `pip install`、`python main.py status/eval/pipeline`、`pytest`、`git bundle verify`。

### 本轮取得原文的文件

`stack/services/{peasy_service,pipeline_service,lock,govrule_service}.py`、`app/wiring.py`、`adapters/{quality_inproc,quality_stdio}.py`（页面摘要 + 关键行）、`tools/eval_gold.py`、`agent.contract.yml`、`README.md`、`LICENSE`、`data/ledger.json`、`docs/PEASY_CONTRACT.md`；目录级证据：`adapters/`、`bundles/`、`docs/`、`stack/services/`、`vendor/`。**未获取**（不推测实现）：`write_service.py`、`span_service.py`、`evolve_service.py`、`adapters/quality_inproc.py` 全文异常分支、`packages/peasy-ai/**` 全部内容、`vendor/cordis/**` 源码与许可证文件、`stack/cordis.yml` 完整字段、`eval/gold.jsonl` 全 32 条、`main.py` 全文分支、`bundles/*.bundle` 二进制。

### 时点差异声明（重要）

用户页面快照（21 提交、`a8d69a6`、README 写 `peasy: {'available': True, 'backend': 'NeuralIntentClassifier'}`、边界段写 tokenizer 默认 `F:/models/...`、快速开始 8 条命令）与本轮 blob 抓取内容**不是同一版本**。本轮 README 的 status 快照已变为 `peasy: {'available': True, 'contract': 'peasy.quality.manifest/v1', 'model_ready': True, ...}`，快速开始扩为 11 条（含 `python main.py eval`、`ledger`、`route`、`bench`），文档清单新增 RESEARCH-2026-12-04 / REFACTOR-PLAN / BASELINE-2026-12-04 / CONSTRUCTION-PLAN，并新增 `eval/gold.jsonl`（32 条）与 `data/ledger.json`；边界段现文为「Cordis 运行时默认取同级目录的 allin/vendor/cordis/src（CORDIS_SRC 可覆盖）；换机时保持 ai-dacao 与 allin 同根目录布局即可，无硬编码盘符」，**已不含 `F:/models/...` 表述**[7]。下文凡涉及 tokenizer 路径，均以「快照版 vs 当前 blob」分别标注，任一方都不视为最终稳定版。

### 本地复核命令清单（请在项目根目录、隔离环境执行）

```bash
# 0. 身份与版本
git remote -v; git rev-parse HEAD; git log --oneline | wc -l
git bundle verify bundles/write.bundle; git bundle verify bundles/paixu.bundle
git bundle verify bundles/peasy-ai.bundle        # 对照 README「均 verify 通过」
git ls-tree -r --name-only HEAD | grep -i "REFACTOR"   # 核实有无带空格文件名

# 1. PyPI 可用性（本报告最关键的未验证项）
python -m venv /tmp/v && . /tmp/v/bin/activate
pip index versions peasy-ai        # 无 >=1.8,<2 则 CI smoke 必挂
pip download "peasy-ai>=1.8,<2" -d /tmp/dl && ls /tmp/dl
pip install "peasy-ai>=1.8,<2" && python -c "from easy_ai.quality import QualityService; print(QualityService)"

# 2. 打包范围：验证 pip install 后子包是否可导入
python -m venv /tmp/inst && /tmp/inst/bin/pip install .
cd /tmp && /tmp/inst/bin/python -c "import main, stack, app, adapters, ports; print('ok')"
/tmp/inst/bin/python -c "import write, paixu, easy_ai; print('subpackages ok')"  # 预期失败即证实缺口
/tmp/inst/bin/python -c "from importlib.metadata import version; print(version('ai-dacao'))"

# 3. extras 矩阵
for e in textgen ml cst gguf peasy govrule dev; do
  python -m venv /tmp/$e && /tmp/$e/bin/pip install ".[$e]" >/dev/null 2>&1 \
  && echo "$e OK" || echo "$e FAIL"
done

# 4. 入口与退出码
python main.py status; echo "status rc=$?"       # 期望 0；缺服务应 2
python main.py --list-stages 2>/dev/null || python main.py pipeline --list-stages
python main.py route --text "认知层面拉齐，生态层面赋能"; echo "route rc=$?"
python main.py eval | python -m json.tool; echo "eval rc=$?"
python main.py ledger
python main.py pipeline -n 2; echo "rc=$?"; python main.py pipeline --resume; echo "resume rc=$?"
cat output/pipeline/state.json | python -m json.tool | grep -E '"status"|input_hash|fingerprint'

# 5. 测试（CI 不跑这些，必须手动补）
python -m pytest packages/paixu/tests -q | tail -1
python -m pytest tests packages -q --collect-only 2>&1 | tail -3
python tools/eval_gold.py --check-only; python tools/eval_gold.py  # 后者才是真指标

# 6. transport 对拍（in_process vs stdio 逐字段）
AI_DACAO_QUALITY_TRANSPORT=in_process python main.py status
AI_DACAO_QUALITY_TRANSPORT=stdio python main.py status
AI_DACAO_QUALITY_TRANSPORT=bogus python main.py status; echo "rc=$? (应 2)"

# 7. 锁与并发：两个进程同时 pipeline，第二个应 RuntimeError 而非写坏 state
python main.py pipeline -n 1 & python main.py pipeline -n 1 & wait
kill -9 $(pgrep -f "main.py pipeline" | head -1); python main.py pipeline --resume

# 8. 可移植性守门（M0 验收原文要求 grep F:/models 为空）
grep -RIn "F:/models\|G:/\|siwpan/\|ai-dacio\b\|127 passed" --include='*.py' --include='*.yml' --include='*.md' --include='*.toml' . | head -40
env -u CORDIS_SRC AI_DACAO_TOKENIZER=vendor/tokenizer/deepseek-r1-1.5b.json python main.py status

# 9. CI 真实运行记录
curl -s "https://gitee.com/api/v5/repos/siwpan98/ai-dacao/commits/HEAD/statuses" | python -m json.tool
# 10. 远端存活核验（对照「旧三仓 404」自述）
for u in siwpan98/peasy-ai siwpan/peasy-ai siwpan/easy-ai siwpan95/ai-dacao siwpan/ai-dacao; do
  echo -n "$u "; curl -s -o /dev/null -w "%{http_code}\n" "https://gitee.com/$u"; done
```

## 二、审计证据表

判定口径：**成立**＝源码可见且与声明一致；**存疑**＝方向对但边界/条件未证明或存在版本漂移；**不符**＝与声明直接冲突；**未验证**＝需实跑或文件未获取。共 34 条，覆盖配置层、实现层、文档/评测层与跨仓一致性层。

表1：三层声明与跨仓一致性审计判定（34 条）

| # | 声明（来源） | 证据（等级） | 判定 |
|---:|---|---|---|
| 1 | 唯一入口、退出码 0/1/2（main.py docstring） | 源码可见：docstring 与 status 分支 `len(services)==len(SERVICE.ids) and peasy.available and span.ok` 否则 2 | 成立（分支）/未验证（实跑 rc） |
| 2 | 六个服务挂载（cordis.yml/main.py） | 源码可见：`SERVICE.ids=("write","paixu","peasy","span","pipeline","evolve")`；registry  six 项一致 | 成立 |
| 3 | 服务顺序一致 | cordis.yml 顺序 write/paixu/peasy/evolve/pipeline/span ≠ main.py 顺序 | 存疑（无功能影响，易误读） |
| 4 | 白名单 registry，未登记 id 抛 KeyError | 源码可见：`resolve()` KeyError；但 services 目录实有 govrule_service.py、lock.py 不在白名单 | 成立（白名单）/存疑（孤儿文件） |
| 5 | govrule 为「可选裁判」 | 源码可见：未注册 registry；`available()` 查 `govrule` spec 或 `../govrule/pyproject.toml`；不可用返回 `verdict: Skip`；调用方未获取 | 存疑（接线未证实） |
| 6 | pipeline 四阶段（RETROSPECTIVE） | 源码可见：STAGE_SPECS 为 10 阶段含 gate/train/eval/review/evolve | 不符（文档漂移） |
| 7 | pipeline `scan→generate→check→span`（README 快速开始） | 源码可见：实际顺序 scan/generate/check/gate/train/eval/review/select/evolve/span | 不符（文档漂移） |
| 8 | 服务表 `scan→generate→train→review→select→evolve→check→span`（README） | 与 STAGE_SPECS 顺序及 eval/gate 缺失不一致 | 不符 |
| 9 | `--resume` 可跳过已完成阶段 | 源码可见：`if resume and previous.get("ok") and previous.get("input_hash")==input_hash: previous["status"]="skipped"` | 成立（条件明确） |
| 10 | 断点续跑不写坏 state | 源码可见：`state.json.tmp` + `os.replace`；`with PipelineLock(out/"state.lock")` 包裹 `_run` | 成立（原子写）/未验证（kill -9） |
| 11 | 并发安全（PipelineLock） | 源码可见：`os.open(O_CREAT|O_EXCL|O_RDWR)` + 读 PID + `os.kill(pid,0)`/Win `OpenProcess`，重试 2 次后 RuntimeError；非 fcntl 内核锁 | 存疑（PID 复用/网络盘 O_EXCL 语义未证） |
| 12 | 阶段失败可诊断 | 源码可见：`status=failed, ok=False, error=str(exc)[:300]` | 成立 |
| 13 | pip install 后可用（README 快速开始） | 源码可见（pyproject）：`packages=["stack","stack.services"]`、`py-modules=["main"]`；`app/ adapters/ ports/ contracts/ packages/*` 未声明 | 不符（装完 import app/adapters 必失败，待本地复现） |
| 14 | 核心依赖仅 pypinyin | 源码可见：`dependencies=["pypinyin>=0.50"]`；与 peasy-ai `dependencies=[]` 不同 | 成立（声明层面） |
| 15 | peasy 走 in_process，可切 stdio | 源码可见：`app/wiring.build_quality` 读 `AI_DACAO_QUALITY_TRANSPORT > transport > config.transport`，别名 local/inproc/bridge，未知值 ValueError | 成立 |
| 16 | build_quality 来自内嵌 peasy-ai 子包 | 源码可见：`from adapters import InProcQuality, StdioQuality`；inproc 内 `from easy_ai.quality import QualityService`；stdio 起 `[python,-m,easy_ai,quality,serve]` | 不符（既非内嵌子包直连，也非自实现；仍依赖可导入的 `easy_ai`） |
| 17 | status 返回 contract 字段 | 源码可见：`manifest.get("schema")` → `peasy.quality.manifest/v1`；异常时 `{"available":False,"error":...[:160]}` | 成立 |
| 18 | `peasy-ai>=1.8,<2` 可安装 | pyproject/CI 源码可见；PyPI 页面被 CAPTCHA 拦截，未能证实存在该版本 | 未验证（P0 最高优先） |
| 19 | CI 锁 1.1.0 曾长期为红，12-04 改 >=1.8,<2 后干净 venv rc=0（HANDOFF） | ci.yml 现为 `peasy-ai>=1.8,<2`（页面可见）；rc=0 为作者自述，且若走 PyPI 则与 #18 同风险 | 存疑（解释合理，证据缺） |
| 20 | CI 守质量门 | 源码可见：smoke 仅 `status` + `eval_gold.py --check-only` + `packages/paixu/tests`；`--check-only` 只打印 gold/good/bad 后 return 0 | 不符（无模型、无指标、无 ai-dacao 自身测试） |
| 21 | CI 用 Python 3.13 | 源码可见：`setup-python@v5 python-version 3.13`；pyproject `requires-python>=3.11` | 成立（但未测 3.11 下限） |
| 22 | write-gate 已进 pipeline gate 阶段 | STAGE_SPECS 含 gate（源码可见）；write_service.py 未获取，CI 用 `AI_DACAO_SKIP_SYNC=1` | 存疑（接线与 Skip 语义未验证） |
| 23 | tokenizer 默认仓内词表、换机口径一致（cordis.yml 注释） | 源码可见：`span.config.tokens=vendor/tokenizer/deepseek-r1-1.5b.json`，相对仓根解析，`AI_DACAO_TOKENIZER` 可覆盖 | 成立（配置层）；vendor/tokenizer 实有目录（页面可见） |
| 24 | README 快照「tokenizer 默认 F:/models/...」 | 当前 blob 边界段已改为「无硬编码盘符」；但 HANDOFF 仍写 `G:/repos/ai-dacao`、`G:/_archive-ai-dacao/...`、`G:/repos/allin/...` | 不符（快照已修，HANDOFF 未修） |
| 25 | CONSTRUCTION-PLAN M0「grep F:/models 为空」 | 计划原文如此（作者自述）；无自动化守门测试可见 | 存疑（验收项无测试承载） |
| 26 | HANDOFF 归档路径 `G:/_archive-ai-dacio/` | 与 README `G:/_archive-ai-dacao/` 拼写不一致（页面可见） | 不符（文档错误） |
| 27 | 金标可复现评测 | `eval/gold.jsonl` 32 条、`split` 全为 `gold`，无 train/val/test（页面可见/自述） | 存疑（无划分即无泛化估计） |
| 28 | `python main.py eval` 为质量门（agent.contract verification） | README 列该命令；main.py eval 分支与输出格式未获取；CI 不调用 | 未验证 |
| 29 | route 三档 fast_accept/review/escalate（STATUS_REPORT） | peasy 契约 route 为 `route(text, accept, escalate)`（PEASY_CONTRACT 源码可见）；`schema/quality.contract.json` 四档含 reject（上轮底稿） | 存疑（reject 未使用/口径收窄） |
| 30 | train 每轮 promoted:false，只产指标不产模型（HANDOFF/BASELINE） | 作者自述；evolve_service.py 与晋升逻辑未获取 | 存疑（自认闭环空转） |
| 31 | 「旧三仓远端已删并复核 404」（README/HANDOFF/RETROSPECTIVE/bundles README） | 本轮 `siwpan98/peasy-ai` 正常返回，已推 v1.13.0、最新提交「刚刚」；`siwpan/peasy-ai` 与 `siwpan/easy-ai` 不可获取 | 不符（至少 peasy-ai 一条被推翻） |
| 32 | bundles 为三旧仓完整历史且 verify 通过 | 页面可见三 bundle + README 自述「已 verify」；文件大小为页面未显示，未执行 verify | 未验证（自述） |
| 33 | 两份 agent.contract.yml 分工自洽 | ai-dacao: `repo: ai-dacao`、verification `python main.py eval`；peasy-ai: `repo: ai-dacao-peasy`、verification `python -m pytest tests -q`（均源码可见） | 成立（职责互补）/存疑（repo 名遗留） |
| 34 | 许可 MIT-0 与 peasy-ai MIT、vendor cordis MIT 混用 | LICENSE 为 MIT No Attribution 全文（源码可见）；peasy-ai 仓 MIT（上轮）；vendor/cordis LICENSE 未获取 | 成立（事实）/需法务确认再分发 |

从表中读出两条风险梯度。第一，**实现层强于交付层**：状态机、原子写、锁、transport 选择都是真代码且边界写得清楚；但「别人 clone 下来能不能跑」的三个环节（setuptools 打包范围、PyPI peasy-ai 存在性、CI 是否真跑评测）全部断裂或未证。第二，**文档层已经出现可被一条 URL 推翻的事实性错误**（#31），这比「127 vs 479」这类数字漂移更伤信任，因为它意味着「复核 404」这个动作本身可能没做或做错了对象。

## 三、架构技术深描：配置树到退出码

ai-dacao 的设计主线可以概括为「用配置树替代 import、用端口替代实现、用状态机替代脚本」，这三个替代都做对了方向，短板集中在替代之后「谁负责把东西装进来」没人管。下面按委托要求的六层逐层写「设计了什么 / 源码里看到什么 / 实现短板」。

### Cordis 配置树 + registry 白名单

设计了什么：`stack/cordis.yml` 顶部注释直言「配置树是唯一清单；实现走白名单，不允许任意 import」；六个 id 各带 `config` 段，`peasy.config.transport: in_process`（注释说明可切 `stdio`，且 `AI_DACAO_QUALITY_TRANSPORT` 优先级更高），`span.config.tokens` 指向仓内相对路径。`stack/registry.py` 的 `SERVICES` 把 id 映射到 `stack.services.*_service:*Service` 字符串，`resolve()` 对未登记 id 抛 `KeyError`[1]。

源码里看到什么：白名单是**字符串注册表 + 惰性解析**，不是 `importlib` 任意导入，这一点比多数「插件化」自研项目稳。但 `stack/services/` 目录实有 10 个条目，其中 `govrule_service.py` 与 `lock.py` 不在 `SERVICES` 中：`lock.py` 被 pipeline 直接 `from .lock import PipelineLock` 引用，属合理的内部工具；`govrule_service.py` 则是**完整的 Service 子类却没有任何注册入口**，其 `run()` 依赖调用方自行实例化。

实现短板：白名单与目录不一致会产生「写了但永不挂载」的死代码，且 `status` 只校验 `len(services)==len(SERVICE.ids)`，不会发现多出来的服务。建议：① 加一条启动期断言 `set(dir(stack.services)) - set(SERVICES) ⊆ {lock}`，把漂移变成 exit 2；② 若 govrule 确为可选裁判，就在 cordis.yml 里给它一个 `enabled: false` 的登记项，让 `status` 能报告 `govrule: Skip` 而不是彻底隐形。这与上轮 peasy-ai「插件 allowlist 无签名校验」是同一类问题的不同表现：白名单防的是「意外加载」，不防「漏加载」。

### 六个服务与 quality 端口化

设计了什么：`peasy_service.py` 不直接碰 `easy_ai`，而是 `from app.wiring import build_quality`，把 `MODEL_DIR = ROOT/"output"/"models"/"peasy"`、自身 config 与 transport 交给装配层；`status()` 返回 `{available, contract: manifest.get("schema"), backend: "NeuralIntentClassifier" if ready else "none", model_ready, model_version, labels, tokenizer}`，异常降级为 `{"available": False, "error": str(exc)[:160]}`[4]。

源码里看到什么（这是本轮最重要的更正）：`app/wiring.py` 的 `build_quality` **并不从 `packages/peasy-ai/` 或 PyPI 包里挑一个**，它 `from adapters import InProcQuality, StdioQuality`，自己决定用哪个适配器；`adapters/quality_inproc.py` 内部 `from easy_ai.quality import QualityService` 并直接委托 `manifest/route/classify`；`adapters/quality_stdio.py` 起子进程 `[sys.executable, "-m", "easy_ai", "quality", "serve"]`，经 `PEASY__QUALITY__MODEL_DIR` 传模型目录，用 `open_client(transport="stdio")` 包装，注释明说「桥接端没有 available 属性：用 manifest 探测一次并缓存」「热路径不用它——每句走一次 IPC 不划算」[5]。

这意味着 ai-dacao 与 peasy-ai 的耦合点**只有一个**：`easy_ai.quality` 这个命名空间必须可导入且提供 `QualityService` / `open_client` / `python -m easy_ai quality serve`。耦合面收得极窄，这是好事（`docs/PEASY_CONTRACT.md` 也明确「运行时只依赖 easy_ai.quality，不再 import easy_ai.ai.neural / backend / model_store / decision / rules」）；但窄不等于松——**两种 transport 都绕不开它**，所以 `peasy-ai>=1.8,<2` 能否从 PyPI 装上，直接决定 `main.py status` 是 0 还是 2。HANDOFF 说「干净 venv（1.12.0 + pypinyin/PyYAML/numpy）实测 status rc=0」，若该 venv 是 `pip install -e packages/peasy-ai` 装的内嵌副本，则结论成立但与 CI 的 PyPI 路径不是同一条链路，必须写清；若是真从 PyPI 拉的，则 PyPI 上确实有包，本轮只是未能证实。两种解释的验证方法见命令清单第 1 步。

实现短板三条：① `InProcQuality` 对 `QualityService` 是**薄包装、无契约复校**，上轮 peasy-ai 的 `validate_response()` 只在 peasy 内部的 facade/bridge 两端生效，ai-dacao 这层若直接调 `QualityService` 实例方法，等于绕过了 peasy 自己的响应校验，建议适配器显式调用 `easy_ai.quality.contract.validate_response()`；② stdio 分支的 `available` 是「一次性 manifest 探测后缓存」，模型目录在运行中被替换不会反映，与 inproc 的 `QualityService.available` 语义不同，需在 `status()` 里标注 `transport` 字段以免误读；③ `peasy_service` 用 `sys.path.insert(0, ROOT)` 与 `ROOT/"src"` 注入来找到 `app`、`adapters`、`easy_ai`，这是**开发树行为**，与 `pyproject` 的 `packages=["stack","stack.services"]` 直接冲突（见下节）。

### pipeline 10 阶段状态机与恢复语义

设计了什么：`STAGE_SPECS` 十阶段，顺序 scan → generate → check → gate（write 工具链内容门，fast 档）→ train（训练并过金标门）→ eval（金标评测）→ review（逐条评审）→ select（按置信度分档选样）→ evolve（写进化信号）→ span（坐标/卡片校验）；`state.json` 经临时文件 + `os.replace()` 原子落盘；整个 `_run` 包在 `with PipelineLock(self.out/"state.lock")` 内；失败阶段记 `status=failed, ok=False, error=str(exc)[:300]`[2]。

源码里看到什么：跳过条件已逐行核实为 `if resume and previous.get("ok") and previous.get("input_hash") == input_hash: previous["status"] = "skipped"`，其中 `fingerprint = self._fingerprint(n, seed)` 是全局指纹、`input_hash = self._input_hash(name, n, seed)` 是每阶段输入指纹；非 `only` 模式且 fingerprint 不一致时丢弃 previous。这是**比上轮 peasy-ai checkpoint 更成熟的设计**：peasy-ai 的 `checkpoint.py` 只校验 `schema=1`、不校验图指纹，恢复要求调用方「用相同图定义」，而 ai-dacao 把输入身份直接写进每阶段状态。

实现短板与「副作用至多一次」的成立条件：这段状态机保证的是**状态文件不被写坏、相同输入的已完成阶段不重跑**，它**不保证阶段内部副作用至多一次**。原因很直接：`generate` 写 `output/dacao-gen.txt`、`train` 写模型目录、`evolve` 写信号文件，都是阶段内部自行落盘；若进程在阶段写完之后、`_save(state)` 之前被 kill -9，下次 resume 看到的是「未完成」，会**再跑一遍**该阶段——对生成是覆盖（可接受），对 `ledger` 追加、`evolve` 计数、外部副作用则是重复。要成立「至多一次」，需要三件事之一：① 阶段输出写临时路径，仅在 `_save(state)` 成功后 `os.replace` 发布（推荐，与 state 本身同构）；② 每个副作用带幂等键（如 `stage+input_hash`）落 `data/ledger.json` 并唯一约束；③ 文档明确降级为「至少一次，重复可检测」。推翻/确认方法：在 `evolve` 或 `ledger` 阶段注入 kill -9 后 resume，比对计数是否 +2（命令清单第 7 步）。另，`PipelineLock` 是 `O_EXCL` 文件 + PID 存活探测，不是 `fcntl/flock` 内核锁：在 POSIX 本地盘上 O_EXCL 是原子的、够用；但在 NFS/SMB 或 Windows 网络盘上 O_EXCL 语义不保证，且 PID 复用（旧进程退出后新进程拿到同一 PID）会让锁被误判为「持有者还活着」而直接 RuntimeError。建议加锁文件 mtime 老化（如 >10 分钟视为陈旧并可手动 `--force-unlock`），并在文档写「仅支持单机本地盘」。

### packages 三子包加载方式与 setuptools 矛盾

这是本轮判定为**不符**的核心交付缺陷。`pyproject.toml` 中 `[tool.setuptools] py-modules=["main"]`、`packages=["stack","stack.services"]`，依赖里 `peasy=["peasy-ai>=1.8,<2"]` 走 PyPI；而仓库实际把 write / paixu / peasy-ai 作为 `packages/*` 子包放在仓内，README 自述「write/paixu/peasy-ai 作为子包，由 Cordis 配置树挂载」。`stack.services.write_service` / `paixu_service` 大概率靠 `sys.path` 注入后 `import write` / `import paixu`（这两个服务源码未获取，标注为推断），而 `app`、`adapters`、`ports`、`contracts` 同样只靠 `peasy_service` 注入的 `ROOT` 才能被找到。

结论：**`python main.py ...` 在仓库根目录能跑（开发树模式），`pip install .` 之后从任意目录跑 `ai-dacao` 入口几乎必然 `ModuleNotFoundError: No module named 'app'`（待本地复现）**。而且 `scripts ai-dacao = "main:cli"` 装的是控制台脚本，工作目录不再是仓根，`ROOT` 的「脚本上级两级」解析在 site-packages 里会指向错误位置，`MODEL_DIR` 与 `vendor/tokenizer` 相对路径全部失效。这是「唯一入口」承诺与「可安装分发」之间的结构性矛盾，不是小 bug。

修法二选一，建议选 A：A）把 `app/ adapters/ ports/ contracts/ write/ paixu/` 改为 `src/ai_dacao/...` 正规包布局，`packages = {find = {where = ["src"]}}`，资源（tokenizer、cordis.yml）走 `package-data` + `importlib.resources`，`ROOT` 改为 `importlib.resources.files("ai_dacao")`；B）保留平铺布局，但把 `packages` 改为 `find` 并显式列出 `app, adapters, ports, contracts, write, paixu, stack, stack.services`，同时 `data-files` 安装 tokenizer 与 cordis.yml，并在 `main.py` 里用 `importlib.metadata.files("ai-dacao")` 定位资源目录。`packages/peasy-ai` 不要打进本仓 wheel，继续走 PyPI 依赖（见跨仓章 §4）。验收：命令清单第 2 步在 `/tmp` 下 `import app, adapters` 与 `ai-dacao status` 均成功。

### vendor vendoring 与路径可移植性

设计了什么：`vendor/cordis/` 内嵌 Cordis 运行时（HANDOFF 称 MIT、源自 allin `d088374`），`CORDIS_SRC` 可覆盖；`stack/cordis.yml` 注释明确 tokenizer「默认取仓内词表，保证换机评测口径一致；相对路径按仓根解析，可用 `AI_DACAO_TOKENIZER` 覆盖」；`.gitignore` 忽略 `vendor/tokenizer/*.pkl`，即词表 JSON 入库、序列化物不入库[1]。

源码里看到什么：当前 README 边界段已写「换机时保持 ai-dacao 与 allin 同根目录布局即可，无硬编码盘符」，快照版的 `F:/models/...` 已消失；但 HANDOFF 仍写 `G:/repos/ai-dacao`、`G:/repos/allin/vendor/cordis/src`、`G:/_archive-ai-dacao/paixu/.venv`，且把 `G:/_archive-ai-dacio/`（`ai-dacio` 少一个 `a`）当成归档根；CONSTRUCTION-PLAN 的 M0 验收原文是「`pipeline -n 2 < 10 s` 且 `grep F:/models` 为空」。

判断：代码层可移植性**已经修好**（相对路径 + 环境变量双层兜底），短板是「要求 allin 与 ai-dacao 同根目录」这一**隐式布局契约**没有任何启动期检查——换机后若目录不在同级，`CORDIS_SRC` 未设时会在 import cordis 时才炸，报错信息不含修复提示。建议 `main.py` 启动先解析 cordis 来源并打印一行 `cordis: <path> (env|sibling|vendored)`，找不到时 exit 2 并给出 `export CORDIS_SRC=...` 的具体命令；同时把 M0 的 `grep F:/models` 升级为 `tests/test_no_abs_paths.py`（扫描 `.py/.yml/.md/.json`，禁 `F:/`、`G:/`、`C:\`、`/home/`、`/Users/`），HANDOFF 的路径全部改成 `<repo>` / `<archive>` 占位符。这一条与上轮 peasy-ai 的 `test_no_abs_paths.py` 可直接复用同一份实现。

### CLI 退出码语义

设计了什么：`main.py` docstring 定义 0 成功 / 1 判据失败 / 2 工具或环境错误；`status` 仅在六服务齐全且 `peasy.available` 与 `span.ok` 同时为真时返回 0，否则 2；`pipeline` 支持 `--stage/--list-stages/--resume`，`run()` 返回退出码；`feedback` 亦带 `--resume`。

源码里看到什么与短板：退出码分层是对的（环境错与判据失败分开，CI 可区分），但**`eval` 与 `route` 的退出码语义未获取源码**，而 `agent.contract.yml` 把 `verification` 定为 `python main.py eval`——若 eval 在指标低于门限时返回 1、无模型时返回 2，这才是合格的 verification；若 eval 永远 0（像 `--check-only` 那样），则整份契约的 verification 字段是装饰。建议为每个子命令在 `--help` 里列退出码表，并加 `tests/test_cli_exitcodes.py` 覆盖 `{status 缺服务→2, eval 低分→1, eval 无模型→2, route reject→1}`。另 `SERVICE.ids` 与 cordis.yml 顺序不一致虽无功能影响，但 `status` 输出按 ids 顺序打印，会让人误以为执行顺序如此，建议统一为 cordis.yml 顺序或在输出里标 `execution_order`。

## 四、跨仓一致性专章

本章是上轮 peasy-ai 复核没有的维度，结论是：**职责切分（谁判定、谁编排）设计得相当干净，但身份、版本来源与「仓还在不在」这三类元数据全线不一致**。换句话说，两个仓的**代码接口对得上，档案对不上**。

### 4.1 两份 agent.contract.yml 逐字段对照

表2：ai-dacao 与 peasy-ai 的 agent.contract.yml 逐字段对照

| 字段 | ai-dacao | peasy-ai（v1.12.0 底稿） | 一致性判定 |
|---|---|---|---|
| schema | agent-entry-contract/v1 | agent-entry-contract/v1 | 成立 |
| repo | `ai-dacao` | `ai-dacao-peasy` | 不符（后者无对应真实仓名） |
| role | 内容质量路由/流水线（peasy 快筛+规则门+可选 govrule 裁判） | 判定器与训练 | 成立（上下游互补） |
| entrypoint | `python main.py status` | `python -m easy_ai --help` | 存疑（peasy 用 --help 非健康门） |
| verification | `python main.py eval` | `python -m pytest tests -q` | 成立但需实跑（见 CLI 章） |
| controlled_by | agent | agent | 成立 |
| owns | 质量路由逻辑/训练与模型注册/数据台账 | （判定与训练相关） | 成立（训练归属两仓均声明，需明确谁是唯一训练者） |
| forbids | 会话总控/govrule DSL 解释权/外部仓库状态管理 | 内容事实/生成器/会话总控 | 成立（无重叠冲突） |

判断：`forbids` 两边都禁「会话总控」，`owns` 一边是「路由+注册+台账」一边是「判定+训练」，分工是自洽的——ai-dacao 是**编排者兼模型注册方**，peasy-ai 是**被编排的判定器**。真正的问题有两个。其一，`repo: ai-dacao-peasy` 在 Gitee/GitHub 上不对应任何本系列真实仓名（真实名是 `siwpan98/peasy-ai`，导入名 `easy_ai`，PyPI 发行名 `peasy-ai`），这是 peasy-ai 侧的历史遗留，上轮已标「存疑」，本轮跨仓对照后应**升级为不符**：任何按 `repo` 字段归档产物的外部判定器都会把 peasy-ai 的测试结果记到一个不存在的仓下。建议 peasy-ai 改为 `repo: siwpan98/peasy-ai`，并在契约里加 `consumed_by: ai-dacao` 显式声明消费者，而不是把消费关系藏在 repo 名里。其二，`owns` 里「训练与模型注册」（ai-dacao）与 peasy-ai 的「判定器与训练」在「训练」二字上重叠；源码事实是 peasy-ai 提供 `QualityService`/训练入口、ai-dacao 的 `train` 阶段调用它并决定 `promoted`。建议 ai-dacao 改为 `owns: 质量路由逻辑/训练编排与模型晋升决策/数据台账`，peasy-ai 保留 `owns: 模型训练与判定实现`，消除歧义。

### 4.2 `peasy-ai>=1.8,<2` 与 1.8.0 quality 契约的版本耦合

这是两仓之间**唯一硬运行时耦合**，链条是：peasy-ai 1.8.0 首次引入 `easy_ai.quality` 六方法契约（classify/route/review/select/train/manifest）→ ai-dacao 的 `adapters.quality_inproc` 直接 `from easy_ai.quality import QualityService`、`quality_stdio` 起 `python -m easy_ai quality serve` → 若装到 <1.8 的版本，import 即 `ModuleNotFoundError`，`peasy_service.status()` 捕获后返回 `available: False`，`main.py status` 退出 2。

HANDOFF 对此的解释完整且可信：ci.yml 原锁 `peasy-ai==1.1.0`，而 1.1.0 没有 `easy_ai.quality`，`main.py status` 必失败，这是「CI 曾长期为红」的根因；2026年12月4日改为 `>=1.8,<2` 并在干净 venv 实测 rc=0。`docs/PEASY_CONTRACT.md` 进一步写了版本策略：「契约版本 v1 独立于包版本；peasy 1.8→1.9 只要不动契约，本仓无需改动；部署侧可用 lockfile 锁精确版本，但源码依赖声明保持范围 >=1.8,<2」[8]。这个设计（契约版本与包版本解耦、源码用范围、部署用 lock）是**正确且成熟**的，应予保留。

但有三个必须补的缺口：① **范围下界有契约依据，上界 `<2` 只是保守假设**，而 peasy-ai 已推到 v1.13.0（本轮页面可见，「feat: 1.13.0（候选模型可评估、后上线）」），说明 1.8→1.13 之间契约未破（否则 ai-dacao 早红），建议把「已验证兼容的最高版本」写进 `docs/PEASY_CONTRACT.md` 的兼容矩阵并随每次 peasy 发版更新；② **PyPI 上是否真有 `peasy-ai>=1.8` 未能证实**（CAPTCHA 拦截），若实际未发布，则 CI smoke 的 `pip install "peasy-ai>=1.8,<2"` 必失败，而 HANDOFF 的 rc=0 只能来自本地 editable 安装——这是本报告中**唯一可能让整个 CI 从根上不成立**的未知数，列 P0-1；③ peasy-ai 侧没有对应的「下游消费者矩阵」，建议在其 CHANGELOG 每次动 `quality/` 时标注「影响 ai-dacao」，形成双向感知。

### 4.3 `peasy.quality.manifest/v1` 对齐与 route 三档 vs 四档

manifest 对齐**成立**：`peasy_service.status()` 的 `contract` 直接取 `manifest.get("schema")`，当前 blob 快照为 `peasy.quality.manifest/v1`，与 peasy-ai `quality/manifest.py` 产出的 schema 同源（上轮已核实 manifest 只含版本/哈希/指标/spec，不含 pickle 或 tokenizer 实例），且 ai-dacao 不自行构造该字段，不会有第二份定义漂移。快照版 README 写 `backend: NeuralIntentClassifier`、当前 blob 改写得 `contract + model_ready`，恰说明 status 契约在向 manifest 收敛，方向正确。

route 档位是**口径收窄而非冲突**。`docs/PEASY_CONTRACT.md` 写明本仓 `route()` 映射到契约方法 `route(text, accept, escalate)`，即阈值由调用方给、契约只回三档；`docs/STATUS_REPORT.md` 自述「route 已实现三档：fast_accept / review / escalate；实测正常句 good/0.924 → fast_accept」；而 peasy-ai `schema/quality.contract.json` 的 route 枚举为四档 `fast_accept / review / escalate / reject`（上轮源码可见）。判定为**存疑**，理由：① `reject` 在编排侧完全未使用，意味着「明显垃圾直接拒」这一档能力被浪费，所有 bad 都走 escalate 占用人工/大模型预算，与「peasy 快筛、native 兜底」的级联设计初衷相悖；② 若 peasy 在某输入上真的返回 `reject`，ai-dacao 的适配器/路由层是否有分支处理未获取源码，存在「未知档位被当成 review」的静默降级风险。建议：在 `adapters`/路由层对 route 返回值做**枚举白名单校验**，未知档位 fail loud（exit 2 + 日志），并在 `stack/cordis.yml` 增加 `peasy.config.reject_threshold`，把 `reject` 接成「不进 generate、直接记 ledger」的短路分支；同时在 `docs/PEASY_CONTRACT.md` 明写「本仓消费三档，reject 保留为契约兼容档，v0.2 接入」。

### 4.4 三份 peasy-ai 来源并存，谁生效

表3：ai-dacao 中 peasy-ai 的三条来源与实际生效关系

| 来源 | 证据 | 实际角色 | 判定 |
|---|---|---|---|
| PyPI 依赖 `peasy-ai>=1.8,<2`（extras `peasy`） | pyproject + ci.yml 源码可见 | CI smoke 与 `pip install ".[peasy]"` 的唯一来源；`easy_ai` 命名空间由它提供 | 生效但存在性未证实 |
| `packages/peasy-ai/` 内嵌子包 | README 自述「作为子包」；目录页本轮不可获取 | `app/wiring` 明确**不**从此处导入；未被 setuptools 声明 | 不生效（疑似仅留档/迁移残留） |
| `bundles/peasy-ai.bundle` | 页面可见 + README「回退源」 | 仅灾备回退，不参与运行 | 不生效（设计如此） |
| 主仓 `siwpan98/peasy-ai` | 本轮可访问，v1.13.0 | 上游开发仓，发版到 PyPI 后被前两条消费 | 间接生效 |

结论很明确：**运行时生效的只有 PyPI 那一份**（经 `easy_ai.quality` 导入），内嵌 `packages/peasy-ai/` 是「三合一」叙事的残留物——它既不被 `app/wiring` 引用，也不被打包，却让 README 的「peasy-ai 作为子包由 Cordis 挂载」在字面上成立、在机制上不成立。这是跨仓一致性里最容易被误判的一条：评审者看到 `packages/peasy-ai/` 会以为版本被钉死在内嵌副本里，实际上版本由 PyPI 解析器决定，换台机器、换个 index 就可能装到不同版本。

建议二选一并可立即执行：A（推荐）删除或移入 `bundles/` 的 `packages/peasy-ai/`，README 改为「peasy-ai 以 PyPI 依赖形式接入，版本范围 >=1.8,<2，精确版本由 lockfile 固定；bundle 仅作回退」，与 `docs/PEASY_CONTRACT.md` 的版本策略完全一致；B 若确要内嵌（离线部署场景），则 `app/wiring` 增加 `AI_DACAO_QUALITY_SOURCE=embedded|pypi` 显式选择，embedded 分支把 `packages/peasy-ai/src` 注入 `sys.path` 并校验内嵌 `__version__` 落在 `>=1.8,<2`，同时在 CI 增加一条 embedded 作业。最坏的组合是「留着内嵌目录、文档说内嵌、实际走 PyPI」，即现状。

### 4.5 「旧三仓远端已删除/404」与 peasy-ai 仓仍活跃：判定不符

这是本轮唯一判「不符」且可由外部单一 URL 复核的事实性声明。README 迁移段：「旧三仓远端已删并复核 404；本地归档在 G:/_archive-ai-dacao/；bundle 在 bundles/，均 git bundle verify 通过」；HANDOFF 回退方案写「`git clone bundles/{write,paixu,peasy-ai}.bundle`，旧远端已 404 不能从平台恢复」；RETROSPECTIVE 教训写「不可逆动作先 bundle + verify + 双端 404 复核」；`bundles/README.md` 亦称「旧仓 write / paixu / peasy-ai 的完整历史（git bundle --all），已 verify」。

而本轮抓取 `https://gitee.com/siwpan98/peasy-ai` 正常返回，页面显示 v1.13.0 标签刚推送、最新提交「刚刚」，README 自述「本仓库原为 siwpan/easy-ai……删仓重建为 siwpan/peasy-ai，而非在旧仓上改名……旧地址已失效且无重定向」[10]；`siwpan/peasy-ai`（无 98）与 `siwpan/easy-ai` 本轮不可获取。

厘清三件事：第一，**「旧仓 siwpan/easy-ai 删仓重建为 peasy-ai」与「ai-dacao 的三个旧仓远端删除」不是同一件事**。前者是 peasy-ai 自己的改名史（easy-ai → peasy-ai，旧地址失效）；后者指整合前 write / paixu / peasy-ai 三个仓被删。若后者属实，则 `siwpan98/peasy-ai` 应是在删仓之后**又重建**的新仓（v1.8+ 的 quality 契约正是在重建后开发的），那么「旧远端 404」在**删除那一刻**为真、在**今天**为假。第二，无论历史如何，**当前文档表述具有误导性**：读者会理解为「peasy-ai 只能从 bundle 恢复、平台上没有了」，而实际上平台上有且更活跃（已到 1.13.0，比 ai-dacao 依赖下界高 5 个小版本）。第三，这也解释了 §4.2 的疑点：HANDOFF 的「干净 venv rc=0」极可能来自 `pip install -e packages/peasy-ai` 或直接从同级重建仓安装，而非 PyPI。

判定：**不符（时态与对象均需更正）**。建议把四份文档统一改为：「整合前的 write / paixu 旧仓远端已删除并复核 404（复核日期、URL、HTTP 码存档于 `docs/REPO_SPLIT.md`）；peasy-ai 旧仓 `siwpan/easy-ai` 已删，现仓 `siwpan98/peasy-ai` 于整合后重建并持续维护，是 ai-dacao 的上游依赖源；bundles/ 保存的是整合时点快照，非唯一恢复途径」。并在 `docs/REPO_SPLIT.md` 落一份带日期的存活核验记录（URL + HTTP 状态 + 抓取时间），让「404」成为可复算的证据而不是一句结论。

### 4.6 双路径 siwpan / siwpan98 在两个仓重复出现

ai-dacao：页面标题 `siwpan / ai-dacao`、克隆地址 `siwpan98`；本轮 `siwpan/ai-dacao`（无 98）目录页不可获取。peasy-ai（上轮 + 本轮）：HTTPS 克隆显示 `siwpan/peasy-ai.git`、SSH 与大多数文档写 `siwpan98`、README 正文写 `siwpan/peasy-ai`；本轮 `siwpan/peasy-ai` 不可获取而 `siwpan98/peasy-ai` 正常。两仓呈现**完全相同的双路径现象**，且都是「无 98 路径在页面/文档中出现、有 98 路径实际可抓取」。

判断：这更像 Gitee 对旧路径保留了展示/重定向但 blob/API 只认 canonical `siwpan98`，而非两个真实仓。风险不在克隆（Gitee 通常重定向），而在**机器消费的标识符**：`agent.contract.yml.repo`、pyproject `[project.urls]`、CI badge、bundle 内嵌的 remote URL、`docs/REPO_SPLIT.md` 里的地址，一旦混写，自动化会把产物记到不同仓下，且 `git bundle` 克隆回来的 remote 可能指向已失效路径。建议：两仓各自确定 canonical = `siwpan98`，执行 `grep -rIn "gitee.com/siwpan/"` 全量替换（保留一处历史说明），`git remote set-url origin https://gitee.com/siwan98/...`（ typo 防呆：设完 `git remote -v` 复核），并在 `agent.contract.yml` 增加 `canonical_url` 字段。上轮 peasy-ai 报告已提同一建议，本轮应作为**跨仓一次性治理项**合并执行。

### 4.7 许可混用：MIT-0 / MIT / vendor MIT

事实层：`LICENSE` 为 MIT No Attribution（MIT-0）全文，含「A short and simple permissive license with no conditions, not even requiring preservation of copyright and license notices」，落款 `Copyright 2026 siwpan`[11]；peasy-ai 仓为 MIT（上轮核实）；`vendor/cordis/` 据 HANDOFF 为 MIT、源自 allin `d088374`，但其 LICENSE 文件本轮未获取；`bundles/*.bundle` 内三个旧仓的许可未逐一核实。

事实推论（非法律结论）：MIT-0 不要求保留声明，MIT 要求保留版权与许可声明；当 ai-dacao（MIT-0）分发时**包含** MIT 许可的 `vendor/cordis` 与 peasy-ai 代码（无论内嵌还是 wheel 依赖），下游得到的整体仍须满足被包含组件的保留义务，MIT-0 的「无需保留」只适用于 siwpan 自己写的代码。 Bundle 里若含 MIT 组件，回退克隆同样带义务。建议（工程侧、非法律意见）：增加 `THIRD_PARTY_NOTICES.md`，逐项列 `vendor/cordis`（版本 d088374、MIT、原文许可证路径）、`peasy-ai`（版本范围、MIT）、`packages/write`、`packages/paixu`、bundle 内各仓许可；`pyproject` 的 `license` 字段明确写 `MIT-0` 并在 README 首屏一行说明「本仓代码 MIT-0；内嵌与依赖的第三方组件按其各自许可」。另 MIT-0 与 MIT 在 SPDX 表达式上不能简单写成 `MIT`，否则 `pip-audit`/SBOM 工具会误判。

### 4.8 缺陷族并列：dropout 修复与 _vectorize 中文截断

上轮 peasy-ai 1.8.0 的 Fixed 项：`ai/neural.py` 的 `forward()` 原**无条件 dropout**，改为 `training=True` 时才 dropout——这是确定性/可复现性缺陷（同一输入推理结果抖动）。本轮 ai-dacao `docs/PEASY_REVIEW.md` 记录的是同一文件族的另一类缺陷：`NeuralIntentClassifier._vectorize` 旧实现「字符按 Unicode 排序取前 128 个 → 中文几乎全被截断；n-gram 写在 `vocab_size + j`，通常越界 → 等于没有；所谓『位置编码』不存在」，已修复；并自承「人写语料只取到 74 条、test 15 条，连续几轮 accuracy 0.833 / 0.917 / 1.0 / 0.867，抖动说明指标不可用于决策」。

并列解读：两类缺陷**同源**——都是「模型实现与评测指标之间没有契约约束」。dropout 缺陷让**同一模型**两次推理不一致；vectorize 缺陷让**特征空间**对中文任务结构性失效（128 字符表对中文几乎必截断，n-gram 越界等于没做），而 accuracy 仍能报出 0.833~1.0 的漂亮数字，因为 74 条人写 + 退化样本本身就极易分。这意味着 peasy-ai 侧的「479 passed」「Recall@5 1.0」与 ai-dacao 侧的「0.924 → fast_accept」都**不能单独作为质量证据**，必须配套「特征覆盖检查（中文字符命中率、n-gram 非零率）」与「多次运行方差」两类元指标。

建议（跨仓共同动作）：① peasy-ai 在 `quality` 契约的 `manifest()` 里增加 `feature_health: {cjk_coverage, ngram_nonzero_ratio, vocab_actual_size}`，ai-dacao 的 `status()` 已透传 `manifest`，可零成本展示；② 两仓共用一个 `tests/test_determinism.py`：同输入推理 20 次断言方差为 0（dropout 回归），并断言 `model.eval()` 语义；③ ai-dacao 的 `eval` 输出必须带 `run_id / seed / python / peasy_version / feature_health`，与 `data/ledger.json` 的 `sha256` 对齐， making「数字从哪来」可追溯。这三条是「补实现」而非「补证据」，但优先级高于任何新阶段。

## 五、自洽性与定位问题专章

本章结论：ai-dacao 的定位（`agent-entry-contract/v1` 里的「内容质量路由/流水线」）**比 peasy-ai 清晰得多**——它知道自己不是通用框架、不是会话总控、不是多模态大模型（`STATUS_REPORT` 自评「通用多模态大模型约 0.3/10，垂直文本分类器约 2.5/10」），这种诚实定位值得保留；问题全部出在**文档没有跟上代码前进的速度**，且有几处是「旧真相没删」而不是「新真相没写」。

### 时点差异：快照版与当前 blob 是两份 README

用户快照（21 提交、`a8d69a6`）的 README：status 打印 `peasy: {'available': True, 'backend': 'NeuralIntentClassifier'}`、边界段写 tokenizer 默认 `F:/models/...`、快速开始 8 条命令、文档清单约 8 篇。当前 blob：status 改为 `contract: peasy.quality.manifest/v1, model_ready: True`、边界段改为「无硬编码盘符 / CORDIS_SRC 可覆盖」、快速开始 11 条（新增 `eval`、`ledger`、`route`、`bench`）、文档清单新增 4 篇并指向 `docs/references/` 与 `docs/references/audits/`（内含 DeepSeek/元宝/第三方尽调报告归档）、`bundles/` 段保留「均 verify 通过」。同时 `.gitignore` 最近提交说明为「feat: 收回 tokenizer + 单 stage 执行 + 阈值扫描 + 金标候选集」，并忽略 `eval/gold.v2.jsonl`、`eval/gold-candidates.jsonl`、`vendor/tokenizer/*.pkl`。

判断：这是**快速迭代中的正常中间态**，不是造假；但它是复现的头号障碍——任何人（包括下一轮的审计者）拿到的 README 都取决于抓取时刻。建议：① 每次改变 status 输出形状或 CLI 命令集时，同步更新 `docs/STATUS_REPORT.md` 并在 CHANGELOG（本仓**没有 CHANGELOG**，建议新增）记一行；② README 的 status 示例改成「示例输出，字段以 `python main.py status` 实际为准」，避免把快照当契约；③ 在仓库打一个 `v0.1.0-rc1` 标签冻结审计基线，后续所有尽调针对 tag 而非 master——上轮 peasy-ai 用 tag（v1.12.0）而本仓无标签、无发行版，这是两仓审计可追溯性的最大差距。

### 文档清单与 docs/ 实有 16 篇不符；`REFACTOR- PLAN.md` 疑点已澄清

目录页实测 `docs/` 含 BASELINE-2026-12-04、CONSTRUCTION-LOG、CONSTRUCTION-PLAN、DATA_LEDGER、EVOLUTION_ROADMAP、GOLD-REVIEW、GOVRULE_ADAPTER、PEASY_CONTRACT、PEASY_RELEASE、PEASY_REVIEW、REFACTOR-PLAN、REPO_SPLIT、RESEARCH-2026-12-04、RETROSPECTIVE、SELF_EVOLUTION、STATUS_REPORT 共 16 篇，README 列约 8 篇（+ references/）。关于委托特别要求核实的「`REFACTOR- PLAN.md` 带空格异常项」：`tree/master/docs` 返回的文件名为 **`REFACTOR-PLAN.md`（连字符后无空格）**，与 README 一致；带空格应是页面换行渲染或树形缩进造成的视觉误读，判定为**不成立（页面渲染伪影）**，不建议为此改文件。真正的问题是 16 篇里 8 篇未在 README 索引，且 `PEASY_RELEASE.md`、`GOVRULE_ADAPTER.md`、`DATA_LEDGER.md`、`GOLD-REVIEW.md` 这些**承重文档**（版本策略、可选裁判接线、数据台账、金标评审）恰恰是索引缺失的那几篇——新贡献者找不到它们，就会重新踩 HANDOFF 记过的坑。建议 README 文档索引由脚本从 `docs/` 生成并附每篇一句话摘要与「最后更新于」日期。

### pipeline 四处阶段清单漂移

表4：pipeline 阶段清单的四个真相源互不一致

| 来源 | 阶段描述 | 与源码 STAGE_SPECS 关系 |
|---|---|---|
| `pipeline_service.py`（源码） | 10 阶段，含 gate/train/eval/review/select/evolve | 基准 |
| README 快速开始 | `scan → generate → check → span` | 缺 6 阶段 |
| README 服务表 | `scan → generate → train → review → select → evolve → check → span` | 缺 gate/eval，顺序不同 |
| `docs/RETROSPECTIVE.md` | 「pipeline 四阶段 + 检查点 + --resume」 | 停留在最初版 |
| `docs/SELF_EVOLUTION.md` | v0 链路 `scan→generate→train→review→select→evolve→check→span` | 缺 gate/eval（标注为 v0，尚可接受） |

判定：RETROSPECTIVE 与 README 两处为**不符（文档漂移，非功能缺失）**；SELF_EVOLUTION 因明确标「v0 链路」可判**存疑但可接受**。根因是阶段清单没有单一来源。建议：`main.py pipeline --list-stages` 已是机器可读真相源，README 与服务表改为由该命令输出生成（CI 加一步 `diff <(python main.py pipeline --list-stages) docs/PIPELINE_STAGES.md`），RETROSPECTIVE 顶部加一行「本文记录 2026-12-02 时点状态，当前阶段清单见 --list-stages」。这与上轮 peasy-ai「README 127 vs CHANGELOG 479」是同一病，AI 项目普遍高发，值得做成自动化而非人工纪律。

### RETROSPECTIVE「无 CI / gate 未接 / pipeline 未接 review/train」已过时

RETROSPECTIVE 的「没解决的」列写「生产级：无 CI、无独立 venv、write 全量 gate 未接、pipeline 未接 review/train；可移植：Cordis 路径、tokenizer 绝对路径、span 首载 13s」。而本轮事实：`.github/workflows/ci.yml` 真实存在且含 smoke + write-gate 两个 job（页面可见）；`STAGE_SPECS` 含 gate/train/review（源码可见）；tokenizer 已改仓内相对路径（源码可见）；`CORDIS_SRC` 已改同级 allin 探测（提交说明可见）。判定：**不符，且是「悲观漂移」**——文档比实现旧，会让评审者低估项目、也会让作者自己重复做已完成的事。建议 RETROSPECTIVE 拆成「当时的问题（保留，标日期）」+「当前状态（链接 HANDOFF / BASELINE-2026-12-04）」两段，旧条目打删除线并注「已于 T01/T0x 解决」。

### HANDOFF 路径拼写错误与硬编码盘符链

把四处串起来看：`HANDOFF` 写 `G:/repos/ai-dacao`、`G:/repos/allin/vendor/cordis/src`、`G:/_archive-ai-dacao/paixu/.venv`、`G:/_archive-ai-dacio/{write,paixu,peasy-ai}`（少一个 `a`）；README 写 `G:/_archive-ai-dacao/`；CONSTRUCTION-PLAN M0 要求 `grep F:/models` 为空；用户快照 README 曾写 tokenizer 默认 `F:/models/...`；当前 cordis.yml 与 README 已改为相对路径 + 环境变量。这是一条**完整的「硬编码 → 部分修复 → 文档残留」链**：代码层已闭合，文档层未闭合，且 `ai-dacio` 拼写错误会让按文档操作的恢复流程直接找不到目录。判定：代码**成立**、文档**不符**。建议 HANDOFF 全部路径改为占位符（`<REPO>`、`<ALLIN>`、`<ARCHIVE>`）并在末尾附「本机实际值（不入库）」示例；把 M0 的 grep 变成测试（见第三章）；`docs/REPO_SPLIT.md` 增加「路径与恢复 runbook」一节，用 `git bundle clone` 的**相对路径**写法（`(cd bundles && git clone peasy-ai.bundle ../../peasy-ai)`），彻底去掉盘符。

### version 0.1.0 与「第一阶段结束」、五服务 vs 六 id

`pyproject version=0.1.0`、无 tag、无 release，而 HANDOFF 结论是「第一阶段结束……可运行骨架，不是生产完成品」，RETROSPECTIVE 一句话是「骨架通了，门也开了；下一阶段主题不是再并一个仓，是把 gate 和评审接进 pipeline，让它真能无人跑」——但 gate/review **已经接进 pipeline 了**（STAGE_SPECS 实证）。所以真正的「第一阶段结束」判据应该是「gate 与 review 在 CI 中真跑且真能拦住劣化」，目前 CI 只跑 check-only，判据未满足。建议把 0.1.0 的发布条件写成可检验的 DoD：① `pip install .` 后从任意目录 `ai-dacao status` 返回 0；② CI 跑 `python main.py eval` 且劣化样本 exit 1；③ `docs/REPO_SPLIT.md` 有带日期的远端存活记录；④ `THIRD_PARTY_NOTICES.md` 齐备。满足后再打 `v0.1.0`，与 peasy-ai 用 tag 冻结审计基线的做法对齐。

「五个服务」来自 RETROSPECTIVE（`write/paixu/peasy/span/pipeline`），「六个 id」来自 main.py/registry（多 `evolve`）。`evolve` 是后加的「写进化信号」阶段服务，RETROSPECTIVE 未更新。判定**存疑（文档漂移）**，修法同阶段清单：服务清单也由 `python main.py status` 输出生成。

## 六、评测可复现性专章

本章结论：ai-dacao 的评测**比 peasy-ai 更接近「门禁」形态**（有金标、有 eval 入口、有 ledger 带 sha256、CONSTRUCTION-PLAN 写了 M0/M4/M7 验收），但**闭环是空的**——训练不晋升、accept 恒为 0、CI 不跑指标、金标无划分，四个环节叠加导致「评测跑完了但没有任何决策被改变」。

### 32 条 gold 无 split：能测回归，不能测泛化

`eval/gold.jsonl` 32 条，字段 `id/text/label/source/split`，`split` 全为 `"gold"`，source 含 `handwritten`、`jargon_slop`；示例 g001/g002 为手写风格 good，g032 为「认知层面拉齐…生态层面赋能」jargon bad。`data/ledger.json`（generated_at 2026-12-05 00:58:30）记录四类来源：`human_feedback` 3 条（`output\labels\quality.jsonl`）、`machine_generated` 300 条、`human_prose` 272 条（`packages/write/**/正文`）、`gold` 32 条，各带 sha256 前缀[12]。ledger 带哈希与来源是**好设计**，比 peasy-ai 的金标只有 `{query, expected}` 更进一步。

短板：① 无 train/val/test 划分 ⇒ 同一 32 条既当训练门又当报告集，`BASELINE` 里的 `mlp:hybrid 0.854` 与「hard 子集 precision_good 0.696」都在这 32 条（或其超集）上测，存在选择偏差；② 32 条里 jargon 负例占多数，正例偏「手写短句」，与生产输入（生成稿、长文、方言）分布不符，`RETROSPECTIVE` 自承「外部语料筛子未适配方言」；③ `eval/gold.v2.jsonl` 与 `gold-candidates.jsonl` 被 `.gitignore` 忽略，**候选集不入库**，意味着「金标怎么长出来的」不可审计，与 ledger 的初衷相悖。建议：gold 固定 32 条作**回归锁**（只增不改，改动需 review），另建 `eval/val.jsonl`（≥120 条，按 CONSTRUCTION-PLAN M4）与 `eval/test.jsonl`（冻结、不参与任何调参），split 字段实填；候选集入库但标 `status: proposed`，晋升走 PR；ledger 的 sha256 改为全 64 位并在 CI 校验「gold 哈希与 ledger 一致，不一致即 exit 2」。

### CI 只跑 `--check-only`：绿灯零证明力

`tools/eval_gold.py --check-only` 源码已核实：读 gold 后仅 `print(json.dumps({"gold": len(rows), "good": ..., "bad": ...}))` 然后 `return 0`，**不加载模型、不预测、不算指标**[6]。CI smoke 三步：`python main.py status`、`python tools/eval_gold.py --check-only`、`python -m pytest packages/paixu/tests -q`；write-gate job 跑 dse/sync 审校并 grep error 计退出码。也就是说：**ai-dacao 自身的全量 pytest（若存在）、`python main.py eval`、route 分档、train 晋升判定、pipeline --resume，CI 一条都不跑**；唯一碰到 quality 的是 status 里的 `manifest()` 探测，它只证明「能import、有 manifest」，不证明「分类对不对」。

这与上轮 peasy-ai 的问题同构（selfcheck 只测骰子/场景/记忆，CI 绿灯对 12 层内核零证明力），但 ai-dacao 更隐蔽：它的 CI **看起来**有 eval（`--check-only` 名字像评测），实则是数据完整性检查。判定**不符（若宣称 CI 守质量门）**。建议 CI 改为四段：① `status`（环境门）；② `eval_gold.py --check-only`（数据门，保留，改名为 `--validate` 更诚实）；③ `python main.py eval --fail-under <threshold>`（质量门，输出 JSON 并与 `eval/baselines/v0.1.0.json` 比较，劣化 >2% 即红）；④ `python -m pytest packages/paixu/tests tests -q`（回归门）；write-gate 保留但把 `AI_DACAO_SKIP_SYNC=1` 的语义写进 job 名（跳过 sync 意味着全量门只跑了 8.3s 的 dse 部分）。并在 README 挂 commit status badge，上轮 peasy-ai 报告已给出同样建议，两仓一并做。

### accept 恒为 0 与 train promoted False：闭环空转

`docs/PEASY_REVIEW.md` 自述链条完整且诚实： NeuralIntentClassifier 对生成稿「全部被判 machine，samples 16 / human 2 / machine 14、accept 0 / audit 5 / negative 11、select 只能选出 0 条 accept」；三档改为 `accept(human 且 conf≥0.6) / audit(conf<0.6) / negative(machine 且 conf≥0.6)`；质量标签模式 P1 用「人写原句 vs 同一句退化版」得 `hybrid 0.892`，select 增加 top（P(good) 前 10%）本轮 1/3 进 top；结论明写「质量标签方向对，但缺『生成稿被采纳』的正样本；下一步必须从编辑记录/硬门构建真实 good 样本，否则 accept 永远为 0」。`BASELINE-2026-12-04` 与 HANDOFF 补上另一半：train 阶段每次 `promoted: false`、version 仍 `20261204-192436`、每次完整训练 1.4s 但真实候选 `mlp:hybrid 0.854` 不高于现役模型故不晋级；`SELF_EVOLUTION` 自承「进化只记录动作，不改权重/配置」「未做：权重更新、质量标签、跨轮保留最优模型文件」。

把三段串起来，因果链清楚：**训练数据里没有「生成稿但被人编辑后采用」的样本 ⇒ 生成器输出恒判 machine ⇒ select 无 accept ⇒ feedback 无真实正样本 ⇒ 下一轮 train 仍无新信息 ⇒ promoted 恒 false ⇒ evolve 只写信号**。这不是模型能力问题，是**数据闭环缺一环**。peasy-ai 1.13.0 的「候选模型可评估、后上线」（本轮页面可见）正好提供了晋升机制的上游支持，ai-dacao 应尽快对齐：① 从 `write` 的审校报告与人工编辑 diff 中抽取「生成→编辑后采用」对，作为 `accepted_generation` 新标签源写入 ledger（`human_feedback` 现仅 3 条，太少）；② train 阶段把「候选评估」与「晋升」拆成两个显式状态（`candidate_evaluated` / `promoted`），即使 promoted=false 也落 `output/models/candidates/<version>/` 与对比报告，避免「1.4s 训练完什么都没留下」；③ evolve 阶段在 `promoted=false` 时写 `reason: no_better_candidate` 而非空信号，让 RETROSPECTIVE 类文档能从数据生成。验收：连续 3 次 pipeline 后 `state.json` 中至少一次 `promoted=true` 或 ledger 中 `accepted_generation` 计数 >0；否则在 `docs/STATUS_REPORT.md` 明确标「闭环未打通」，不对外称「自进化」。

### accuracy 抖动与 601 条 vs 74 条：数字不能作决策

`STATUS_REPORT`：LinearTextClassifier 534 参数、MiniMLP 约 19k 参数；特征 char/BPE token/AST/hybrid 哈希；训练数据 601 条（300 人写 + 300 退化 + 1 条反馈）；延迟约 0.1 ms/条 CPU；无多模态、无预训练、无生成；定位「级联里的第一级快筛」；route 实测正常句 good/0.924 → fast_accept。`PEASY_REVIEW`：人写语料只取到 74 条、test 15 条，连续几轮 accuracy 0.833 / 0.917 / 1.0 / 0.867。

判定：**数字本身可信（作者自报且自承抖动），但不可作发布判据**。理由：① test 仅 15 条，1 条样本翻转 ≈6.7% accuracy，0.833→1.0 的波动完全在单样本量级内，与第四章的 dropout/vectorize 缺陷史叠加，说明单点 accuracy 无统计意义；② 601 条里 300 条是「同一句退化版」（构造负例），模型学到的是「退化痕迹」而非「机器味」，这正解释了为何真实生成稿 100% 判 machine、人写生成稿 0 accept——**训练分布与推理分布错位**；③ 0.924 是单条样本的置信度，不代表校准质量（无 ECE/可靠性图）。建议：指标改报「5 折 CV 均值±标准差 + hard 子集 precision/recall + 置信度分箱校准误差」，test 扩到 ≥120 条并冻结；route 阈值（accept/escalate）由 CV  out-of-fold 预测选，不在 test 上调；STATUS_REPORT 每个数字附 `run_id / commit / peasy_version / seed`，与 ledger 哈希绑定。

### CONSTRUCTION-PLAN 的 M0/M4/M7 与当前差距

`CONSTRUCTION-PLAN.md`：T01–T23 分 W0–W5 六波次（README 索引写「五波次」，计划本身写 W0–W5，又一处小漂移），能力轨 E1–E3；关键路径 T02→T04→T05→T06→T09→T10→T13→T15→T18→T21→T23；**当前仅 T01「修 CI 的契约窗口」标记已完成**；E1 good 300 + bad 300、E2 LLM 弱标注、E3 判定路线选择（hard 子集 `precision_good ≥ 0.85`，当前基线 0.696）；验收总表 M0 `pipeline -n 2 < 10s` 且 `grep F:/models` 为空、M4「新金标 120 条；人为劣化退出码 1；阈值曲线可输出；二次 pipeline train skipped」、M7 hard 子集 ≥0.85；各 T 项带回滚指令，其中一处写「从 `bundles/peasy-ai.bundle` 取回」。

逐项对当前状态的判断：M0 的 grep 项**代码已满足、无自动守门**（测试缺失）；`pipeline -n 2 <10s` 未实测，但 BASELINE 称移出 dse/sync 后 gate ~4s、pipeline 25s→~8s，方向可达，**待本地复现**；M4「新金标 120 条」未达（现 32）、「人为劣化退出码 1」取决于 eval 是否真实现 fail-under（未获取）、「阈值曲线可输出」对应 `.gitignore` 里的 `gold.v2/candidates`（被忽略，等于未交付）、「二次 pipeline train skipped」**源码层已具备**（`input_hash` 相同即 skipped，见第三章），是 M4 里唯一已落地的一条；M7 0.696→0.85 差距大，且缺 accepted_generation 正样本（见上节），**当前不可达**。建议把 CONSTRUCTION-PLAN 的「完成」判据从「人工打勾」改为「链接到 CI job 名 + 测试文件名」，T01 以外的项若实际已完成（如 input_hash 跳过对应 M4 末项、tokenizer 相对路径对应 M0 首项）应立即勾选并附证据，否则计划会持续低估进度、与 RETROSPECTIVE 的悲观漂移叠加。

### 「5 折 CV + 级联路由」最新提交是否进文档与评测

用户快照最新提交 `a8d69a6` 为「feat: 5 折 CV + 级联路由（peasy 快筛/native 兜底契约）」。交叉核对：`STATUS_REPORT` 仍写「route 已实现三档……0.924 → fast_accept」的单点描述，未提 CV；`PEASY_REVIEW` 的「连续几轮 accuracy 0.833/0.917/1.0/0.867」正是 5 折 CV 会去消除的抖动，但文档把它当作「指标不可用」的结论而非「改用 CV 均值±标准差」的升级；`PEASY_CONTRACT` 只写 `route(text, accept, escalate)` 映射，未写「native 兜底」的触发条件、超时、降级策略；`BASELINE-2026-12-04` 日期早于该提交，不可能包含 CV 结果；`eval/gold.jsonl` 仍 32 条无 split，而 5 折 CV 需要足够样本与分层，32 条做 5 折每折仅 6 条，统计意义有限。

判定：**实现提交走在文档与评测协议前面（存疑，偏向「未同步」而非「未实现」）**。CV 代码本身未获取（`packages/peasy-ai/**` 与 train 相关实现未取得），不能断言其正确性；但从文档零痕迹可判定「可复现协议未落」。建议：新增 `docs/CV_PROTOCOL.md`，写清折数、分层依据（label × source）、seed、每折的 precision/recall/F1、均值±标准差、与单折基线 0.854 的对比；`python main.py eval` 输出同时给「单点」与「CV」两组并写进 `eval/baselines/v0.1.0.json`；`PEASY_CONTRACT` 补「级联路由」小节：fast_accept 直接返回、review 进 select、escalate 调 native（接口、超时、失败降级为 review）、reject 短路记 ledger（见 §4.3）；`STATUS_REPORT` 的 0.924 标注为「单条示例，非校准指标」。

### 可复现性总评

表5：ai-dacao 评测可复现性分项判断（本复核判断，非基准测试）

| 维度 | 现状 | 判断 |
|---|---|---|
| 数据溯源 | ledger.json 带 kind/count/sha256 | 好（哈希需全 64 位并 CI 校验） |
| 数据划分 | gold 32 条 split 全为 gold | 弱 |
| 确定性 | dropout 已修、CV 已加（提交自述） | 存疑（无复跑方差测试） |
| 门禁硬度 | CI 仅 check-only + paixu tests | 弱（关键缺口） |
| 闭环有效性 | accept 0、promoted false | 弱（数据缺一环） |
| 版本化基线 | BASELINE 文档有，无机器可读快照绑 tag | 弱 |
| 指标外推声明 | STATUS_REPORT 自评 0.3/10、2.5/10 | 好（应同步进 README 首屏） |
| 第三方一键复现 | 无 tag、无 lockfile、pip install 路径存疑 | 弱（P0） |

与上轮对比：peasy-ai 是「门禁硬（金标无 skip、import 80ms、no_abs_paths）但数字旧」；ai-dacao 是「数字新且诚实（自承 accept 0、promoted false、抖动大）但门禁软（CI 不跑指标）」。两者合并后的理想态很清晰：把 peasy-ai 的硬门禁测试搬到 ai-dacao 的 CI，把 ai-dacao 的 ledger/CV 协议回哺 peasy-ai 的 manifest。

## 七、风险登记与改进建议

原则同上一轮：先用最低成本把「不可信」变成「可证伪」，再谈功能。**补证据**类不改行为、当天可做完；**补实现**类需排进 T 项并有测试。以下风险建议合并进 `CONSTRUCTION-PLAN.md`（该文档已有回滚指令结构，直接复用）。

### P0：发布 v0.1.0 前必须关闭

P0-1（补证据，最高优先）：核实 `peasy-ai>=1.8,<2` 在 PyPI 的真实存在性与 CI 真实运行记录。动作：在联网机器执行 `pip index versions peasy-ai`、`pip download "peasy-ai>=1.8,<2"`；把结果（含 index URL、时间戳）写入 `docs/PEASY_RELEASE.md` 的「兼容性矩阵」；同时查 Gitee pipeline / Actions 最近 10 次 run，把 job 名与状态贴进 `docs/BASELINE-2026-12-04.md` 附录。若 PyPI 无该版本：立即二选一——在 PyPI 发 1.12.0/1.13.0（peasy-ai 侧动作），或 CI 改为从 `siwpan98/peasy-ai` 的 tag 安装（`pip install "git+https://gitee.com/siwpan98/peasy-ai.git@v1.13.0"`）并注明非 PyPI 路径。验收：全新干净 venv 仅执行 CI smoke 三条命令全绿，且 `pip show peasy-ai` 显示版本落在 `>=1.8,<2`。

P0-2（补实现，交付可安装性）：修复 setuptools 打包范围与资源定位。动作：按第三章方案 A（迁 `src/ai_dacao`）或 B（显式列出 `app/adapters/ports/contracts/write/paixu` + `package-data`），`main.py` 用 `importlib.resources`/`importlib.metadata.files` 定位 `cordis.yml` 与 tokenizer，去掉对 `sys.path.insert(ROOT)` 的运行期依赖（可保留为开发树 fallback 但打日志）。验收：命令清单第 2 步在 `/tmp` 下 `ai-dacao status` 返回 0、`import app, adapters, write, paixu` 成功；新增 `tests/test_installed_layout.py` 在 CI 以 `pip install .` 后从非仓根目录运行。

P0-3（补实现，路径与网络守门）：把 M0 的 `grep F:/models` 变成测试 + 启动期校验。动作：新增 `tests/test_no_abs_paths.py`（复用 peasy-ai 同名测试，正则禁 `F:/`、`G:/`、`[A-Z]:\\`、`/home/`、`/Users/`，扫描 `.py/.yml/.json/.md`，白名单仅 `docs/` 历史文档）；`main.py` 启动解析 cordis 来源与 tokenizer 路径，缺失时 exit 2 并打印 `export CORDIS_SRC=...` / `AI_DACAO_TOKENIZER=...` 示例；HANDOFF 全部 `G:/...` 改占位符并修正 `ai-dacio` → `ai-dacao`。验收：`env -u CORDIS_SRC` 在换机目录布局下给出可读错误而非 Traceback；grep 只剩 `docs/` 带日期的历史记录。

P0-4（补证据+实现，CI 真跑质量门）：ci.yml 增加 `quality-gate` job，执行 `python main.py eval --fail-under <t>`（输出 JSON + 与 `eval/baselines/v0.1.0.json` 比对，劣化 >2% 红）、`python -m pytest packages/paixu/tests tests -q`、`python main.py pipeline -n 2 && python main.py pipeline --resume` 并断言 state 中 train/eval 为 `skipped`；`tools/eval_gold.py --check-only` 改名 `--validate` 并在 help 里写「仅校验数据，不评估模型」。验收：人为把一条 gold 标签翻转，CI 在 eval 步 exit 1；commit status 有可见 success/failure 记录并挂 README badge。这一条同时关闭上轮 peasy-ai 的 selfcheck-only 问题。

P0-5（补证据，文档漂移一次性收口）：统一「远端存活」口径与所有数字真相源。动作：① 按 §4.5 改写 README / HANDOFF / RETROSPECTIVE / bundles/README 的「旧三仓 404」表述，新建 `docs/REPO_SPLIT.md` 存带日期的 URL+HTTP 码核验记录；② 阶段清单与服务清单改为由 `python main.py pipeline --list-stages` 与 `status` 输出生成，RETROSPECTIVE 旧条目打日期并注「已解决」；③ 全仓 `grep -rn "siwpan/\|ai-dacao-peasy\|127 passed\|REFACTOR- PLAN\|ai-dacio\b"` 清零（保留一处历史说明）；④ 两份 `agent.contract.yml` 按表2 修正 `repo`、`canonical_url`、`owns` 措辞。验收：上述 grep 仅剩带注释的命中；随机抽 3 位新贡献者按 README 走一遍不产生「文档说没有但代码有」的疑问。

P0-6（补证据，跨仓状态机不变量）：为 pipeline 补 kill -9 与并发测试，明确「至多一次」边界。动作：在 `evolve`/`ledger` 阶段注入 `os.kill(os.getpid(), 9)`，新进程 `--resume`，断言外部计数不重复；或改为「阶段输出写临时路径、随 `_save(state)` 一起 `os.replace` 发布」；`PipelineLock` 增加陈旧锁（mtime > 10min）提示与 `--force-unlock`，文档写「仅单机本地盘」。验收：测试进入默认套件；两进程并发时第二个拿到明确 RuntimeError 且 state.json 未被破坏。

### P1：v0.1.0 之后一个迭代内完成

P1-1（补实现，数据闭环）：从 write 审校 diff 与人工编辑记录构建 `accepted_generation` 正样本，写入 ledger；train 拆 `candidate_evaluated` / `promoted` 两状态并持久化 `output/models/candidates/<version>/` 与对比报告；evolve 在未晋升时写 `reason`。验收：连续 3 次 pipeline 后 `accepted_generation>0` 或至少一次 `promoted=true`；`state.json` 可解释每一次未晋升的原因。

P1-2（补实现，route 四档与级联契约）：适配器对 route 返回值做枚举白名单校验，未知档 fail loud（exit 2）；`cordis.yml` 增 `peasy.config.reject_threshold`，reject 短路记 ledger 不进 generate；escalate 调 native 的超时/降级策略写入 `docs/PEASY_CONTRACT.md` 并加契约测试（对拍 in_process 与 stdio 同输入逐字段一致，含 `error.code` 映射）。验收：`tests/test_quality_transport_parity.py` 两 transport 输出 JSON 完全相等；伪造 `route` 返回 `"bogus"` 时 status exit 2。

P1-3（补证据，评测协议）：新增 `docs/CV_PROTOCOL.md` 与 `eval/val.jsonl`(≥120)/`eval/test.jsonl`（冻结），gold 32 条锁为回归集；`eval` 输出含 `run_id/seed/python/peasy_version/feature_health(CJK 覆盖率、ngram 非零率、vocab 实际大小)` 与 CV 均值±标准差、分箱校准误差；阈值由 out-of-fold 选。验收：同 commit 复跑两次指标方差为 0；`docs/STATUS_REPORT.md` 的 0.924 标注为单条示例。

P1-4（补实现，内嵌子包去留）：按 §4.4 选 A（移除 `packages/peasy-ai/`，README 改「PyPI 依赖 + bundle 回退」）或 B（`AI_DACAO_QUALITY_SOURCE=embedded|pypi` 显式切换并校验内嵌版本落在范围内）。验收：`python main.py status` 输出新增 `quality_source` 字段；README 描述与 `app/wiring` 行为一致，评审者不再误判版本被钉死。

P1-5（补证据，许可与 SBOM）：新增 `THIRD_PARTY_NOTICES.md`（cordis d088374/MIT、peasy-ai/MIT、write、paixu、bundle 内各仓），pyproject `license="MIT-0"` 且 README 首屏一行说明；`pip install pip-audit && pip-audit -r` 进 CI 周任务。验收：SBOM 生成无未知许可证项；不把 MIT 组件误标为 MIT-0。

P1-6（补实现，govrule 与白名单一致性）：给 `govrule_service` 在 cordis.yml 增 `enabled: false` 登记项，status 报告 `govrule: Skip`；加启动断言「services 目录 − registry ⊆ {lock}」。验收：故意新增一个未注册 `*_service.py`，`status` exit 2 并列出文件名。

### P2：治理与定位

P2-1 打 `v0.1.0-rc1` 标签冻结审计基线（peasy-ai 已有 tag 体系，ai-dacao 无 tag/无 release 是审计追溯的最大缺口），后续尽调针对 tag；P2-2 README 首屏三行写清「是什么 / 不是什么 / 谁不该用」，直接引用 STATUS_REPORT 的 0.3/10 与 2.5/10 自评与「级联第一级快筛」定位；P2-3 docs 索引、CHANGELOG、RELEASE_NOTES 由 CI 从命令输出与 tag 生成，禁止手写测试数与阶段数；P2-4 两仓统一 canonical owner `siwpan98` 并全量替换展示路径；P2-5 把 `gate` 中 dse_check 8.3s + sync_check 5.8s（占 76%）拆成独立 job 或缓存索引，目标 gate ~4s、pipeline <10s 写进 M0 的自动计时断言；P2-6 `SELF_EVOLUTION` 的「best 模型序列化到 output/models/、旧模型为 baseline、验证分超过才晋升」与 P1-1 合并为同一个 T 项，避免两份计划各写一套。

### 改造后的预期形态（判断，非承诺）

若 P0 全部关闭，ai-dacao 将从「开发树可跑的整合骨架」升级为「可 pip 安装、CI 真守质量门、文档与源码同源」的 0.1.0；与 peasy-ai 的关系从「文档说内嵌、实际走 PyPI」的模糊态，收敛为「peasy-ai 是带契约版本的 PyPI 上游判定器，ai-dacao 是编排与晋升决策方，bundle 仅灾备」的清晰三层。若 P0-1（PyPI 存在性）证伪且未及时发版，则当前 CI 在干净环境**必红**，全部「status rc=0」类自述都只适用于作者本机的 editable 环境——这是最需要优先排除的单一风险。

## 八、附录

### 附录A 证据来源清单

Gitee blob（均经 web_fetch 取得原文或关键行）：

- `https://gitee.com/siwpan98/ai-dacao/blob/master/stack/services/peasy_service.py`
- `https://gitee.com/siwpan98/ai-dacao/blob/master/stack/services/pipeline_service.py`
- `https://gitee.com/siwpan98/ai-dacao/blob/master/stack/services/lock.py`
- `https://gitee.com/siwpan98/ai-dacao/blob/master/stack/services/govrule_service.py`
- `https://gitee.com/siwpan98/ai-dacao/blob/master/app/wiring.py`
- `https://gitee.com/siwpan98/ai-dacao/blob/master/adapters/quality_inproc.py`
- `https://gitee.com/siwpan98/ai-dacao/blob/master/adapters/quality_stdio.py`
- `https://gitee.com/siwpan98/ai-dacao/blob/master/tools/eval_gold.py`
- `https://gitee.com/siwpan98/ai-dacao/blob/master/agent.contract.yml`
- `https://gitee.com/siwpan98/ai-dacao/blob/master/README.md`
- `https://gitee.com/siwpan98/ai-dacao/blob/master/LICENSE`
- `https://gitee.com/siwpan98/ai-dacao/blob/master/data/ledger.json`
- `https://gitee.com/siwpan98/ai-dacao/blob/master/docs/PEASY_CONTRACT.md`

Gitee tree（目录级证据）：

- `https://gitee.com/siwpan98/ai-dacao/tree/master/adapters`
- `https://gitee.com/siwpan98/ai-dacao/tree/master/bundles`
- `https://gitee.com/siwpan98/ai-dacao/tree/master/docs`
- `https://gitee.com/siwpan98/ai-dacao/tree/master/stack/services`

外部交叉验证：

- `https://gitee.com/siwpan98/peasy-ai` —— 可访问，v1.13.0 标签刚推送、最新提交「刚刚」，README 自述由 `siwpan/easy-ai` 删仓重建
- `https://gitee.com/siwpan/peasy-ai` —— 不可获取（与 siwpan98 路径不对称）
- `https://pypi.org/project/peasy-ai/` —— 仅返回 CAPTCHA 挑战页，未取得版本信息
- 上轮底稿：`/data/workspace/peasy_ai_全面尽调复核.md`（peasy-ai v1.12.0 / 1527bf1，2026年12月5日）

委托方提供、本轮未再抓取原文的证据（按「作者自述/页面快照」等级使用）：`pyproject.toml`、`main.py`、`stack/cordis.yml`、`stack/registry.py`、`.github/workflows/ci.yml`、`.gitignore`、`docs/{BASELINE-2026-12-04,STATUS_REPORT,PEASY_REVIEW,SELF_EVOLUTION,CONSTRUCTION-PLAN,RETROSPECTIVE,HANDOFF}.md`、`eval/gold.jsonl` 全量、`bundles/README.md`。这些文件的关键字段已在本报告中逐条标注等级，未升级为「源码可见」以外的强断言。

### 附录B 未能验证项逐条清单

1. PyPI 上 `peasy-ai` 是否存在 `>=1.8,<2` 的发行版（CAPTCHA 拦截）——决定 CI 是否从根上成立。
2. `pip install .` 后从非仓根目录 `ai-dacao status` 的实际表现（推断为 ModuleNotFoundError，待复现）。
3. `main.py status / eval / route / pipeline --resume` 的真实退出码与输出 JSON。
4. `python -m easy_ai quality serve` 子进程在 stdio 模式下能否用 `PEASY__QUALITY__MODEL_DIR` 正确加载模型（源码注释称「实测有效」，属自述）。
5. in_process 与 stdio 两 transport 同输入逐字段对拍（含 `error.code` 映射与超时语义）。
6. `PipelineLock` 在网络文件系统与 PID 复用场景下的行为；kill -9 后 resume 的副作用计数。
7. `bundles/{write,paixu,peasy-ai}.bundle` 的 `git bundle verify` 结果与文件大小（页面未显示大小，未执行 verify）。
8. `write_service.py` / `span_service.py` / `evolve_service.py` 全文，尤其 gate 的 `AI_DACAO_SKIP_SYNC` 语义、span 首载耗时、evolve 信号结构。
9. `packages/peasy-ai/` 内嵌子包是否完整、是否含 `src/easy_ai/quality/`、其 `__version__` 是否为 1.12.0（目录页不可获取）。
10. `vendor/cordis/` 源码与 MIT 许可证文件原文（HANDOFF 称源自 allin `d088374`，未核）。
11. `eval/gold.jsonl` 全 32 条标签分布与 `eval/gold.v2.jsonl`、`gold-candidates.jsonl` 实际内容（被 gitignore）。
12. `a8d69a6`「5 折 CV + 级联路由」的 CV 实现代码、折数、分层与 seed（相关源码未获取）。
13. Gitee `siwpan95/ai-dacao`（HANDOFF 称双端公开）、`siwpan/ai-dacao`、`siwpan/easy-ai` 的当前 HTTP 状态（本环境仅能确认 blob/tree 页面不可获取，不等于 HTTP 404）。
14. CI 最近运行记录与 commit status（OpenAPI 403，页面无可见 run）。
15. `agent.contract.yml` 中 `verification: python main.py eval` 在劣化输入下是否真的返回退出码 1。
16. MIT-0 与 MIT、vendor MIT 混合分发的合规结论（本报告只做事实陈述，不作法律判断，需法务或 SBOM 工具确认）。

> 全部「验收通过」「rc=0」「verify 通过」「404」「实测 0.924 / 0.854 / 0.696」在本报告中均为作者自述或页面快照，统一标注**待本地复现**；本报告未执行任何构建、安装或运行。复核对象为持续变动的 master 分支，建议以 tag 冻结后重跑第一章命令清单再作发布判定。

## 引用来源

[1] https://gitee.com/siwpan98/ai-dacao/blob/master/stack/services/peasy_service.py
> MODEL_DIR = ROOT / "output" / "models" / "peasy"

[2] https://gitee.com/siwpan98/ai-dacao/blob/master/stack/services/pipeline_service.py
> if resume and previous.get("ok") and previous.get("input_hash") == input_hash: previous["status"] = "skipped"

[3] https://gitee.com/siwpan98/ai-dacao/blob/master/stack/services/lock.py
> self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_RDWR)

[4] https://gitee.com/siwpan98/ai-dacao/blob/master/app/wiring.py
> from adapters import InProcQuality, StdioQuality

[5] https://gitee.com/siwpan98/ai-dacao/blob/master/adapters/quality_inproc.py
> from easy_ai.quality import QualityService

[6] https://gitee.com/siwpan98/ai-dacao/blob/master/tools/eval_gold.py
> print(json.dumps({"gold": len(rows), "good": sum(r["label"] == "good" for r in rows), "bad": sum(r["label"] == "bad" for r in rows)}, ensure_ascii=False))

[7] https://gitee.com/siwpan98/ai-dacao/blob/master/README.md
> peasy: {'available': True, 'contract': 'peasy.quality.manifest/v1', 'model_ready': True, ...}

[8] https://gitee.com/siwpan98/ai-dacao/blob/master/docs/PEASY_CONTRACT.md
> 版本策略：契约版本 v1 独立于包版本；peasy 1.8 → 1.9 只要不动契约，本仓无需改动

[9] https://gitee.com/siwpan98/ai-dacao/tree/master/bundles
> 旧仓 write / paixu / peasy-ai 的完整历史（git bundle --all），已 verify。

[10] https://gitee.com/siwpan98/peasy-ai
> 按既有做法删仓重建为 siwpan/peasy-ai，而非在旧仓上改名 —— 避免残留矛盾内容。旧地址已失效且无重定向。

[11] https://gitee.com/siwpan98/ai-dacao/blob/master/LICENSE
> A short and simple permissive license with no conditions, not even requiring preservation of copyright and license notices.

[12] https://gitee.com/siwpan98/ai-dacao/blob/master/data/ledger.json
> "generated_at": "2026-12-05 00:58:30"

[13] https://gitee.com/siwpan98/ai-dacao/tree/master/docs
> REFACTOR-PLAN.md

[14] https://gitee.com/siwpan98/ai-dacao/blob/master/stack/services/govrule_service.py
> """govrule 适配器：只消费四值 verdict，不引入 DSL 依赖。"""

[15] https://gitee.com/siwpan98/ai-dacao/blob/master/agent.contract.yml
> role: 内容质量路由/流水线（peasy 快筛 + 规则门 + 可选 govrule 裁判）

[16] https://gitee.com/siwpan98/ai-dacao/tree/master/adapters
> feat(W2): 端口化 —— 五个 Protocol + quality 双实现 + 配置切换 + 契约冒烟

[17] https://gitee.com/siwpan98/ai-dacao/blob/master/adapters/quality_stdio.py
> command=command or [sys.executable, "-m", "easy_ai", "quality", "serve"]
