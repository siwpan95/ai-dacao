# peasy-ai 全面尽调复核（siwpan98/peasy-ai @ master 1527bf1 / v1.12.0）

## 摘要

结论先行：**可以信其"结构"，不能信其"数字"，值得继续投入但必须先做一轮证据收口**。

1. **架构不是空壳**。12 层包（L0 kernel → L11 interfaces）、12 个 Protocol、9 类注册表在源码与 CHANGELOG 1.2.0 条目中均可对应到真实文件；质量契约 `peasy.quality.v1` 的 contract/facade/bridge/manifest 四件套是本项目工程水准最高的部分——`validate_response()` 双向守字段、`error.data.code` 映射回同一异常类型、`manifest()` 显式禁止返回 pickle/tokenizer 实例，这三点都是经过真实缺陷（1.8.0 的 dropout 非确定性）反向打磨出来的[4][5]。
2. **关键安全语义有两处与宣传口径不符（源码可见）**。`interfaces/server.py` 中默认 `server.host=127.0.0.1`，token 缺省为空串，未见"非回环地址且无 token 即拒绝启动"的阻断分支[9]；`plugins/discovery.py` 的信任闸是 allowlist + 显式 `trust=True`，**没有签名或哈希校验**，且 `docs/PLUGINS.md` 自承"插件在同进程执行，等同原生代码；没有权限隔离"[6][7]。
3. **评测数字存在明确的版本漂移**。CHANGELOG 1.12.0 记 479 passed，而 README「开发」「实测基线」两处仍写 `127 passed` / `tests/ # 127 项单元测试`，PLAN §1.1 亦以"127 测试全绿"描述 1.1.0 现状[1]；30 题金标是硬断言（Recall@5≥0.9、MRR@5≥0.8，无 skip），但夹具自标"不外推生产"[11]。
4. **自洽性缺口集中在文档层**：README 标题仍为"easy-ai — 通用 AI 对话框架"、小标题写"2.0 框架"而 pyproject 为 1.12.0、目录树停留在 1.0.0 的五目录简化版、Gitee HTTPS 克隆名 `siwpan` 与 SSH/PLAN 落地点 `siwpan98` 并存、`agent.contract.yml` 的 repo 仍写 `ai-dacao-peasy`、`requirements.txt` 含 jieba/numpy/openpyxl/scikit-learn 而 `dependencies=[]`。这些都不影响运行，但会直接破坏第三方复现与審計信任。
5. **实跑验证为零**。受沙盒出站策略拦截（clone / raw / archive / OpenAPI / PyPI JSON 均 403 policy_default_denied），本报告全部结论来自 Gitee blob/tree 页面原文静态审读；`pytest`、`selfcheck.py`、`peasy-ai doctor`、干净 venv extras 组合安装均**未执行**，所有验收数字标注"待本地复现"。

优先级判断：P0 是"补证据"（server 启动策略、CI 实跑结果、479 vs 127 文档收口、零依赖声明的守门测试是否真在默认测试集内）；P1 是"补实现"（非回环无 token 拒启、插件来源完整性校验、编排台账的 intent/done 原子性测试、OpenAI 错误体与 `/v1/models`、`/v1/embeddings` 的实际路由）；P2 是定位与文档治理（单一名称、单一版本号来源、README 重写）。

## 一、复核范围、证据口径与限制

本次复核的对象是 Gitee 仓库 `https://gitee.com/siwpan98/peasy-ai` 的 master 分支，版本标识 v1.12.0、提交 1527bf1、48 次提交、8 个 tag（v1.12.0 / v1.11.0 / v1.10.0 / v1.9.0 / v1.8.0 / v1.7.1 / v1.7.0 / v1.2.0），Python 100%、MIT、0 Star / 0 Fork / 1 Watch（页面可见，PLAN.md 与仓库首屏）。复核覆盖委托给定的三条主线：落地度与自洽性、技术实现质量、评测可复现性，并额外审读命名与发行策略的外部风险。

### 证据分级：四类标记贯穿全文

本报告对每一条事实标注其证据等级，等级决定它能支撑多强的结论：

- **源码可见**：通过 Gitee blob 页面读到真实代码行或真实文档原文，可据此判断"代码里写了什么"，但不能判断"跑起来是什么结果"。
- **页面可见**：仓库首屏、目录树、tag 列表、文件清单与最近提交说明，可证明文件"存在"及其归属版本，不能证明内容正确。
- **作者自述**：PLAN.md、CHANGELOG.md、README、docs/ 中的陈述，包括"验收结果""未做（如实）"等自评，一律视为声明而非事实。
- **实跑验证**：本次为**零**。任何"479 passed""import 约 6ms""Recall@5 1.0"在本报告中都只是作者自述或测试源码中的阈值，不是本次测得的结果。

这一区分不是形式主义。该项目的 PLAN.md 本身就以"诚实记账"为设计原则（§16 各阶段均设"实现取舍/未做（如实）"栏），因此复核的价值恰恰在于把作者自述与源码事实对齐，而不是替作者把自述升级成结论。

### 出站限制与已采用的替代路径

沙盒对 `git clone`、Gitee raw、archive 下载、Gitee OpenAPI、PyPI JSON 均返回 403（policy_default_denied）。可行路径只有 `https://gitee.com/siwpan98/peasy-ai/blob/master/<path>` 与 `.../tree/master/<path>` 的页面原文；`siwpan`（无 98）路径与 `raw/` 路径不可用。据此：

- 已取得源码原文的文件：`quality/{contract,facade,bridge,manifest}.py`、`plugins/discovery.py`、`orchestration/{runtime,checkpoint}.py`、`guardrails/taint.py`、`actions/{approval,netguard}.py`、`interfaces/{server,streams,openai_api}.py`、`__init__.py`（委托方已核）、`selfcheck.py`（委托方已核）、`tests/{test_import_budget,test_retrieval_gold,test_plugins,test_no_abs_paths}.py`、`schema/quality.contract.json`、`eval/knowledge_gold.jsonl`、docs 四篇、CHANGELOG、PLAN 前半。
- **未获取**（不推测其内容）：`quality/tokenizer.py`、`interfaces/http_api.py` 全文路由表、`orchestration/graph.py` 的 intent/done 写入细节、`guardrails/{input,output,policy,audit}.py` 全文、`.github/workflows/ci.yml`（三种 URL 形态均失败）、`tests/no_deps/` 目录是否存在、PLAN §17.3/§17.4/§19/§22 的完整原文表格（blob 二次抓取只返回仓库首屏）、`docs/BASELINE_*` 的原始输出。
- 外部交叉验证仅完成到"PyPI 上 `Easy-AI 1.0.1.3`（2021）存在、属占位性质"这一层（委托方已核，本环境 PyPI JSON 不可达，未能二次确认）；`peasy-ai` 是否已在 PyPI 注册**未能验证**。

### 本地复核命令清单（请在项目根目录执行）

```bash
# 0. 身份与版本一致性
git remote -v; git rev-parse HEAD; git describe --tags --exact-match 2>/dev/null
git tag --list; git log --oneline | wc -l
python - <<'EOF'
import tomllib,pathlib
p=tomllib.loads(pathlib.Path('pyproject.toml').read_text())
print(p['project']['name'], p['project']['version'], p['project'].get('dependencies'))
EOF

# 1. 全量测试与计数核对（对照 CHANGELOG 479）
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'          # 核心应零依赖；此步会拉 dev 依赖，属预期
python -m pytest tests -q --disable-warnings | tail -5
python -m pytest tests --collect-only -q | tail -1

# 2. 零依赖守门：干净 venv 只装核心
python -m venv /tmp/core && /tmp/core/bin/pip install --no-deps .
/tmp/core/bin/python -c "import easy_ai; from easy_ai import AICore; print('core ok')"
/tmp/core/bin/pip list --format=freeze
for e in numpy jieba sklearn all; do
  python -m venv /tmp/$e && /tmp/$e/bin/pip install ".[$e]" >/dev/null && \
  /tmp/$e/bin/python -m pytest tests -q -k "not slow" | tail -1
done
ls tests/no_deps 2>/dev/null || echo "NO tests/no_deps —— 零依赖无自动守门"

# 3. 导入预算与 doctor
python -X importtime -c "import easy_ai" 2>&1 | tail -3
python -m pytest tests/test_import_budget.py -q
peasy-ai doctor

# 4. selfcheck 覆盖面与确定性
python selfcheck.py; python selfcheck.py   # 两次输出应一致（random.seed(2026)）

# 5. 质量契约：进程内 vs stdio 逐字段对拍
python -m easy_ai quality manifest > /tmp/m.json
python - <<'EOF'
from easy_ai.quality.facade import QualityService
from easy_ai.quality.contract import validate_response, NoModelError
s=QualityService()
for m,r in [("manifest",s.manifest())]:
    print(m, validate_response(m,r))
try: s.classify("测试")
except NoModelError as e: print("code =", e.code)
EOF
python -m easy_ai quality classify --text "测试" ; echo "exit=$?"   # 应 QUALITY_NO_MODEL

# 6. 插件信任闸（不装任何真插件）
python -m easy_ai plugin list
python -m easy_ai plugin load demo 2>&1 | grep -i allowlist
python -m easy_ai plugin load demo --trust 2>&1 | tail -3

# 7. 编排：检查点原子写 + 崩溃续跑（在临时目录跑，勿污染工作区）
PEASY_CHECKPOINT_DIR=/tmp/ckpt python -m easy_ai run --help
# 手工：跑到一半 kill -9，再 graph.resume(thread_id)，比对副作用台账 intent/done 是否重复执行

# 8. 服务端启动策略（关键验证项，务必在隔离网络名称空间跑）
PEASY_SERVER_TOKEN= python -m easy_ai serve --host 0.0.0.0 --port 18765 2>&1 | head -5
# 期望（建议修正后）：拒绝启动并给出非回环需 token 的提示；当前源码未见该分支
curl -s localhost:18765/v1/models | head -c 300
curl -sN -H 'Last-Event-ID: 3' localhost:18765/v1/chat/completions | head -5

# 9. OpenAI 兼容形状
curl -s localhost:8765/v1/chat/completions -H 'content-type: application/json' \
  -d '{"model":"x","messages":[{"role":"user","content":"hi"}]}' | python -m json.tool
curl -s localhost:8765/v1/models | head -c 200; curl -s localhost:8765/v1/embeddings \
  -H 'content-type: application/json' -d '{"input":"a"}' | head -c 200

# 10. 评测与金标
python tools/eval_retrieval.py | python -m json.tool    # queries 必须=30
python -m easy_ai eval run --help
python tools/eval_neural.py 2>&1 | tail -20

# 11. 静态治理
python -m pytest tests/test_no_abs_paths.py -q
pip install pip-audit && pip-audit -r requirements.txt
grep -rn "siwpan\|ai-dacao\|easy-ai\|2.0 框架\|127 passed\|127 项" README.md agent.contract.yml pyproject.toml PLAN.md | head -40

# 12. CI 真实状态（本地无法看 Gitee 页面时）
curl -s "https://gitee.com/api/v5/repos/siwpan98/peasy-ai/commits/1527bf1/statuses" | python -m json.tool
```

## 二、审计证据表

下表按"声明 → 证据 → 判定"紧凑排列。判定口径：**成立**＝源码可见且与声明一致；**存疑**＝方向对但边界/条件未被证明或存在版本漂移；**不符**＝源码与声明直接冲突；**未验证**＝需实跑或文件未获取。

表1：三层声明的审计判定（共 30 条，核心风险集中于接口层与文档层）

| # | 声明（来源） | 证据（等级） | 判定 |
|---:|---|---|---|
| 1 | 12 层内核全部落地（PLAN/ARCHITECTURE） | 顶层 22 子包页面可见；CHANGELOG 1.2.0 列 12 层+12 Protocol；ARCHITECTURE L0–L11 标注 ✅，L2 仅"协议+最小实现"（源码可见/自述） | 成立（结构）/存疑（L2、L5 深度） |
| 2 | 核心零硬依赖（PLAN 五个不变） | pyproject `dependencies=[]`（委托方核）；requirements.txt 含 4 项第三方（页面可见）；`tests/no_deps` 未获取 | 存疑 |
| 3 | `import easy_ai` 约 6ms、≤80ms 门禁 | test_import_budget.py：`BUDGET_MS=80.0`，子进程 perf_counter 且断言 `easy_ai.ai.core not in sys.modules`（源码可见）；6ms 为自述 | 成立（门禁存在）/未验证（实测值） |
| 4 | `__all__` 11 项、_LAZY 9 符号 + Runtime 惰性导入 | `__init__.py` 用 `__getattr__`+importlib，包根仅版本常量（委托方源码可见） | 成立 |
| 5 | 质量契约 6 方法、同结构同异常 | contract.py `METHODS` 含 classify/route/review/select/train/manifest，`validate_response` 校验必填返回字段；bridge `_CODE_MAP` 还原 `NoModelError` 等（源码可见） | 成立（契约层） |
| 6 | facade 与 stdio 桥接"逐字段一致" | 两端共用 `validate_request/validate_response`，但本次未做同输入对拍；bridge 超时 30s 抛 `BridgeError`，facade 无超时概念（源码可见） | 存疑（需对拍，超时语义本就不同） |
| 7 | manifest 不携带模型对象 | manifest.py 注释明确"一旦返回 pickle 或 tokenizer 实例，跨进程就又不成立"，字段仅版本/哈希/指标/spec（源码可见） | 成立 |
| 8 | classify 无模型报 QUALITY_NO_MODEL | contract.py `NoModelError.code="QUALITY_NO_MODEL", http_status=409`；facade `_ensure_loaded` 抛 NoModelError（源码可见） | 成立（待本地复现 exit code） |
| 9 | train 劣于基线不晋升 | schema 自述（委托方核）；train 实现与基线比较逻辑未获取 | 未验证 |
| 10 | 插件"发现不执行、加载要信任" | discovery.py：`discover()` 只读 entry point/`*.py` 元数据；`load()` 校验 `name in allow` 或 `trust` 否则 ContractError（源码可见）；test_plugins.py 四分支覆盖（源码可见） | 成立 |
| 11 | 插件有签名/完整性校验 | discovery.py 无 hash/signature 字段；docs/PLUGINS.md 自承同进程、无权限隔离（源码可见） | 不符（若宣称"信任闸=防恶意代码"） |
| 12 | 检查点崩溃可续跑 | checkpoint.py：`schema=1`、写 `.tmp` 后 `os.replace` 原子替换、`thread_id` 专属 JSON（源码可见）；runtime.py 提示"无法仅凭 thread_id 恢复，请用相同图定义 resume"（源码可见） | 成立（原子写）/存疑（续跑需同图定义） |
| 13 | 副作用"至多一次"（intent/done 台账） | graph.py 未获取；runtime/checkpoint 可见意图与路径记录，无幂等键字样 | 未验证 |
| 14 | 审批令牌防重放 | approval.py：HMAC-SHA256 签 payload（工具名+参数摘要+nonce+过期+risk），`consume()` 锁内登记 nonce，`_used` 落盘清理（源码可见） | 成立（单进程内）；多进程共享台账未验证 |
| 15 | netguard 防 SSRF | netguard.py：拦截 private/loopback/link-local/multicast/reserved/unspecified，解析所有 A 记录，`check_redirect` 复用 `check_url`；注释自承 DNS rebinding TOCTOU（源码可见） | 成立（解析期）/存疑（rebinding） |
| 16 | 非回环无 token 拒绝启动 | server.py：默认 host `127.0.0.1`、token 取 config/env 缺省 `""`，`App(..., token=token)`，未见拒启分支（源码可见） | 不符 |
| 17 | SSE 断线续传 | streams.py：生成线程入带 TTL+容量上限的缓冲，`Chunk.sse()` 输出 `id: {index}`，`read(from_index)` 可续；非持久日志（源码可见） | 成立（秒级重连内） |
| 18 | OpenAI 兼容服务 | openai_api.py：映射 `/v1/chat/completions`、`/v1/models`、`/v1/embeddings`，`to_openai_response`/`chunk_payload` 固定 object 字段；后两者仅见 payload helper，未见路由接线与结构化错误体（源码可见） | 存疑 |
| 19 | 五层护栏 + 污点追踪 | taint.py `SINK_BLOCK` 定义 untrusted→exec/pay、injection→exec/net/pay、secret→net/exec/pay、pii→net/pay，`check_flow` 默认 deny（源码可见）；input/output/policy/audit 未获取 | 成立（taint）/未验证（其余四件） |
| 20 | 479 passed（CHANGELOG 1.12.0） | CHANGELOG 递增 328→350→419→448→466→479（作者自述）；README 两处仍 127；实跑未执行 | 存疑（版本漂移，待复现） |
| 21 | 30 题检索金标、Recall@5 1.0 | test_retrieval_gold.py 硬断言 `queries==30`、`recall@5>=0.9`、`mrr@5>=0.8`，无 skip（源码可见）；eval/knowledge_gold.jsonl 每行 `{query, expected}`（源码可见）；1.0 为 PLAN 自述且注明"夹具结论，不外推生产" | 成立（门禁）/未验证（指标值） |
| 22 | 三道评测门禁 | evaluation 层门禁实现未获取；CHANGELOG 1.9.0 记"评测门禁 + trace 体检"（自述） | 未验证 |
| 23 | selfcheck 可作启动验证 | selfcheck.py 仅覆盖 DiceRoller 四例、NarrativeEngine 场景跳转、create().learn()/respond() 记忆往返，seed(2026)，不 import tkinter、不碰模型（委托方源码可见） | 成立但覆盖极窄 |
| 24 | CI 自检（clean clone→装依赖→selfcheck） | README 根列表提交说明如此；ci.yml 三种 URL 均抓取失败；Gitee 流水线页无运行结果 | 未验证 |
| 25 | README=项目真相 | README 标题"easy-ai — 通用 AI 对话框架"、小标题"2.0 框架"、目录树 1.0.0 五目录、基线段 127 passed（页面可见） | 不符 |
| 26 | 单一仓库地址 | 页面标题 siwpan/peasy-ai、HTTPS 克隆 siwpan/peasy-ai.git、SSH siwpan98、README 写 siwpan、PLAN 落地点 siwpan98（页面可见） | 不符 |
| 27 | agent.contract.yml 指向本仓 | 文件 `repo: ai-dacao-peasy`，entrypoint `python -m easy_ai --help`，verification `python -m pytest tests -q`（委托方核） | 存疑（疑为判定器仓/历史遗留） |
| 28 | narrative/trpg 能力完整 | PLAN §16.10"未做（如实）"：narrative 图导出/存档迁移、trpg 角色卡/模组 schema 校验未加；README 已落地表未标注（自述 vs 页面可见） | 不符（文档未同步缺口） |
| 29 | P9 剩余＝六篇 guide + API ref + 性能基线 + extras 组合 + 2.0.0 | PLAN 顶部状态与 §16.11 一致；docs/ 实有 11 篇且 SUMMARY.md 仍是 v2.4.0 时代"57 个测试用例"（自述/页面可见） | 成立（自认未完成） |
| 30 | 协议版本 MCP 2026-07-28 无状态、A2A v1.0.1 | PLAN §1.6/§18/§21 自标"待复核"；本环境未能外部确认 | 未验证（不替作者确认） |

从表中可读出一条清晰的风险梯度：L0–L8 的"结构+契约"层面几乎全部成立且有好测试守着；风险集中在 L11 接口层的启动安全与 OpenAI 错误语义、以及 L9/L10 的"数字从哪来、谁能复现"。换言之，这不是一个"吹牛"的项目，而是一个**实现跑在文档前面、文档跑在证据前面**的项目。

## 三、架构技术深描：L0–L11 逐层

 architectures 的设计哲学在 ARCHITECTURE.md 里写得很直白："依赖方向只向下。跨层调用通过 Context 的注册表与事件总线，不 import 具体实现"，并且"所有 `features.*` 均为 false。不配置任何新段时：`AICore()` 仍走规则 / 记忆 / 马尔科夫 / TextCNN，respond() 行为与 1.1.0 一致"[3]。这是本项目最值得肯定的工程决策：它把"12 层"从一次高风险重写，变成了可逐步替换 Null 实现的增量工程，并且用向后兼容作为硬约束。下面逐层写"设计了什么 / 源码里看到什么 / 短板"。

### L0 kernel：契约、注册表、容器、配置 v2

设计了什么：CHANGELOG 1.2.0 列出 12 个核心 Protocol（Component / ModelProvider / Tool / MemoryStore / Retriever / IndexBackend / Guard / Planner / CheckpointStore / TraceExporter / Pack / Transport）、泛型注册表、服务容器、事件总线、分层配置、特性开关、错误分类、生命周期（拓扑启动+失败回滚）、版本核对；配置 v2 含 `schema/config.schema.json`、v1 自动迁移、`PEASY__SECTION__KEY` 环境变量覆盖与 `${env:}/${file:}/${secret:}` 引用[1]。

源码里看到什么：quality 层的错误体系继承自 `PeasyError`（`QualityError.code="QUALITY_ERROR", http_status=500`），说明错误分类是统一基类而非散落的 `ValueError`[4]；`test_no_abs_paths.py` 扫描 `src` 与 `schema` 下 `.py/.json/.md`，用四条正则禁掉 `C:\`、`/g/repos`、`/Users/`、`/home/`，这是"可移植性"被写成测试的实例[12]。

实现短板：配置 v2 的 schema 与迁移逻辑未获取源码，`${secret:}` 的解析后端（是否落明文、是否进 trace）无法判断；生命周期"失败回滚"是否有回滚测试未知。建议把这三类都补成 contract test，而不是只在 CHANGELOG 里记一笔。

### L1 models：provider、路由、计量

设计了什么：4 个 provider + 路由（ARCHITECTURE 标注 ✅），PLAN 目标为 7 类 provider + 熔断 + 预算[3]。

源码里看到什么：插件协议是鸭子类型——插件对象提供 `register(context)` 或 `setup(registry)` 之一即可，"不强制继承基类——继承会把 Python 版本/内部类写进对方依赖"[6]；`PluginInfo` 携带 `dist`/`version`，说明 provider 可以作为插件外挂。

实现短板：路由的"按置信度/成本/延迟择优"在 L1 是否真有实现、熔断状态是否持久化，未获取；`quality.facade` 的 `model` 参数与 L1 路由器的模型选择是否是同一套命名空间，需本地对拍（facade `classify(text, model=None)` 直接走 `self.model_dir`，看起来是**独立的小模型通道**，与 L1 大模型路由并非一物）[4]。这一点若不清，会出现"两个 model 概念"的认知分叉，建议在文档里明确命名为 quality-model 与 chat-model。

### L2 nlu 与 L3 knowledge：最容易被高估的两层

设计了什么：L2 归一化/意图/槽位/改写/校准，ARCHITECTURE 只标"协议 + 最小实现"；L3 摄取→切块→BM25+FTS5+引用[3]。

源码里看到什么：检索侧有真金标——`eval/knowledge_gold.jsonl` 每行 `{"query": "...", "expected": "architecture.md"}`，`test_retrieval_gold.py` 起子进程跑 `tools/eval_retrieval.py`，断言 `data["queries"]==30`、`recall@5>=0.9`、`mrr@5>=0.8`，**没有任何 skip 条件**[11]。金标 query 形如"注册表 名称到工厂 优先级""Context resolve require 区别"，即考的是 API 语义检索而非泛泛关键词，设计是到位的。

实现短板：金标只有 `query` 与单个 `expected`，没有 `relevant_ids` 多相关文档、没有难度/类别标签，因此 Recall@5=1.0 在"每题只有一个正确文档、语料仅 11 篇 docs"的条件下几乎不构成挑战；README 引用的"7,950→108,647 token、重排序 0%/60%/40%"来自 `docs/BASELINE_*`，本次未获取原始输出，属自述。建议把金标扩到含"应拒答/无答案"负例与多相关文档，并把 baseline 原始 JSON 随 tag 归档。

### L4 memory 与 L5 reasoning：旧能力与新骨架的接合部

设计了什么：五层记忆（工作/情景/语义/程序/画像）+ 巩固 + 遗忘 + 时序事实；L5 规划器[3]。

源码里看到什么：selfcheck 只验证 `create().learn()/respond()` 的记忆往返，即**只有最老的键值记忆被无头自检覆盖**，五层记忆的巩固/遗忘/时序事实完全没有自检入口。trpg 领域包的角色卡/模组 schema 校验按 PLAN §16.10 明确"未做"。

实现短板：领域包（paotuan/trpg/narrative）是 README"已落地"叙事的主要来源，而 PLAN 自承有缺口、README 表格未标注——这是典型的"旧功能被新架构宣传顺带背书"。建议在每个领域包 `__init__` 或包级 `CAPABILITIES` 常量里显式列 `implemented/known_gaps`，README 表格由脚本从该常量生成。

### L6 actions：权限、沙箱、审批、netguard（安全实现最扎实的一层）

设计了什么：Tool 协议 + 能力权限 + 沙箱 + 人工审批 + MCP 客户端/服务端（1.6.0）[1]。

源码里看到什么，按重要性排序：

**审批令牌是本仓库最接近生产级的一段代码**。`approval.py` 的 `issue()` 构造 payload `{t: 工具名, a: args_digest(args), n: secrets.token_urlsafe(12), e: 过期时间戳, r: risk}`，用 HMAC-SHA256 签名后拼成 `prefix.body.sig`；`verify()` 逐项比对工具名、参数摘要、过期时间；`consume()` 在 `threading.Lock` 内检查 `_used` nonce 并登记，重复即抛 `ApprovalRequired("审批令牌已被使用（重放被拒绝）")`，且 `_used` 会 `_flush_locked()` 落盘[8]。注释给出的动机很准："若只记「用户批准了 read_file」，第二个不同的参数就能复用"。

**netguard 的边界写得比大多数自研框架诚实**。`_is_blocked_ip` 覆盖 `is_private / is_loopback / is_link_local / is_multicast / is_reserved / is_unspecified`；`check_url` 对非 IP 主机会 `resolve_addresses()` 解析全部记录并逐一拦截；`check_redirect` 把相对 Location 合并回原 netloc 后复用 `check_url`，避免"校验的是 A、请求的是 B"。同时源码注释明写"DNS 解析与真正连接之间存在 TOCTOU 窗口，攻击者可用 DNS rebinding 绕过"，并声明"不能替代出口防火墙"[8]。

实现短板（三条，都可证伪）：

1. 防重放的 `_used` 是**进程内字典 + 落盘清理**，跨进程/多副本部署时两个进程可各自放行同一 nonce。成立条件是"单进程、同一 ApprovalManager 实例"。推翻方法：起两个进程共享同一台账目录，并发 `consume()` 同一 token，看是否双双成功。建议把 nonce 登记改为带唯一约束的持久化存储（SQLite `INSERT ... ON CONFLICT DO NOTHING` 判断受影响行数），或直接文档化"单进程语义"。
2. `args_digest` 的规范化细节未获取：若对 dict 未做 `sort_keys`、对 float/None 处理不一致，则"语义相同、序列化不同"的参数会被误拒，或"序列化相同、语义不同"被误放。建议补一条 property test。
3. sandbox.py / executor.py 未获取，"沙箱"究竟是子进程资源限制还是仅路径白名单，无法下结论；PLAN §1.6 自称"分层可把 ASR 从 73% 降到 8.7%，自适应攻击仍 >85%"是引用外部数据，不是本项目测得，不应写进 README 当能力指标。

### L7 orchestration：检查点很干净，台账语义待证

设计了什么：状态图 + 检查点 + 中断恢复 + 单/多智能体 + A2A（1.7.0，P5）[1]。

源码里看到什么：`checkpoint.py` 定义 `SCHEMA = 1`，`JsonCheckpointStore` 默认目录 `.peasy/runs`；`_write()` 先写 `path.with_suffix(".tmp")` 再 `os.replace(temp, path)`，是标准原子替换；`from_dict()` 对 `schema > SCHEMA` 直接抛 `CheckpointError("检查点版本 … 高于当前支持的 1，请升级 peasy-ai")`；`load()` 在 `self._lock` 内读取[10]。`runtime.py` 的 docstring 承诺"断了就 `resume(thread_id)`，检查点里同时存了 `__workflow_path__` / `__agent__`"，但同一文件也明确提示"该运行记录由调用方直接构造的图产生，无法仅凭 thread_id 恢复；请用相同图定义 `graph.resume(thread_id)`"[10]。

实现短板：这是**"崩溃续跑"的真实边界**——恢复要求调用方用同一份图定义重建，图定义若随代码升级而改变，老检查点可能无法语义正确恢复（schema=1 只校验版本不校验图指纹）。建议把图定义哈希写入检查点并在 resume 时比对，不匹配时 fail loud 而非静默错续。至于"副作用台账 intent/done → 至多一次执行"，`graph.py` 未获取，本次**不能确认**；这是编排层最承重的不变量，必须有 kill -9 注入测试（见第十一章 P0-4）。

### L8 guardrails：污点模型设计正确，覆盖未验证

设计了什么：五层防线 + 策略 DSL + 污点标记 + 审计链 + PII 脱敏（1.9.0，P6）[1]。

源码里看到什么：`taint.py` 的 `SINK_BLOCK` 是一张紧凑的能力矩阵——`untrusted` 禁 `exec/pay`，`injection` 禁 `exec/net/pay`，`secret` 禁 `net/exec/pay`，`pii` 禁 `net/pay`；`check_flow(sources, sink_risk)` 遍历来源标签，命中即收集并返回 `GuardDecision(action="deny", ...)`；`mark(key, labels)` 以集合并集累积标签，未知标签抛错[9]。设计意图写在模块 docstring：工具输出标 `untrusted`，生成参数前用 `check_flow` 检查，高风险 sink 遇污点"直接拒，或者降级为需要审批"。

实现短板：污点是**显式 mark/check 的手动传播**，不是语言级或 AST 级自动传播——任何新增工具若忘记在参数生成前调 `check_flow`，污点即静默逃逸。这是可预见的头号护栏缺陷。建议：在 `Tool` Protocol 的执行入口做强制前置检查（默认 deny，需显式声明 `sink_risk`），并加一条元测试扫描所有内置工具的 `executor` 是否都经过 `check_flow`；另补 `input/output/policy/audit` 四件的对抗用例（本次未获取源码）。

### L9 evaluation 与 L10 telemetry：门禁存在，可观测性细节未获取

设计了什么：数据集 + 指标 + LLM judge + 回归门 + 报告 + 轨迹回放；span/trace/metrics 按 OTel GenAI 字段、默认只落本地 JSONL[3]。

源码里看到什么：检索金标回归门是硬断言（见 L3）；CHANGELOG 1.9.0 Fixed 记录"eval run 在无模型时不再输出「准确率 0」"——这是一条很有价值的诚实性修复：无模型时输出 0 会被误读为"模型很差"，而非"没跑"[1]。telemetry 的脱敏与 trace 体检实现未获取。

实现短板：三道门禁的具体阈值、失败时是否阻断 release、门限是否随 tag 版本化，均无源码证据；`docs/BASELINE_*` 六篇数字没有机器可读的 baseline JSON 与 tag 绑定。建议把"基线快照 + 门限"做成 `eval/baselines/v1.12.0.json` 随 tag 提交，CI 对比的是文件而不是 README 文字。

### L11 interfaces：功能最全、风险最集中

设计了什么：CLI / HTTP+SSE / WebSocket / OpenAI 兼容 / Web UI（1.10.0，P7）[1]；目录实证为 `cli.py / http_api.py / openai_api.py / server.py / streams.py / web.py` 六文件（页面可见）。

**server.py 的启动策略与"本地优先"承诺存在直接冲突**。`serve_forever()` 中 `bind_host = host or config.get("server.host", "127.0.0.1")`、`bind_port` 默认 8765；`__init__` 中 `token = config.get("server.token","") or os.environ.get("PEASY_SERVER_TOKEN","") or ""`，随后 `self.app = App(self.router, token=token, ...)`。整条链路里**没有"host 非回环且 token 为空 → 拒绝启动"的分支**，空 token 直接传给 App[9]。这意味着 `peasy-ai serve --host 0.0.0.0` 在默认配置下会起一个无鉴权服务；若 App 内部把空 token 解释为"不校验"，则是公网裸奔；若 App 把空 token 解释为"全拒绝"，则服务不可用但仍占用端口。两种解释都劣于"启动即拒绝并给出修复提示"。这是本次复核中**唯一一条判定为"不符"的安全项**，建议列为 P0 实现项（不是文档项）。推翻/确认方法见第一章命令清单第 8 步。

**streams.py 的 SSE 续传设计是对的，但语义要写清**。生成在独立线程，事件按 `index` 入缓冲，连接只是"缓冲区的读者"，断线不影响生成；`Chunk.sse()` 输出 `id: {index}\ndata: {data}\n\n`；`read(stream_id, from_index, timeout_s=15.0)` 用 `threading.Condition` 等待；缓冲区有 TTL 与容量上限，模块 docstring 明说"这东西是给「断线几秒内重连」用的，不是持久日志"[9]。短板：重连超过 TTL 后客户端拿不到 `Last-Event-ID` 之后的事件，而协议上 SSE 客户端通常会一直重放该 id——建议超界时返回明确的 `409/416` 或发一个 `event: resync` 告知客户端重新发起，而不是静默从头/断流。另需确认 `http_api.py` 是否真的解析了 `Last-Event-ID` 请求头并传给 `read(from_index=...)`（该文件未获取）。

**openai_api.py 是"形状兼容"而非"完整兼容"**。源码注释自承"只做「协议形状」的翻译，不做语义加工：请求里的未知字段忽略；`content` 既接受字符串也接受 parts 数组（只取 text part）；响应固定 `object: chat.completion`，流式固定 `chat.completion.chunk`"，并有 `to_openai_response()`（含 `finish_reason or "stop"`）与 `chunk_payload()`（`delta` + `finish_reason`）；模块头声明映射 `/v1/chat/completions`、`/v1/models`、`/v1/embeddings`，但本次可见内容中后两者只有 `models_payload` / `embeddings_payload` helper，未见路由接线；请求解析错误直接 `ValueError`，未见 OpenAI 风格 `{"error": {"message", "type", "code", "param"}}` 结构化错误体[9]。实际影响：官方 OpenAI SDK 在 4xx/5xx 时会尝试解析 error 体，拿不到结构化字段会退化成通用 APIError，集成方排障成本上升；`n>1`、`logprobs`、`tool_calls` 字段被"忽略未知字段"吞掉，调用方可能误以为生效。建议至少补齐 error 体、`/v1/models` 实装、`stream_options.include_usage` 与 `tool_calls` 的显式"不支持即报错"策略（静默忽略比报错更危险）。

### 领域包、插件与配置 v2、CLI 的横切观察

领域包（`paotuan`、`trpg`、`narrative`、`packs`）是 1.0 时代的能力被 `Pack` Protocol 收编后的产物，package-data 仍打进 `config/data/paotuan` 资源（pyproject，委托方核），说明打包路径是真实在用的；短板是能力清单没有机器可读的"已实现/未实现"声明，导致 README 与 PLAN 打架（见第四章）。

插件层是 1.12.0 的主交付，设计克制且诚实：entry points 为主、本地 `plugins.paths` 目录为辅、allowlist 兜底；`discover()` 只读元数据不 import（test 断言 `"no_such_module_xyz" not in sys.modules`）；`load()` 未在 allow 且未 `trust=True` 即 `ContractError` 并给出"把它加入 plugins.allow，或用 --trust 单次放行"的可操作提示；导入失败记入 `PluginInfo.error` 不抛栈；动态加载的本地插件进 `sys.modules` 避免重复执行与相对导入失锚[6][13]。短板已在证据表第 11 条说明：**这是"意外执行"的防线，不是"恶意代码"的防线**，文档说清楚了，但 README 若简写成"插件信任闸"就会被误读。

配置 v2 与 CLI：CHANGELOG 1.2.0 明确 `run / agent / serve / tool / mcp / index / memory / eval / trace / plugin / model / quality` 注册为桩、退出码 2，而 1.12.0 已有 `plugin list|show|load`、`quality`、`doctor` 等实装[1]。建议维护一张"CLI 命令 × 实装版本 × 是否仍为桩"的表由 `doctor` 输出，避免用户把退出码 2 当 bug 报。

## 四、自洽性与定位漂移专章

这一章的结论是：**项目有四个"真相源"在互相覆盖，而没有任何一个是唯一真相**。README、PLAN.md、CHANGELOG.md、pyproject.toml 各自讲一个阶段的故事，且都没有被标记为历史文档。

### 定位漂移：三个名字、三种自我描述

Gitee 简介写"peasy-ai 自研文本质量路由/模型工具包"（页面可见，与 PLAN blob 页首屏一致），README 标题是"easy-ai — 通用 AI 对话框架"，PLAN 一句话目标是"本地优先、零硬依赖、协议兼容的 AI 运行时"[1]。这三者不是同义改写，而是三个不同产品：第一个像 PyPI 上的小工具包，第二个像聊天机器人框架，第三个像 Agent 运行时（对标 LangGraph/CrewAI 那一类）。`docs/SUMMARY.md` 更停留在 v2.4.0 时代，写"总计：57 个测试用例""剩余问题主要是 UI 美观度和代码风格"[3]——与 1.12.0 的 479 passed 完全不是一个坐标系。

定位漂移的实际代价不是"看起来乱"，而是**错误的使用者进来**：被"通用 AI 对话框架"吸引的人会期待开箱即用的多 provider 聊天，拿到的是默认全关、旧 AICore 行为不变的骨架；被"AI 运行时"吸引的人会期待生产级编排与协议，遇到的是 L2 最小实现、graph 需同定义恢复、OpenAI 只做形状。建议定一个主定位（我建议保留"本地优先、零硬依赖的 AI 运行时骨架"，把"文本质量路由"降为旗舰特性、把"对话框架"降为兼容层），并在 README 首屏用三行写清"它是什么 / 它不是什么 / 谁不该用"。

### 版本号与"2.0"：未发生的大版本被提前写进标题

PLAN 顶部状态明确"P0–P8 已完成（1.2.0–1.11.0）；P9 第一批已完成（1.12.0）；P9 剩余＝六篇 guide、API reference、性能基线、extras 组合验收、2.0.0"，并写明"因此不发 2.0.0，先发 1.12.0"；pyproject `version=1.12.0`；而 README 小标题写"2.0 框架（P0 – P8 + 插件发现已落地）"[1]。判定为**不符**：README 把路线图目标当成已发布事实。更稳妥的写法是"1.12.0（通往 2.0 的 P9 第一批）"，并把 2.0 的 Definition of Done 直接链到 PLAN §22。

### 仓库地址四写四样

页面标题 `siwpan / peasy-ai`、HTTPS 克隆 `siwpan/peasy-ai.git`、SSH `siwpan98`、README 正文 `https://gitee.com/siwpan/peasy-ai`、PLAN「落地点」`Gitee siwpan98/peasy-ai`[1]。Gitee 通常以账号路径重定向兼容，所以功能上大概率能克隆，但**tag 的 release 附件、badge、PyPI `Project-URL`、issues 链接会指向不同仓**，且外部审计无法判断哪个是 canonical。建议：确认 canonical owner（看 `git remote -v` 与 Gitee 账号设置），全仓 `grep -rn "siwpan/"` 一次性替换，并在 pyproject `[project.urls]` 写唯一 Homepage。`agent.contract.yml` 的 `repo: ai-dacao-peasy` 同理——若它是给外部判定器（ai-dacao）消费的入口契约，保留并加注释说明"消费者为 ai-dacao 判定器"；若是遗留，直接改为 `siwpan98/peasy-ai`，否则自动化判定会把产物记到别的仓名下。

### 127 vs 479：测试数字是文档腐化的最明显证据

CHANGELOG 递增链清晰：1.7.0 328 passed（+43）、1.8.0 350（+22）、1.9.0 419（+69）、1.10.0 448（+29）、1.11.0 466（+18）、1.12.0 479（+13）[1]；而 README「开发」段 `python -m pytest tests -q # 127 passed`、「实测基线」段 `tests/ # 127 项单元测试`，PLAN §1.1 也以"13k 行、零依赖、127 测试全绿"描述**1.1.0 现状**（这一处 PLAN 是对的，它明确标注是 1.1.0）。测试目录实为 27 个 `test_*.py`，含 retrieval_gold / plugins / import_budget / no_abs_paths 等[页面可见]。

判定：CHANGELOG 数字是作者自述、待本地复现；README 两处 127 是**过期事实**，应改为"以 `python -m pytest tests -q` 输出为准，1.12.0 记录值 479（CHANGELOG）"，或直接让 README 不写绝对数、改挂 CI badge + 最近一次 run 链接。更根本的做法：把测试数从文档里删掉，改由 CI 在 tag 时生成 `RELEASE_NOTES.md`。

### 目录结构与依赖口径：两处"看起来像零依赖其实不是"

README 目录树仍是 `easy-ai/ ├── src/easy_ai/ ├── ai/ ├── engine/ ├── trpg/ └── ui/` 的五目录简化版，与顶层 22 个子包（actions/ai/compat/config/data/engine/evaluation/guardrails/interfaces/kernel/knowledge/memory/models/nlu/orchestration/packs/paotuan/plugins/quality/reasoning/telemetry/trpg/ui）严重不符（页面可见）[1]。建议用 `tree -L 2 src/easy_ai` 或脚本生成，禁止手写。

`pyproject.toml` 的 `dependencies=[]` 与 `requirements.txt` 的 `jieba / numpy / openpyxl / scikit-learn`（注释为 2026-11-12「启动验证缺口」补充）构成口径张力[委托方核]。技术上两者并不矛盾——`requirements.txt` 常作 dev/CI 锁定文件，`extras` 才是可选依赖的正确出口；问题在于**"核心零依赖"这条铁律目前是否有自动守门**。PLAN 说用 `tests/no_deps` 守门，但该目录本次未获取（判定"未验证"）。若它不存在或不在默认测试集内，那么任何一次"顺手 import numpy"都会悄悄破坏铁律而 CI 不报警。这是 P0 补证据项：确认 `tests/no_deps` 存在、在默认 collection 内、且用 `--no-deps` 安装的干净 venv 跑 `import easy_ai` + `AICore()`。

### 导入预算：三个数字其实不冲突，但没说清测量条件

README"import easy_ai 191ms → 约 6ms"、PLAN §16.2 验收"`import easy_ai` ≤ 80ms；`AICore()` ≤ 150ms"、test_import_budget.py `BUDGET_MS = 80.0` 且额外断言 `easy_ai.ai.core not in sys.modules`（源码可见）[4]。三者一致：80ms 是 CI 硬门禁、6ms 是作者本机实测、191ms 是改造前。短板是 README 没写测量条件（Python 版本、冷/热缓存、是否 `python -X importtime`、机器），而导入时间对 `.pyc` 缓存极度敏感——冷启动首次 import 与第二次可能差数倍。建议 baseline 记录 `python -V`、是否 `PYTHONDONTWRITEBYTECODE`、三次取中位数，并把 `AICore() ≤ 150ms` 也写成测试（目前只见 import 门禁，未见构造门禁）。

### 命名与发行：peasy-ai 是无奈但正确的选择，风险在混淆不在冲突

README 自述改名原因：PyPI 上 `easy-ai` / `easy_ai` / `easyai` 被占用，`easya1` 被判与 `easyai` 过于相似而拒收；旧仓 `siwpan/easy-ai` 是删仓重建而非改名[委托方核]。外部可确认 PyPI 存在 `Easy-AI 1.0.1.3`（2021，占位性质包）；`peasy-ai` 是否已在 PyPI 注册本次未能验证（PyPI JSON 403）。同时生态中已有同名/近名噪声：p-org/P 的 PeasyAI（P 语言 MCP 工具）、easy-peasy.ai 的 MCP 服务（委托方已检）。

判断：发行名 `peasy-ai` + 导入名 `easy_ai` 的分离本身是合理工程决策（保兼容），但必须在 README 首屏用一行写明"pip install peasy-ai → import easy_ai"，否则是高频支持工单；SEO 上建议在 PyPI 描述、Gitee 简介、README title 三处统一使用"peasy-ai (import easy_ai) — 本地优先的零硬依赖 AI 运行时"，并尽早占住 PyPI 名（哪怕先发占位 1.12.0rc），避免重演 easy-ai 的占用困境。

## 五、评测可复现性专章

本章结论：**该项目的评测"门禁设计"优于大多数同龄个人项目，但"证据链"还没闭环**——有硬断言、有金标、有确定性 seed，缺的是可下载的版本化基线、CI 实跑结果和"数字从哪台机器来"的元数据。

### 479 passed 的可信度：方向可信，数值待复现

递增序列 328→350→419→448→466→479 每季度小步增长（+43/+22/+69/+29/+18/+13），与 1.7.0–1.12.0 每层新增一批 contract test 的节奏吻合，不像一次性灌水；且新增测试恰好落在承重位置（retrieval_gold 对金标、import_budget 对零依赖与惰性导入、no_abs_paths 对可移植性、plugins 对信任闸四分支），这是**测试跟着风险走**的信号，值得肯定[1][13]。但本次未能执行 `pytest`，479 是作者自述；且 README 仍写 127，说明"测试数"没有单一来源。判定：存疑（待本地复现），建议 CI 在每个 tag 上把 `pytest --collect-only` 与 `pytest -q` 的末行写进 release asset。

### 30 题金标：门禁是真的，难度是假的（需要加难）

`test_retrieval_gold.py` 无 skip、起子进程、校验 returncode、解析 JSON、硬断言 `queries==30 / recall@5>=0.9 / mrr@5>=0.8`；`eval/knowledge_gold.jsonl` 每行仅 `{query, expected}`，expected 是单一文档名如 `architecture.md`[11]。PLAN 自述实测"Recall@5 1.0 / MRR@5 1.0 / Top-1 1.0"并主动注明"夹具结论，不外推生产"——这句自我限定非常专业，应在 README 原样保留而不是只留数字。

问题在于：单 expected + 小语料（docs 11 篇）+ query 直接取自文档术语（"Context resolve require 区别"），使 1.0 几乎由构造决定，门禁 0.9/0.8 形同虚设——任何轻微退化都不会触发。改进（P1）：金标扩为 `{id, query, relevant:[...], category, difficulty, should_answer}`，加入 5–8 条"语料中无答案应拒答"负例与 5 条多相关文档题，语料扩到含 `src/**` 文档字符串；门限改为"相对基线下降 >2% 即红灯"而非绝对 0.9。

### 三道门禁与 selfcheck：两套验证体系，覆盖面差了一个数量级

三道评测门禁的具体实现（evaluation 层）未获取，只有 CHANGELOG 1.9.0"评测门禁 + trace 体检"与 PLAN 自述可依[1]。selfcheck.py 则经委托方逐行核对：固定 `random.seed(2026)`，只跑 DiceRoller 四例（3d6+2 / 4d6k3 / 1d20-3 / 非法表达式）、NarrativeEngine 的 prologue→option0 场景跳转与回合/属性变化、以及 `create().learn()/respond()` 记忆往返；不 import tkinter、不调用任何真实模型，**完全不覆盖 12 层内核、质量契约、插件信任闸、护栏、编排、HTTP 服务**。

这意味着 CI 若真的只做"clean clone → 装依赖 → 跑 selfcheck.py"（README 根列表提交说明如此），那么**CI 绿灯对 1.12.0 的主体功能零证明力**，它证明的是"1.0 时代的骰子、场景和记忆还能跑"。这是本次复核中仅次于 server 启动策略的第二大风险，且它是"证据缺失"而非"实现缺陷"，修复成本极低：CI 分两阶段，selfcheck 作 smoke（<5s），随后 `pip install -e '.[dev]' && python -m pytest tests -q` 作 gate；Gitee 流水线或 GitHub Actions 的 run 链接挂进 README badge。ci.yml 三种 URL 均抓取失败、Gitee 流水线页无可见运行结果，故 CI 现状判定"未验证"，请以命令清单第 12 步直接查 commit status。

### 基线数字的外推边界

README「实测基线」引用 `docs/BASELINE_P0/P1/P2/P3`、`BASELINE_RERANK`、`E2E_NEURAL`：语料 7,950→108,647 token、CNN vs 马尔科夫 top-1 43.95%/34.81% → 38.26%/19.00%、重排序 0%/60%/40%[委托方核，原始输出未获取]。这些数字的价值在于**同一脚本、同一语料、前后对比**，而非绝对值；尤其 38.26%/19.00% 显示在新语料上两个模型都掉了点，作者仍照实写出，这是诚实信号。外推边界必须写进 README：单领域中文短文本、固定语料、单次运行、无置信区间；不得据此宣称"优于某某框架"。建议每个 BASELINE 文档附一份 `baseline.json`（含命令、commit、Python/平台、seed、原始指标），随 tag 归档，README 只引用文件不抄数字——这一条同时解决第四章的"127 vs 479"腐化问题。

### 可复现性总评

表2：评测可复现性分项评分（评分为本次复核判断，非基准测试）

| 维度 | 现状 | 判断 |
|---|---|---|
| 确定性 | seed 固定、dropout 修复、manifest 带 dataset/model 哈希 | 好 |
| 门禁硬度 | 金标无 skip、import 80ms 硬断言、no_abs_paths 扫描 | 好 |
| 版本化基线 | 六篇 BASELINE 文档，无机器可读快照绑 tag | 弱 |
| CI 可见性 | 配置未获取、无可见 run 结果、selfcheck 覆盖窄 | 弱 |
| 指标外推声明 | PLAN 自标"夹具结论不外推生产" | 好（需同步到 README） |
| 第三方一键复现 | 无 `make verify` / 无 docker、extras 组合未验收 | 弱 |

## 六、风险登记与改进建议（P0 / P1 / P2）

下面按"补证据"与"补实现"两类分列，每条给出具体文件与验收方式。原则：先用最低成本把"不可信"变成"可证伪"，再谈功能扩展。PLAN §19 风险登记册原文未完整获取，以下为本次复核新增/升级的风险项，建议合并进 PLAN §19。

### P0：发布前必须关闭（1–3 天内可完成）

P0-1（补实现，安全）：`src/easy_ai/interfaces/server.py` 在 `serve_forever()` 绑定前增加启动校验——若解析后的 bind 地址不是回环（`127.0.0.0/8`、`::1`）且 token 为空，则抛 `ConfigError("非回环监听必须配置 server.token 或 PEASY_SERVER_TOKEN")`，退出码非 0；`--allow-insecure` 需显式二次确认。验收：新增 `tests/test_server_boot.py`，参数化 `[("0.0.0.0",""),("127.0.0.1",""),("::","abc")]`，断言前者 `SystemExit != 0` 且后两者正常；手工跑命令清单第 8 步。同时确认 `http_api.App` 对空 token 的语义并在 docstring 写明。

P0-2（补证据，零依赖铁律）：确认 `tests/no_deps/` 是否存在、是否被默认收集；若不存在，新增 `tests/test_core_no_deps.py`，在子进程用 `sys.meta_path` 阻断 `numpy/jieba/sklearn/openpyxl/torch` 导入后执行 `import easy_ai; AICore().respond("你好")`。验收：CI 与本地 `pip install --no-deps .` 的干净 venv 均通过；README 与 requirements.txt 注释统一为"`requirements.txt` 仅用于 dev/CI 锁定，运行时依赖恒为 0"。

P0-3（补证据，测试数与 CI）：README 两处 `127 passed` / `127 项` 改为动态表述并挂 CI badge；CI 改为 clean clone → `pip install -e '.[dev]'` → `python -m pytest tests -q`（selfcheck 降为前置 smoke）。验收：Gitee 流水线或 Actions 有可见 run，commit 1527bf1 之后每个 tag 都有 status；`curl` commit statuses 返回至少一条 success。

P0-4（补证据，编排至多一次）：为 `orchestration/graph.py` 的 intent/done 台账补 kill -9 注入测试：副作用节点写外部文件/计数器，跑到第 N 步 `os.kill(os.getpid(), 9)`，新进程 `graph.resume(thread_id)`，断言外部副作用计数恰好 N（不重放、不丢失）。验收：测试进入默认套件；同时在检查点写入 `graph_fingerprint`，resume 不匹配时 fail loud。

P0-5（补证据，文档单一真相）：一次性统一仓库地址（canonical owner）、`agent.contract.yml` 的 `repo` 字段、README 标题与"2.0 框架"小标题（改为"1.12.0（通往 2.0 的 P9 第一批）"）、目录树（脚本生成）、pyproject `[project.urls]`。验收：`grep -rn "siwpan/\|ai-dacao-peasy\|2.0 框架\|127 passed" --include='*.md' --include='*.yml' --include='*.toml' .` 只剩带注释说明的命中。

### P1：下个小版本（1.13.0）应完成

P1-1（补实现，OpenAI 兼容）：`interfaces/openai_api.py` 补 OpenAI 风格错误体 `{"error":{"message","type":"invalid_request_error","code","param"}}`；实装 `/v1/models` 路由；`/v1/embeddings` 未启用时返回 501 而非静默；对 `n>1`、`logprobs`、`tool_calls`、`stream_options.include_usage` 显式"不支持即 400 + code"，禁止静默忽略。验收：用官方 `openai` SDK 指向本地服务跑一遍 chat（stream 与非 stream）、models、故意传错字段，断言异常类型与 `e.body["error"]["code"]`。

P1-2（补实现，插件来源完整性）：`plugins/discovery.py` 为 `PluginInfo` 增加 `sha256` 与可选 `expected_sha256`；`plugins.allow` 支持 `"name@sha256:..."` 写法，不匹配即拒绝；`--trust` 打印醒目警告并写审计事件。文档明确"仍非沙箱，等同原生代码"。验收：篡改本地插件文件后 `plugin load` 被拒；test_plugins.py 增加 hash 不匹配分支。

P1-3（补实现，护栏强制点）：在 `actions/executor.py` 的工具执行入口强制调用 `guardrails.taint.check_flow(sources, sink_risk)`，默认 deny、需工具显式声明 sink；补元测试扫描所有 builtin 工具是否都经过检查。验收：构造"工具输出含 secret 标签 → 试图调用 net 类工具"的用例，断言被拒并产生 audit 事件。

P1-4（补证据，SSE 续传边界）：`interfaces/http_api.py` 确认解析 `Last-Event-ID` 并传入 `streams.read(from_index=...)`；超出缓冲区 TTL 时返回 `event: resync` 或 416。验收：起服务、断连 1s 重连（应从 index+1 继续）、断连超过 TTL 重连（应收到 resync 而非静默断流）。

P1-5（补证据，质量契约对拍）：新增 `tests/test_quality_parity.py`，对六个方法用同一组输入分别走 `QualityService` 与 `StdioTransport`，断言 `validate_response` 均空、字段值相等、异常类型与 `code` 相等；对 classify 无模型场景断言两边都是 `NoModelError`/`QUALITY_NO_MODEL`。验收：该测试进入默认套件；文档把"逐字段一致"改写为"由 parity 测试保证，超时/取消语义按 transport 不同"。

P1-6（补证据，金标加难与基线快照）：按第五章方案扩金标、加负例；`eval/baselines/v1.12.0.json` 落盘原始指标+环境元数据，门禁改为相对基线回归。验收：`python tools/eval_retrieval.py` 输出含 `baseline_version` 与 `delta`；故意劣化检索器一档，CI 红灯。

P1-7（补证据，extras 组合与导入预算完善）：按 PLAN §16.11 跑干净 venv 的 `[] / [numpy] / [jieba,sklearn] / [all]` 四种组合安装 + `pytest -q`；把 `AICore()` 构造耗时 ≤150ms 也写成测试（与 import ≤80ms 并列），baseline 记录 Python 版本与冷/热缓存。验收：四组合全绿并写入 `docs/EXTRAS_MATRIX.md`。

### P2：2.0.0 之前完成（定位与治理）

P2-1 定位收敛：README 首屏三段式"是什么 / 不是什么 / 谁不该用"，统一为"peasy-ai (import easy_ai) — 本地优先、零硬依赖的 AI 运行时骨架"；"文本质量路由"作为旗舰特性单列一节；"通用 AI 对话框架"降为"兼容层（AICore/create 保持 1.1 行为）"。

P2-2 能力清单机器可读：每个领域包与层暴露 `CAPABILITIES = {"implemented": [...], "known_gaps": [...]}`，PLAN §16.10 的三项缺口（narrative 图导出/存档迁移、trpg 角色卡/模组 schema 校验）与 §16.11 剩余项直接写入对应包；README 表格由 `peasy-ai doctor --capabilities` 生成，杜绝手写漂移。

P2-3 文档分层归档：把 `docs/SUMMARY.md`（v2.4.0 时代、57 测试）移入 `docs/archive/`，或改写为"1.12.0 现状摘要"；PLAN.md 顶部加"本文为路线图，已发布事实以 CHANGELOG + tag 为准"；CHANGELOG 为 v1.7.1 补条目或注明"仅 tag，无独立变更"。

P2-4 协议版本引用：PLAN §18/§21 中 MCP "2026-07-28 无状态"、A2A v1.0.1、OTel GenAI 字段状态均自标"待复核"——在 2.0 前逐条核对官方规范发布日期与版本号并去掉"待复核"，或改为"适配层按配置指定版本，不绑定具体日期版本"。本次复核**未替作者确认**这些版本号。

P2-5 发行与生态：尽快在 PyPI 注册 `peasy-ai`（哪怕占位 rc），`Project-URL` 指向 canonical Gitee 仓；README 加"与 p-org/P 的 PeasyAI、easy-peasy.ai MCP 无关联"一句降低混淆；考虑 `peasy-ai` 与 `easy_ai` 的 `import` 别名说明进 quickstart 第一行。

P2-6 零 Star/Fork 的现实含义：48 次提交、8 tag、0 Star 说明尚无外部使用者与第三方复现，**当前所有"可用"结论都来自作者本机**。建议 1.13.0 起附一个 `examples/quickstart.ipynb` 与 30 秒 `pip install peasy-ai && peasy-ai doctor` 演示，并主动邀请 1–2 位外部开发者按第一章命令清单跑一遍，把他们的输出（而非自己的）贴进 README。

## 七、结论：能不能信、能不能用、值不值得投入

**能不能信**：信代码，不信数字。L0–L8 的契约、注册表、检查点原子写、审批令牌 HMAC+nonce、netguard 解析期拦截、污点矩阵、导入预算门禁、金标硬断言，都是能经受代码审阅的真实现实；不可信的是 README 里的 127、6ms、1.0 这些**没有绑定 commit 与环境**的数字，以及 CI 是否真的在跑主体测试。唯一一条直接"不符"的安全项是 server 无 token 非回环启动，修掉它，"本地优先"的承诺才立得住。

**能不能用**：作为**本地、单进程、默认全关的运行时骨架与质量契约 SDK**，现在就可以用，而且质量契约那套（六方法 + manifest 无状态 + 同异常映射）已经可以作为`ai-dacao` 之类外部判定器的稳定接口；作为**生产级多租户 Agent 服务**，现在不能用——缺非回环鉴权拒启、缺跨进程审批防重放、OpenAI 错误语义不完整、插件无来源校验、编排"至多一次"未有注入测试。这个边界应当写进 README，而不是留给用户踩。

**值不值得继续投入**：值得，而且投入产出比很高。原因是这个项目已经付过了最贵的成本——**把 12 层骨架、契约与守门测试先立起来，并且用真实缺陷（dropout 非确定性、无模型输出准确率 0）反向打磨过契约**；剩下的是廉价但高杠杆的收口工作：P0 五项基本是"加一个启动校验 + 改几行文档 + 让 CI 真跑 pytest + 补四个测试文件"，一到三天即可把"不可信"变成"可证伪"。相反，若在 P0 未闭合前就发 2.0.0，2.0 的 Definition of Done 会被同样的文档漂移稀释，第二次收口成本更高。PLAN 里"因此不发 2.0.0，先发 1.12.0"这个决定是对的，建议把同一纪律延续到 2.0：§22 清单里任何一项只有作者自述、没有 CI run 或可下载基线，就不打 2.0.0 tag。

## 八、附录 A：证据来源清单

### Gitee 页面（均经 web_fetch 取得原文或目录清单）

- 仓库首屏与 PLAN.md：`https://gitee.com/siwpan98/peasy-ai/blob/master/PLAN.md`（首次取得全文，二次抓取仅返回首屏）；`https://gitee.com/siwpan98/peasy-ai`（页面标题 siwpan / peasy-ai、tag 列表、文件清单）
- 质量契约：`https://gitee.com/siwpan98/peasy-ai/blob/master/src/easy_ai/quality/contract.py`、`.../facade.py`、`.../bridge.py`、`.../manifest.py`（`tokenizer.py` 未获取）
- 插件：`https://gitee.com/siwpan98/peasy-ai/tree/master/src/easy_ai/plugins`、`.../blob/master/src/easy_ai/plugins/discovery.py`、`.../blob/master/docs/PLUGINS.md`
- 编排：`https://gitee.com/siwpan98/peasy-ai/tree/master/src/easy_ai/orchestration`、`.../blob/master/src/easy_ai/orchestration/runtime.py`、`.../checkpoint.py`（`graph.py` 未获取）
- 护栏：`https://gitee.com/siwpan98/peasy-ai/tree/master/src/easy_ai/guardrails`、`.../blob/master/src/easy_ai/guardrails/taint.py`（input/output/policy/audit 未获取）
- 行动层：`https://gitee.com/siwpan98/peasy-ai/tree/master/src/easy_ai/actions`、`.../blob/master/src/easy_ai/actions/approval.py`、`.../netguard.py`
- 接口层：`https://gitee.com/siwpan98/peasy-ai/tree/master/src/easy_ai/interfaces`、`.../blob/master/src/easy_ai/interfaces/server.py`、`.../streams.py`、`.../openai_api.py`（`http_api.py` 未获取）
- 测试与金标：`.../blob/master/tests/test_import_budget.py`、`.../test_retrieval_gold.py`、`.../test_plugins.py`、`.../test_no_abs_paths.py`、`.../blob/master/eval/knowledge_gold.jsonl`、`https://gitee.com/siwpan98/peasy-ai/tree/master/eval`
- 文档与元数据：`.../blob/master/docs/ARCHITECTURE.md`、`.../docs/CONTRACT-quality.md`、`.../docs/SUMMARY.md`、`.../blob/master/CHANGELOG.md`
- 抓取失败（如实记录，未据此推断内容）：`.../blob/master/.github/workflows/ci.yml`（原路径、`?ref=master`、`?view=blob` 三种形态均失败）、`.../blob/master/PLAN.md` 二次带章节抽取、PyPI JSON、Gitee OpenAPI

### 外部交叉验证

- PyPI 存在 `Easy-AI 1.0.1.3`（2021 年发布，占位性质包），与 `peasy-ai` 非同一项目；`peasy-ai` 本身是否占用**未能验证**（本环境 pypi.org JSON 403）。
- 生态近名项目：p-org/P 的 PeasyAI（P 语言 MCP 工具）、easy-peasy.ai 的 MCP 服务，均与本项目无关联（委托方已检，本报告未二次抓取）。
- MCP "2026-07-28 无状态规范"、A2A v1.0.1、OTel GenAI 字段状态：PLAN §1.6/§18/§21 自标"待复核"，本次**未确认**，不构成本报告结论依据。

### 委托方已核、本报告直接引用的源码事实

`selfcheck.py`（三项覆盖、seed 2026、不 import tkinter、不碰模型）、`src/easy_ai/__init__.py`（`__all__` 11 项、`_LAZY` 9 符号 + Runtime、`__getattr__` + importlib）、`pyproject.toml`（name/version/dependencies/extras/scripts）、`requirements.txt` 四项、`agent.contract.yml`（repo: ai-dacao-peasy）、`schema/quality.contract.json`（六方法、QUALITY_NO_MODEL、train 不劣化才晋升）、README 与 CHANGELOG 各版本数字。

## 九、附录 B：未能验证项清单（供本地复核逐项销账）

1. `pytest tests -q` 实际通过数是否等于 479；`--collect-only` 与 27 个 test 文件是否一致。
2. `tests/no_deps/` 是否存在、是否在默认收集范围；`pip install --no-deps .` 后 `AICore()` 能否工作。
3. `.github/workflows/ci.yml` 内容、Gitee 流水线/Jenkins 是否有成功 run；commit 1527bf1 的 status API 返回。
4. `peasy-ai doctor` 实际输出与退出码；`serve --host 0.0.0.0` 无 token 时是否真的启动（P0-1 的确认步骤）。
5. `orchestration/graph.py` 的 intent/done 写入顺序、是否有幂等键、kill -9 后是否重放副作用。
6. `guardrails/{input,output,policy,audit}.py` 的策略 DSL 语法、PII 脱敏覆盖范围、审计链是否防篡改（hash chain？）。
7. `actions/sandbox.py` / `executor.py` 的沙箱边界（子进程？资源限制？仅路径白名单？）；`args_digest` 的规范化规则。
8. `interfaces/http_api.py` 是否解析 `Last-Event-ID`；`/v1/models`、`/v1/embeddings` 是否真正注册路由；WebSocket 实现状态。
9. `quality/bridge.py` 的子进程生命周期（崩溃后是否自动重启、重启后模型是否重载、in-flight 请求如何失败）、`quality/tokenizer.py` 的 jieba 可选逻辑。
10. `evaluation` 层三道门禁的具体阈值与失败动作；`docs/BASELINE_*` 六篇的原始输出与可复现命令。
11. PLAN §16.2 / §17.3 / §17.4 / §19 / §22 完整原文表格（性能预算细项、回归门规则、风险登记册、2.0 DoD）。
12. `numpy/jieba/sklearn/all` 四种 extras 在干净 venv 的安装与测试组合结果。
13. PyPI `peasy-ai` 名称占用状态、`pip install peasy-ai` 是否可解析到本仓发行版。
14. MCP / A2A / OTel GenAI 规范版本号的官方确认。
15. `type hint Any` 在 `__init__.py` 中的来源（是否 `from typing import Any` 惰性导入或字符串注解）、`from easy_ai import *` 对 11 个 `__all__` 符号是否全部触发 `_LAZY` 且无循环导入。

以上任一项在本地跑通后，建议把输出贴回对应章节并把审计证据表判定从"未验证/存疑"升级为"成立（本地复现，环境：…）"——这份报告的最终形态应当是被本地结果覆盖，而不是被长期引用。

## 引用来源

[1] https://gitee.com/siwpan98/peasy-ai/blob/master/PLAN.md
> \*\*状态\*\*：P0 – P8 已完成（1.2.0 – 1.11.0）；P9 第一批（插件发现/信任/示例/指南）已完成（1.12.0）；P9 剩余：六篇 guide、API reference、性能基线、extras 组合验收、2.0.0

[2] https://gitee.com/siwpan98/peasy-ai/blob/master/src/easy_ai/quality/facade.py
> raise NoModelError(f"没有可用模型：{self.model_dir}（先跑 quality train 或指定 model_dir）", details={"model_dir": str(self.model_dir)})

[3] https://gitee.com/siwpan98/peasy-ai/blob/master/docs/ARCHITECTURE.md
> 依赖方向只向下。跨层调用通过 Context 的注册表与事件总线，不 import 具体实现。

[4] https://gitee.com/siwpan98/peasy-ai/blob/master/src/easy_ai/quality/contract.py
> "classify": MethodSpec( params=("text",), optional=("model",), result=("label", "confidence", "model_version"), summary="单句质量分类（热路径；无模型时报 QUALITY_NO_MODEL）",

[5] https://gitee.com/siwpan98/peasy-ai/blob/master/src/easy_ai/quality/bridge.py
> _CODE_MAP = { "QUALITY_NO_MODEL": NoModelError, "QUALITY_TOKENIZER": QualityError, "QUALITY_ERROR": QualityError, "FEATURE_DISABLED": FeatureDisabled, }

[6] https://gitee.com/siwpan98/peasy-ai/blob/master/src/easy_ai/plugins/discovery.py
> 发现不等于加载：`discover()` 只读元数据，不 import 任何插件；加载要显式：`load(name)` 才 import；未在 allowlist 且未显式 `trust=True` 的插件一律拒绝

[7] https://gitee.com/siwpan98/peasy-ai/blob/master/docs/PLUGINS.md
> 安全边界（不假装是沙箱）：插件在同进程执行，等同原生代码；没有权限隔离，也不打算做

[8] https://gitee.com/siwpan98/peasy-ai/blob/master/src/easy_ai/actions/approval.py
> if nonce in self._used: raise ApprovalRequired("审批令牌已被使用（重放被拒绝）", details={"reason": "replay"})

[9] https://gitee.com/siwpan98/peasy-ai/blob/master/src/easy_ai/interfaces/server.py
> bind_host = host or str(self.config.get("server.host", "127.0.0.1"))

[10] https://gitee.com/siwpan98/peasy-ai/blob/master/src/easy_ai/orchestration/checkpoint.py
> temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8") os.replace(temp, path)

[11] https://gitee.com/siwpan98/peasy-ai/blob/master/tests/test_retrieval_gold.py
> self.assertEqual(data["queries"], 30) self.assertGreaterEqual(data["recall@5"], 0.9) self.assertGreaterEqual(data["mrr@5"], 0.8)

[12] https://gitee.com/siwpan98/peasy-ai/blob/master/tests/test_no_abs_paths.py
> PATTERNS = ( re.compile(r"[A-Za-z]:\\"), re.compile(r"/g/repos", re.IGNORECASE), re.compile(r"/Users/"), re.compile(r"/home/"), )

[13] https://gitee.com/siwpan98/peasy-ai/blob/master/tests/test_plugins.py
> with self.assertRaises(ContractError): registry.load("x") self.assertIsNotNone(registry.load("x", trust=True))

[14] https://gitee.com/siwpan98/peasy-ai/blob/master/tests/test_import_budget.py
> BUDGET_MS = 80.0 ... self.assertEqual(loaded_text, "0", "包根不应在 import 时加载 easy_ai.ai.core")

[15] https://gitee.com/siwpan98/peasy-ai/blob/master/src/easy_ai/interfaces/streams.py
> 这里把生成放到独立线程，事件按序号进缓冲；连接只是缓冲区的读者，断开不影响生成，重连带上 `Last-Event-ID` 就能从下一条继续。

[16] https://gitee.com/siwpan98/peasy-ai/blob/master/src/easy_ai/interfaces/openai_api.py
> OpenAI 兼容映射：`/v1/chat/completions`、`/v1/models`、`/v1/embeddings`。只做「协议形状」的翻译，不做语义加工

[17] https://gitee.com/siwpan98/peasy-ai/blob/master/src/easy_ai/guardrails/taint.py
> SINK_BLOCK: Dict[str, Set[str]] = { 'untrusted': {'exec', 'pay'}, 'injection': {'exec', 'net', 'pay'}, 'secret': {'net', 'exec', 'pay'}, 'pii': {'net', 'pay'}, }

[18] https://gitee.com/siwpan98/peasy-ai/blob/master/src/easy_ai/actions/netguard.py
> DNS 解析与真正连接之间存在 TOCTOU 窗口，攻击者可用 DNS rebinding 绕过「解析后检查」。

[19] https://gitee.com/siwpan98/peasy-ai/blob/master/src/easy_ai/orchestration/runtime.py
> 该运行记录由调用方直接构造的图产生，无法仅凭 thread_id 恢复；请用相同图定义调用 graph.resume(thread_id)

[20] https://gitee.com/siwpan98/peasy-ai/blob/master/src/easy_ai/quality/manifest.py
> 一旦它返回 pickle 或 tokenizer 实例，跨进程就又不成立了。所以这里只有：版本号、标签集、数据集哈希、tokenizer spec、指标与时间戳。

[21] https://gitee.com/siwpan98/peasy-ai/blob/master/docs/CONTRACT-quality.md
> 这条不变量抓出过一个真实缺陷：`ai/neural.py` 的 `forward()` 早期**无条件**启用 dropout（0.1），导致同一输入两次推理结果不同（0.565 vs 0.516）。

[22] https://gitee.com/siwpan98/peasy-ai/blob/master/CHANGELOG.md
> \*\*CLI 骨架\*\*：`doctor` / `init` / `config show\|validate\|explain\|migrate` 可用；`run` / `agent` / `serve` / … / `quality` 注册为桩，退出码 2

[23] https://gitee.com/siwpan98/peasy-ai/blob/master/eval/knowledge_gold.jsonl
> {"query":"注册表 名称到工厂 优先级","expected":"architecture.md"}

[24] https://gitee.com/siwpan98/peasy-ai/blob/master/docs/SUMMARY.md
> 总计：57 个测试用例 ... 剩余问题主要是 UI 美观度和代码风格，不影响功能正确性。

[25] https://gitee.com/siwpan98/peasy-ai/tree/master/src/easy_ai/plugins
> __init__.py / discovery.py — feat: 1.12.0（P9 第一批：插件发现 + 信任闸 + 示例 + 指南）

[26] https://gitee.com/siwpan98/peasy-ai/tree/master/src/easy_ai/interfaces
> __init__.py / cli.py / http_api.py / openai_api.py / server.py / streams.py / web.py — feat: 1.10.0（P7 接口层：HTTP + OpenAI 兼容 + SSE 续传 + 调试面板）
