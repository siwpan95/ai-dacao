#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""``paixu-textgen`` 命令行：内容库驱动的随机文案生成。

沿用 ``paixu`` 的机器友好约定（clig.dev）：数据走 stdout、人类消息走 stderr、
结构化输出显式启用、退出码 0/1/2。

一条完整的链路：

    paixu                       # input/*.txt -> output/*.txt（剥编号、拼音序、去重）
    paixu-textgen -n 5          # output/*.txt 自动并入词库，再渲染 5 条

**脚本第一，AI 只做降级**：默认路径不导入 ``paixu.textgen.llm``，也不联网；
``--polish`` 是可选增强层，AI 不可用时**退回脚本输出并提示**，不阻断、不改退出码。
只有显式 ``--polish-strict`` 才允许 AI 的缺席变成失败。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import List, Optional, Sequence

from .. import __version__
from ..cli import _force_utf8_stdio
from .archive import (
    ARCHIVE_DIR,
    append_items,
    maintain as maintain_archive,
    summarize as summarize_archive,
    summarize_maintenance,
)
from .ban import BanList, audit_pack
from .cycle import run_cycles, summarize as summarize_cycles
from .dataset import (
    build_record,
    group_split,
    infer_label,
    match_human,
    parse_ratios,
    stratified_split,
    summarize as summarize_dataset,
    summarize_contrast,
    write_dataset,
)
from .eval import evaluate as evaluate_contrast, summarize as summarize_contrast_eval
from .fingerprint import (
    DEFAULT_DIR as DEFAULT_FINGERPRINT_DIR,
    build as build_fingerprint,
    distance as fingerprint_distance,
    list_fingerprints,
    read_corpus,
    load as load_fingerprint,
    measure as measure_fingerprint,
    save as save_fingerprint,
)
from .grindwatch import grind_incremental, summarize as summarize_grind
from .rerank import build_scorer, rerank_items, summarize as summarize_rerank
from .seed import DEFAULT_SLOT as DEFAULT_SEED_SLOT, collect_file_sentences, import_seeds, summarize as summarize_seeds
from .selection import select as select_by_fingerprint, summarize as summarize_selection
from .style import DEFAULT_PROFILE as DEFAULT_STYLE_PROFILE, compare as compare_style, summarize as summarize_style
from .train import (
    absorb_labels,
    predict_texts,
    read_texts,
    summarize_absorb,
    summarize_card,
    train_linear_model,
    train_model,
    train_textcnn_model,
    uncertainty_rows,
)
from .write_assets import scan_write, summarize as summarize_write, write_assets
from .loader import BUILTIN_CONTENT_DIR, load_content
from .renderer import Renderer, RenderError
from .report import (
    arm_summary,
    build_snapshot,
    diff_snapshot,
    diversity,
    format_ab,
    format_diff,
    space_size,
)
from .review import (
    DEFAULT_WEIGHTS_PATH,
    apply_overrides,
    build_overrides,
    build_review,
    fold_verdicts,
    format_summary,
    load_weights,
    merge_stats,
    parse_review,
    review_status,
    unreviewed_items,
    summarize_status,
    write_ledger,
    DEFAULT_LEDGER,
    save_weights,
)
from .validator import ContentError, validate
from .watch import watch_loop

# 这几个常量刻意与 llm.py 各写一份：命令行解析不该为了默认值把 AI 模块拉进来。
# 两边一致性由 tests/test_textgen_llm.py::test_cli_constants_match_llm 守着。
POLISH_BACKENDS = ("auto", "ollama_generator", "easy_ai", "ollama")
POLISH_DEFAULT_MODEL = "qwen2.5:7b"
POLISH_DEFAULT_HOST = "http://localhost:11434"

FORMATS = ("text", "json", "ndjson")
DEFAULT_CONTENT_DIR = Path("content")
DEFAULT_OUTPUT_DIR = Path("output")  # 与 paixu 交互模式的工作区约定一致


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="paixu-textgen",
        description=(
            "按内容库生成随机文案：模板 + 词库 + 加权抽样。\n"
            "词库有两个来源：content/ 下的 YAML/JSON 内容包，以及 paixu 的 output/ 文本词表\n"
            "（一个 .txt = 一个槽位，一行 = 一个词条，行首编号 = 权重）。"
        ),
        epilog=(
            "示例:\n"
            "  paixu-textgen -n 5 --seed 42          # 可复现的 5 条\n"
            "  paixu-textgen --tag meme              # 只用带 meme 标签的模板\n"
            "  paixu-textgen --list                  # 看词库/模板/tag 概览\n"
            "  paixu-textgen --preview               # 每个模板出一条样句\n"
            "  paixu-textgen --validate              # 只校验内容包，不生成\n"
            "  paixu-textgen --watch --grind ../write/廓者未名夜 # 素材变了自动粉碎并重渲染\n"
            "  paixu-textgen --archive-maintain      # 成品库月归档（默认只演练）\n"
            "  paixu-textgen --export-dataset data/ds # 导出训练集（jsonl + tsv 三件套）\n"
            "  paixu-textgen --seed-from ../write/廓者未名夜 # 句子级种子导入（6–40 字）\n"
            "  paixu-textgen --export-dataset data/c --human-from ../write/廓者未名夜 # 人机对比集\n"
            "\n"
            "Exit status:\n"
            "  0  成功\n"
            "  1  内容包不合法 / 渲染失败\n"
            "  2  用法错误（参数非法、指定的目录不存在）"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("-n", "--count", type=int, default=5, metavar="N", help="生成条数（默认: 5）")
    parser.add_argument(
        "--tag",
        action="append",
        default=None,
        metavar="TAG",
        help="只使用带该标签的模板；可重复，命中任一即可",
    )
    parser.add_argument("--seed", type=int, default=None, help="随机种子，便于复现")
    parser.add_argument(
        "--content",
        action="append",
        default=None,
        metavar="DIR",
        help="内容包目录（可重复）；默认用 ./content（存在时）",
    )
    parser.add_argument(
        "--no-builtin",
        action="store_true",
        help=f"不加载内置包（{BUILTIN_CONTENT_DIR.name}/base）",
    )
    parser.add_argument(
        "--output-dir",
        action="append",
        default=None,
        metavar="DIR",
        help="paixu 的输出目录，作为文本词库并入（可重复）；默认用 ./output（存在时）",
    )
    parser.add_argument("--no-output", action="store_true", help="不读 paixu 的 output/ 词表")
    parser.add_argument("--unique", action="store_true", help="批量去重（组合空间不足时少给）")
    parser.add_argument(
        "--ban",
        action="append",
        default=None,
        metavar="PATH",
        help="禁词表文件或目录（可重复，一行一词）；--validate 直接报错，渲染时丢弃重抽",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="渲染命中禁词即失败（默认丢弃重抽并计数）",
    )
    parser.add_argument(
        "--polish",
        action="store_true",
        help="渲染后再交给本地模型润色；AI 不可用时自动退回脚本输出（不阻断）",
    )
    parser.add_argument(
        "--polish-strict",
        action="store_true",
        help="要求 AI 润色必须成功（隐含 --polish）；不可用则以退出码 1 失败",
    )
    parser.add_argument(
        "--polish-backend",
        choices=POLISH_BACKENDS,
        default="auto",
        help="润色后端（默认: auto，按 ollama_generator → easy_ai → 原生 HTTP 探测）",
    )
    parser.add_argument(
        "--polish-model", default=POLISH_DEFAULT_MODEL, help=f"模型名（默认: {POLISH_DEFAULT_MODEL}）"
    )
    parser.add_argument(
        "--polish-host", default=POLISH_DEFAULT_HOST, help=f"Ollama 地址（默认: {POLISH_DEFAULT_HOST}）"
    )
    parser.add_argument("--polish-temperature", type=float, default=0.7, help="采样温度（默认: 0.7）")
    parser.add_argument("--polish-prompt", default="polish", metavar="NAME", help="用内容包里的哪条提示词（默认: polish）")
    parser.add_argument(
        "--polish-max-chars",
        type=int,
        default=80,
        metavar="N",
        help="润色后长度上限（默认: 80，会填进提示词的 {max_chars}）",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="输出模板/词条的观测与期望分布（text 写入 stderr，json 进 payload）",
    )
    parser.add_argument(
        "--with",
        dest="entry_tags",
        action="append",
        default=None,
        metavar="TAG",
        help="只允许带该标签的词条参与抽样（可重复，命中任一）；不影响修饰器",
    )
    parser.add_argument("--format", choices=FORMATS, default="text", help="输出格式（默认: text）")
    parser.add_argument(
        "--locale",
        default=None,
        metavar="LOCALE",
        help="只加载该语言的包（如 zh-CN）；文本词库不受影响",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="监听 content/ 与 output/，文件变动即重载重渲染（Ctrl+C 退出）",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.5,
        metavar="SEC",
        help="--watch 的轮询间隔（默认: 0.5）",
    )
    parser.add_argument(
        "--grind",
        action="append",
        default=None,
        metavar="PATH",
        help="把文件/目录的正文切碎写入 --feed 库存（可重复；只切不生成）",
    )
    parser.add_argument(
        "--cycle",
        type=int,
        metavar="N",
        help="自动循环 N 圈：生成 → 切碎 → 回灌 → 再生成（脚本自动机原始版）",
    )
    parser.add_argument(
        "--grind-limit",
        type=int,
        default=500,
        metavar="N",
        help="--grind 每次最多写入多少条新片段（默认: 500）",
    )
    parser.add_argument(
        "--feed",
        default="output/auto",
        metavar="DIR",
        help="碎片落盘目录（默认: output/auto），同时作为下一圈的词表来源",
    )
    parser.add_argument(
        "--feed-slot",
        default="碎片",
        metavar="NAME",
        help="碎片写入的槽位名（默认: 碎片）；模板里要有 {碎片} 才会被用到",
    )
    parser.add_argument(
        "--target",
        type=int,
        default=0,
        metavar="N",
        help="库存达到 N 条就停（压力开关的关闭侧，默认: 0 表示不看库存）",
    )
    parser.add_argument(
        "--saturation-threshold",
        type=int,
        default=2,
        metavar="N",
        help="净新增低于 N 条视为枯竭（默认: 2）",
    )
    parser.add_argument(
        "--saturation-window",
        type=int,
        default=2,
        metavar="K",
        help="连续 K 圈枯竭才停（默认: 2）",
    )
    parser.add_argument(
        "--no-saturation",
        dest="saturation",
        action="store_false",
        help="关闭饱和停止（只在 --cycle 下有效；关掉后只靠 --cycle/--target 停）",
    )
    parser.add_argument(
        "--archive",
        nargs="?",
        const=ARCHIVE_DIR,
        default=None,
        metavar="DIR",
        help=f"把成品追加进成品库 jsonl（默认目录: {ARCHIVE_DIR}）",
    )
    parser.add_argument(
        "--archive-maintain",
        nargs="?",
        const=ARCHIVE_DIR,
        default=None,
        metavar="DIR",
        help=f"整理成品库：把到期日档压成月包 gzip，校验通过才删原件（默认目录: {ARCHIVE_DIR}）",
    )
    parser.add_argument(
        "--older-than",
        type=int,
        default=30,
        metavar="DAYS",
        help="--archive-maintain 只处理 N 天前的日档（默认: 30；今天的不动）",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="--archive-maintain 真正执行压缩与删除；不加只演练、不改任何文件",
    )
    parser.add_argument(
        "--rebuild-grind",
        action="store_true",
        help="--watch --grind 时忽略状态表，全量重切一次（库存去重仍生效）",
    )
    parser.add_argument(
        "--export-dataset",
        metavar="DIR",
        help="把本次生成导出为训练集目录：dataset.jsonl + train/dev/test.txt + class.txt",
    )
    parser.add_argument(
        "--dataset-format",
        choices=("jsonl", "tsv", "both"),
        default=None,
        help="--export-dataset 的产出格式（默认: both；tsv 供 Chinese-Text-Classification-Pytorch 直接训练）",
    )
    parser.add_argument(
        "--dataset-split",
        default=None,
        metavar="R,R,R",
        help="--export-dataset 的切分比例（默认: 0.8,0.1,0.1，按标签分层）",
    )
    parser.add_argument(
        "--fingerprint-build",
        metavar="NAME",
        help="从语料建风格指纹（只存统计量，不存原文）",
    )
    parser.add_argument(
        "--fingerprint-from",
        action="append",
        default=None,
        metavar="PATH",
        help="--fingerprint-build 的语料目录/文件（可重复）",
    )
    parser.add_argument(
        "--select-style",
        metavar="PATH",
        help="按指纹从候选里选子集（句长直方图配额），使整组分布靠近目标",
    )
    parser.add_argument(
        "--select-out",
        metavar="FILE",
        default=None,
        help="--select-style 的输出 jsonl（默认 stdout）",
    )
    parser.add_argument(
        "--fingerprint-list",
        action="store_true",
        help="列出指纹库",
    )
    parser.add_argument(
        "--fingerprint-compare",
        metavar="PATH",
        help="把一段语料与某个指纹比距离",
    )
    parser.add_argument(
        "--fingerprint",
        metavar="ID_OR_FILE",
        default=None,
        help="--fingerprint-compare 的目标指纹（id 或 yaml 路径）",
    )
    parser.add_argument(
        "--fingerprint-dir",
        metavar="DIR",
        default=None,
        help="指纹库目录（默认: output/fingerprints）",
    )
    parser.add_argument(
        "--train",
        metavar="DIR",
        help="在导出的数据集上训练判别器（peasy-ai MLP），存模型 + 模型卡",
    )
    parser.add_argument(
        "--model-out",
        metavar="PATH",
        default=None,
        help="--train 的模型输出路径（权重写同目录 <stem>_weights.json）",
    )
    parser.add_argument(
        "--train-backend",
        choices=("mlp", "linear", "textcnn"),
        default="mlp",
        help="--train 的模型后端（默认: mlp；linear 零依赖）",
    )
    parser.add_argument(
        "--promote",
        action="store_true",
        help="--train 时按 CV 晋级：不高于 latest 就保留候选，不覆盖",
    )
    parser.add_argument(
        "--train-epochs",
        type=int,
        default=60,
        metavar="N",
        help="--train 的训练轮数（默认: 60）",
    )
    parser.add_argument(
        "--model",
        metavar="PATH",
        default=None,
        help="--predict / --select 使用的模型路径",
    )
    parser.add_argument(
        "--predict",
        metavar="PATH",
        help="用模型给文本打标签（目录 / .jsonl / .txt），输出 jsonl",
    )
    parser.add_argument(
        "--absorb",
        metavar="DIR",
        help="把人工审过的 text/label jsonl 并回数据集（只追加 train）",
    )
    parser.add_argument(
        "--labels",
        metavar="FILE",
        default=None,
        help="--absorb 的标签文件（jsonl：text + label）",
    )
    parser.add_argument(
        "--select",
        metavar="PATH",
        help="主动挑选：按边际不确定性挑最该人审的样本，输出 jsonl",
    )
    parser.add_argument(
        "--predict-out",
        metavar="FILE",
        default=None,
        help="--predict / --select 的输出文件（默认打到 stdout）",
    )
    parser.add_argument(
        "--select-n",
        type=int,
        default=50,
        metavar="N",
        help="--select 挑多少条（默认: 50）",
    )
    parser.add_argument(
        "--rerank",
        choices=("markov", "fingerprint"),
        default=None,
        help="用 peasy-ai 的 n-gram 语言模型给候选打分，留下最像目标语料的 N 条（不替代 LLM 改写）",
    )
    parser.add_argument(
        "--rerank-corpus",
        action="append",
        default=None,
        metavar="PATH",
        help="--rerank 的目标语料（可重复）；打分模型只在它上面训练",
    )
    parser.add_argument(
        "--rerank-k",
        type=int,
        default=3,
        metavar="N",
        help="--rerank 时每条位子生成几倍候选（默认: 3）",
    )
    parser.add_argument(
        "--rerank-order",
        type=int,
        default=3,
        metavar="N",
        help="--rerank 的 n-gram 阶数（默认: 3）",
    )
    parser.add_argument(
        "--write-scan",
        metavar="ROOT",
        help="扫描 write 三类资产（模板包 / 零件库 / 润色包），报数量与缺口，不生成",
    )
    parser.add_argument(
        "--write-out",
        metavar="DIR",
        default=None,
        help="--write-scan 的产物目录：parts.jsonl + style-profile.yaml + manifest.json",
    )
    parser.add_argument(
        "--style-check",
        metavar="DIR",
        help="按 write 文风卡自检对比集：逐条约束满足率（句长/逗号/破折号），不生成",
    )
    parser.add_argument(
        "--style-calibrate",
        action="store_true",
        help="--style-check 时按 human 样本校准阈值（文风卡 §1.6.1 的做法）",
    )
    parser.add_argument(
        "--style-profile",
        default=None,
        metavar="FILE",
        help="--style-check 用的文风 profile YAML（默认内置 write-v1）",
    )
    parser.add_argument(
        "--eval-contrast",
        metavar="DIR",
        help="对导出的对比集做内置自检（字符 2-gram 逻辑回归，纯标准库），不生成文案",
    )
    parser.add_argument(
        "--eval-folds",
        type=int,
        default=5,
        metavar="K",
        help="--eval-contrast 的分组折数（默认: 5）",
    )
    parser.add_argument(
        "--eval-epochs",
        type=int,
        default=30,
        metavar="N",
        help="--eval-contrast 的训练轮数（默认: 30）",
    )
    parser.add_argument(
        "--human-from",
        action="append",
        default=None,
        metavar="PATH",
        help="对比导出：从 write 正文取人写句子，与生成样本按长度 1:1 配对（标注 human/machine）",
    )
    parser.add_argument(
        "--label",
        default=None,
        metavar="NAME",
        help="--export-dataset 时给所有样本一个常量标签（默认按模板 ID 分组，如 tpl.workplace.001 → workplace）",
    )
    parser.add_argument(
        "--seed-from",
        action="append",
        default=None,
        metavar="PATH",
        help="从正文/设定目录导入**句子级**种子到词库（可重复；与 --grind 的碎片不同）",
    )
    parser.add_argument(
        "--seed-slot",
        default=DEFAULT_SEED_SLOT,
        metavar="NAME",
        help=f"种子写入的槽位名（默认: {DEFAULT_SEED_SLOT}）；模板里要有 {{种子}} 才会用到",
    )
    parser.add_argument(
        "--seed-limit",
        type=int,
        default=500,
        metavar="N",
        help="--seed-from 每次最多新增多少句（默认: 500）",
    )
    parser.add_argument(
        "--review",
        metavar="FILE",
        help="渲染后写出评审文件（人标 [+]/[-] 后再用 --apply 折算权重）",
    )
    parser.add_argument(
        "--apply",
        metavar="FILE",
        help="读取评审文件，把 +/- 折算成权重写入覆盖表（累计，不覆盖历史）",
    )
    parser.add_argument(
        "--ledger",
        metavar="FILE",
        default=None,
        help=f"评审台账路径（默认: {DEFAULT_LEDGER}）",
    )
    parser.add_argument(
        "--pipeline",
        metavar="DIR",
        help="闭环编排：对账 → 挑未评审里最不确定的 N 条 → 写评审队列（不覆盖模型）",
    )
    parser.add_argument(
        "--review-out",
        metavar="FILE",
        default=None,
        help="--pipeline 的评审队列输出（默认: output/reviews/queue.jsonl）",
    )
    parser.add_argument(
        "--review-status",
        metavar="DIR",
        help="成品库 vs 评审台账对账：已评审 / 未评审",
    )
    parser.add_argument(
        "--weights",
        metavar="FILE",
        default=DEFAULT_WEIGHTS_PATH,
        help=f"权重覆盖表路径（默认: {DEFAULT_WEIGHTS_PATH}）",
    )
    parser.add_argument(
        "--snapshot",
        metavar="FILE",
        help="把当前内容导出为快照（供 --diff 对比用）",
    )
    parser.add_argument(
        "--diff",
        metavar="FILE",
        help="与快照对比：新增/删除/权重变化 + 组合空间变化",
    )
    parser.add_argument(
        "--ab",
        action="append",
        default=None,
        metavar="NAME=DIR",
        help="A/B 对照：每套内容各渲染 -n 条后比较分布（可重复，如 A=content/a）",
    )
    parser.add_argument(
        "--list", action="store_true", help="列出加载到的内容与统计后退出"
    )
    parser.add_argument("--preview", action="store_true", help="每个模板输出一条样句后退出")
    parser.add_argument("--validate", action="store_true", help="只校验内容包后退出")
    parser.add_argument("-q", "--quiet", action="store_true", help="抑制非错误提示")
    parser.add_argument("-v", "--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _info(quiet: bool, message: str) -> None:
    if not quiet:
        print(message, file=sys.stderr)


def _error(message: str) -> None:
    print(message, file=sys.stderr)


def _resolve_dirs(
    explicit: Optional[List[str]],
    default: Path,
    *,
    flag: str,
) -> List[Path]:
    """显式指定的目录必须存在；默认目录不存在时静默跳过。"""
    if explicit:
        paths = []
        for item in explicit:
            path = Path(item).expanduser()
            if not path.is_dir():
                raise FileNotFoundError(f"{flag} 指向的目录不存在: {path}")
            paths.append(path)
        return paths
    if default.is_dir():
        return [default]
    return []


def _emit_list(pack, quiet: bool) -> None:
    stats = pack.stats()
    print(f"包: {stats['id']}  locale={stats['locale']}  指纹={pack.fingerprint()}")
    print(f"模板: {stats['templates']} 个  修饰器: {stats['modifiers']} 个")
    print("槽位:")
    for name, count in stats["slots"].items():
        print(f"  {name}: {count} 条")
    if stats["references"]:
        print("词条引用:")
        for name, refs in stats["references"].items():
            print(f"  {name} → {'、'.join(refs)}")
    if stats["tags"]:
        print(f"模板标签: {'、'.join(stats['tags'])}")
    if stats["entry_tags"]:
        print(f"词条标签: {'、'.join(stats['entry_tags'])}")
    if stats["deduped"]:
        print(f"合并去重: 吃掉 {stats['deduped']} 条重复词条")
    _info(quiet, f"来源文件: {len(pack.sources)} 个")


def _distribution(renderer: Renderer, pack, items=None) -> dict:
    """观测 vs 期望。期望 = 抽取次数 × 权重 / 该池的平均权重和。

    只给数字，不做显著性检验：卡方要求「每格期望频数 ≥ 5、总样本 ≥ 30」，
    而 `-n 5` 这种默认规模两个条件都过不了 —— 给个 p 值只会被误读成结论。
    """
    st = renderer.stats
    draws = int(st["draws"])
    template_avg = (st["template_weight_sum"] / draws) if draws else 0.0
    templates = [
        {
            "id": template.id,
            "observed": int(st["templates"].get(template.id, 0)),
            "expected": round(draws * template.weight / template_avg, 2) if template_avg else 0.0,
        }
        for template in pack.templates
    ]

    slots = {}
    for name, slot in pack.slots.items():
        slot_draws = int(st["entry_draws"].get(name, 0))
        if not slot_draws:
            continue
        average = st["entry_weight_sum"][name] / slot_draws
        counts = st["entries"][name]
        slots[name] = {
            "draws": slot_draws,
            "entries": [
                {
                    "text": entry.text,
                    "observed": int(counts.get(entry.text, 0)),
                    "expected": round(slot_draws * entry.weight / average, 2) if average else 0.0,
                }
                for entry in slot.entries
            ],
        }
    return {
        "fingerprint": pack.fingerprint(),
        "draws": draws,
        "dropped": int(st["dropped"]),
        "exclusion_fallbacks": int(st["exclusion_fallbacks"]),
        "space": space_size(pack)["upper_bound"],
        "templates": templates,
        "slots": slots,
        "diversity": diversity(items) if items else None,
    }


def _print_distribution(dist: dict, quiet: bool) -> None:
    lines: List[str] = [f"分布（指纹 {dist['fingerprint']}，抽 {dist['draws']} 次）:"]
    lines.append(f"  组合空间上界: {dist['space']:,}")
    if dist.get("diversity"):
        div = dist["diversity"]
        lines.append(
            f"  多样性: 骨架 {div['skeleton_kinds']} 种 / 去重率 {div['unique_rate']} / "
            f"distinct-2 {div['distinct_2']}；长度 {div['min_chars']}–{div['max_chars']}"
            f"（σ {div['stdev_chars']}）"
        )
    timing = dist.get("timing")
    if timing:
        parts = [f"加载 {timing['load_ms']:.1f}ms", f"渲染 {timing['render_ms']:.1f}ms"]
        if timing.get("polish_ms"):
            parts.append(f"润色 {timing['polish_ms']:.1f}ms")
        lines.append(f"  耗时: {' / '.join(parts)}")
    for item in dist["templates"]:
        lines.append(f"  模板 {item['id']}: 观测 {item['observed']} / 期望 {item['expected']}")
    for name, slot in dist["slots"].items():
        lines.append(f"  槽位 {name}（抽 {slot['draws']} 次）:")
        entries = sorted(slot["entries"], key=lambda e: -e["observed"])
        for entry in entries[:8]:
            if entry["observed"] == 0 and entry["expected"] < 1:
                continue
            lines.append(f"    {entry['text']}: 观测 {entry['observed']} / 期望 {entry['expected']}")
        hidden = len(entries) - 8
        if hidden > 0:
            lines.append(f"    …其余 {hidden} 条省略")
    if dist["dropped"]:
        lines.append(f"  禁词丢弃: {dist['dropped']} 条")
    if dist["exclusion_fallbacks"]:
        lines.append(f"  互斥回退: {dist['exclusion_fallbacks']} 次（候选被 excludes 清空）")
    for line in lines:
        _info(quiet, line)


def _watch_mode(args, content_dirs, output_dirs, banned) -> int:
    """监听内容目录，文件稳定后重载重渲染；失败则保留屏幕上一次的输出。

    带 ``--grind`` 时多一步：素材目录变了先把新素材切碎入库，再重渲染。
    碎片库存由自己写入，所以要从监听的快照里排除 —— 否则「写一次触发一次」自激。
    """
    tags = set(args.tag) if args.tag else None
    entry_tags = set(args.entry_tags) if args.entry_tags else None
    feed_dir = Path(args.feed).expanduser()
    grind_roots = [Path(item).expanduser() for item in (args.grind or [])]
    roots = list(content_dirs) + list(output_dirs) + grind_roots
    if not args.no_builtin:
        roots.append(BUILTIN_CONTENT_DIR)
    if args.ban:
        roots.extend(Path(item).expanduser() for item in args.ban)
    exclude = [feed_dir] if grind_roots else []
    grind_state = {"first": True}

    # 碎片库存要能被渲染读到：loader 只扫目录第一层，feed 在 output/ 下面时
    # 光靠 --output-dir output 是读不到的（--cycle 里也是这么补的）。
    pack_dirs = list(output_dirs)
    if grind_roots and all(feed_dir.resolve() != path.resolve() for path in pack_dirs):
        pack_dirs.append(feed_dir)

    def grind_once() -> None:
        if not grind_roots:
            return
        rebuild = args.rebuild_grind and grind_state["first"]
        grind_state["first"] = False
        stats = grind_incremental(
            grind_roots, feed_dir, args.feed_slot, limit=args.grind_limit, rebuild=rebuild
        )
        _info(args.quiet, f"paixu-textgen: {summarize_grind(stats)}")

    def render_once(first: bool) -> bool:
        try:
            pack = load_content(
                content_dirs,
                output_dirs=pack_dirs,
                builtin=not args.no_builtin,
                locale=args.locale,
            )
            validate(pack)
            if banned is not None:
                problems = audit_pack(pack, banned)
                if problems:
                    raise ContentError("\n".join(problems))
            if not pack.templates:
                raise ContentError("没有任何模板")
            renderer = Renderer(
                pack,
                seed=args.seed,
                entry_tags=entry_tags,
                banned=banned,
                strict=args.strict,
            )
            items = renderer.batch_items(args.count, tags, unique=args.unique)
        except (ContentError, RenderError, LookupError) as exc:
            _error(f"paixu-textgen: 重载失败，屏幕上仍是上一次的内容：\n{exc}")
            return False
        if not first:
            _info(args.quiet, f"--- {time.strftime('%H:%M:%S')} 重载 ---")
        for item in items:
            # 重定向到文件时 stdout 是块缓冲，不 flush 会看着像「没输出」
            print(item["text"], flush=True)
        return True

    grind_once()
    render_once(True)
    suffix = f"，素材 {len(grind_roots)} 个来源自动粉碎" if grind_roots else ""
    _info(
        args.quiet,
        f"监听 {len(roots)} 个位置（间隔 {args.interval}s{suffix}），Ctrl+C 退出",
    )

    def on_change() -> None:
        grind_once()
        render_once(False)

    try:
        watch_loop(roots, on_change, interval=args.interval, exclude=exclude)
    except KeyboardInterrupt:
        _info(args.quiet, "已停止监听")
    return 0


def _ab_mode(args, arms_spec, output_dirs, banned) -> int:
    """A/B 对照：每个 arm 独立加载 + 渲染，只比分布，不评好坏。"""
    tags = set(args.tag) if args.tag else None
    entry_tags = set(args.entry_tags) if args.entry_tags else None
    arms = []
    for name, path in arms_spec:
        try:
            pack = load_content(
                [Path(path)],
                output_dirs=output_dirs,
                builtin=not args.no_builtin,
                locale=args.locale,
            )
            validate(pack)
            if banned is not None:
                problems = audit_pack(pack, banned)
                if problems:
                    raise ContentError("\n".join(problems))
            if not pack.templates:
                raise ContentError(f"arm {name} 没有任何模板")
            renderer = Renderer(
                pack, seed=args.seed, entry_tags=entry_tags, banned=banned, strict=args.strict
            )
            items = renderer.batch_items(args.count, tags, unique=args.unique)
        except (ContentError, RenderError, LookupError) as exc:
            _error(f"paixu-textgen: arm {name} 失败: {exc}")
            return 1
        arms.append(arm_summary(name, pack, items))

    if args.format == "json":
        print(json.dumps({"ok": True, "version": __version__, "arms": arms}, ensure_ascii=False, indent=2))
        return 0
    for line in format_ab(arms):
        print(line)
    _info(args.quiet, "提示：只比分布，不给「谁更好」的结论 —— 文案好坏没有自动判据")
    return 0


def _pipeline_mode(args) -> int:
    """闭环编排的一步：对账 → 挑样 → 队列；训练仍由人跑。"""
    if not args.model:
        _error("paixu-textgen: --pipeline 需要 --model 指定当前模型")
        return 2
    archive = Path(args.pipeline).expanduser()
    ledger = Path(args.ledger or DEFAULT_LEDGER).expanduser()
    try:
        report = review_status(archive, ledger)
        pending = unreviewed_items(archive, ledger)
        rows = uncertainty_rows(Path(args.model), [item["text"] for item in pending]) if pending else []
        by_text = {row["text"]: row for row in rows}
        queue = []
        for item in pending:
            row = by_text.get(item["text"])
            if row:
                queue.append({"id": item["id"], **row})
        queue.sort(key=lambda row: row["uncertainty"], reverse=True)
        queue = queue[: max(0, args.select_n)]
    except Exception as exc:
        _error(f"paixu-textgen: 闭环失败：{type(exc).__name__}: {exc}")
        return 1
    for line in summarize_status(report):
        print(line)
    out = Path(args.review_out or "output/reviews/queue.jsonl").expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in queue), encoding="utf-8")
    print(f"  评审队列: {out}（{len(queue)} 条，按不确定性降序）")
    print(f"  下一步: 标完 +/- 跑 --apply {out}，再 --absorb 与 --train --promote")
    return 0


def _select_style_mode(args) -> int:
    """指纹选样：批量分布对齐，不做逐句打分。"""
    if not args.fingerprint:
        _error("paixu-textgen: --select-style 需要 --fingerprint 指定目标")
        return 2
    directory = Path(args.fingerprint_dir).expanduser() if args.fingerprint_dir else DEFAULT_FINGERPRINT_DIR
    try:
        target = load_fingerprint(args.fingerprint, directory)
        texts = read_corpus([Path(args.select_style).expanduser()])
        chosen, info = select_by_fingerprint(texts, target["features"], args.count, seed=args.seed or 0)
    except (OSError, ValueError) as exc:
        _error(f"paixu-textgen: {exc}")
        return 1
    payload = "".join(json.dumps({"text": text}, ensure_ascii=False) + "\n" for text in chosen)
    if args.select_out:
        out = Path(args.select_out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload, encoding="utf-8")
        _info(args.quiet, f"paixu-textgen: {len(chosen)} 条 → {out}")
    else:
        print(payload, end="")
    _info(args.quiet, f"paixu-textgen: {summarize_selection(info)}")
    return 0


def _fingerprint_mode(args) -> int:
    """指纹库：建 / 列 / 比。三种动作互斥，由参数决定。"""
    directory = Path(args.fingerprint_dir).expanduser() if args.fingerprint_dir else DEFAULT_FINGERPRINT_DIR
    actions = [bool(args.fingerprint_build), bool(args.fingerprint_list), bool(args.fingerprint_compare)]
    if sum(actions) != 1:
        _error("paixu-textgen: --fingerprint-build / --fingerprint-list / --fingerprint-compare 选一个")
        return 2
    try:
        if args.fingerprint_build:
            if not args.fingerprint_from:
                _error("paixu-textgen: --fingerprint-build 需要 --fingerprint-from 指定语料")
                return 2
            data = build_fingerprint(
                [Path(item).expanduser() for item in args.fingerprint_from],
                name=args.fingerprint_build,
            )
            path = save_fingerprint(data, directory)
            features = data["features"]
            print(f"指纹已保存: {path}")
            print(f"  {data['name']}：{int(features['sentences'])} 句 / {int(features['chars']):,} 字")
            print(
                f"  句长 均 {features['avg_chars']} / 中位 {features['median_chars']} / "
                f"CV {features['cv_chars']} / 短句 {features['short15_share']:.0%} / "
                f"长句 {features['long35_share']:.0%}"
            )
            print(
                f"  标点/千字 逗号 {features['comma_per_1000']} / 破折号 {features['dash_per_1000']} / "
                f"问号 {features['question_per_1000']}"
            )
            print(f"  约束: 平均句长 {data['constraints']['avg_chars']['min']}–{data['constraints']['avg_chars']['max']}"
                  f" / 短句 ≥{data['constraints']['short_share_15']['min']:.0%}"
                  f" / CV {data['constraints']['cv']['min']}–{data['constraints']['cv']['max']}")
            return 0
        if args.fingerprint_list:
            items = list_fingerprints(directory)
            if not items:
                _error(f"paixu-textgen: {directory} 里没有指纹（先 --fingerprint-build）")
                return 1
            print(f"指纹库: {directory}")
            for item in items:
                print(f"  {item['id']:<16} {item['name']}")
            return 0
        if not args.fingerprint:
            _error("paixu-textgen: --fingerprint-compare 需要 --fingerprint 指定目标")
            return 2
        target = load_fingerprint(args.fingerprint, directory)
        features = measure_fingerprint(
            read_corpus([Path(args.fingerprint_compare).expanduser()])
        )
        score, deviations = fingerprint_distance(features, target["features"])
        print(f"指纹对比: {args.fingerprint_compare} vs {target['id']}（{target.get('name', '')}）")
        print(f"  加权距离 {score:.3f}（0 = 同分布）")
        for name, left, right, relative in deviations:
            print(f"    {name:<18} {left} vs {right}   偏差 {relative:.0%}")
        return 0
    except (OSError, ValueError) as exc:
        _error(f"paixu-textgen: {exc}")
        return 1


def _absorb_mode(args) -> int:
    """吸收人审标签：环闭合的一步。"""
    if not args.labels:
        _error("paixu-textgen: --absorb 需要 --labels 指定标签文件")
        return 2
    try:
        info = absorb_labels(Path(args.absorb).expanduser(), Path(args.labels).expanduser())
    except Exception as exc:
        _error(f"paixu-textgen: 吸收失败：{type(exc).__name__}: {exc}")
        return 1
    for line in summarize_absorb(info):
        print(line)
    return 0


def _train_mode(args) -> int:
    """训练：数据集 → 模型 + 模型卡。"""
    if not args.model_out:
        _error("paixu-textgen: --train 需要 --model-out 指定模型路径")
        return 2
    try:
        trainers = {
            "mlp": train_model,
            "linear": train_linear_model,
            "textcnn": train_textcnn_model,
        }
        trainer = trainers[args.train_backend]
        card = trainer(
            Path(args.train).expanduser(),
            Path(args.model_out).expanduser(),
            epochs=args.train_epochs,
            promote=args.promote,
        )
    except Exception as exc:
        _error(f"paixu-textgen: 训练失败：{type(exc).__name__}: {exc}")
        return 1
    for line in summarize_card(card):
        print(line)
    return 0


def _predict_mode(args, *, select: bool) -> int:
    """推理 / 主动挑选：输出 jsonl，便于下游（write 审校、评审队列）直接吃。"""
    source = args.select if select else args.predict
    if not args.model:
        _error(f"paixu-textgen: --{'select' if select else 'predict'} 需要 --model 指定模型")
        return 2
    try:
        texts = read_texts(Path(source))
        rows = (
            uncertainty_rows(Path(args.model), texts)
            if select
            else predict_texts(Path(args.model), texts)
        )
    except Exception as exc:
        _error(f"paixu-textgen: 推理失败：{type(exc).__name__}: {exc}")
        return 1
    if select:
        rows = rows[: max(0, args.select_n)]
    payload = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    if args.predict_out:
        out = Path(args.predict_out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload, encoding="utf-8")
        _info(args.quiet, f"paixu-textgen: {len(rows)} 条 → {out}")
    else:
        print(payload, end="")
    return 0


def _write_scan_mode(args) -> int:
    """write 资产扫描：把模板包/零件库/润色包变成机器能读的东西。"""
    root = Path(args.write_scan).expanduser()
    try:
        if args.write_out:
            report = write_assets(root, Path(args.write_out).expanduser())
        else:
            report = scan_write(root)
    except (OSError, ValueError) as exc:
        _error(f"paixu-textgen: {exc}")
        return 1
    for line in summarize_write(report, report.get("out")):
        print(line)
    return 0


def _style_mode(args) -> int:
    """文风规范自检：把 write 的文风卡变成逐条约束的达标率。"""
    profile = Path(args.style_profile) if args.style_profile else DEFAULT_STYLE_PROFILE
    try:
        report = compare_style(
            Path(args.style_check).expanduser(),
            profile_path=profile,
            calibrate_to_human=args.style_calibrate,
        )
    except (OSError, ValueError) as exc:
        _error(f"paixu-textgen: {exc}")
        return 1
    if args.format == "json":
        print(json.dumps({"ok": True, **report}, ensure_ascii=False, indent=2))
        return 0
    for line in summarize_style(report):
        print(line)
    return 0


def _eval_mode(args) -> int:
    """对比集自检：纯标准库的线性基线，给「AI 味」一个可回归的数。"""
    try:
        report = evaluate_contrast(
            Path(args.eval_contrast).expanduser(),
            epochs=args.eval_epochs,
            seed=args.seed or 0,
            folds=args.eval_folds,
        )
    except (OSError, ValueError) as exc:
        _error(f"paixu-textgen: {exc}")
        return 1
    if args.format == "json":
        print(json.dumps({"ok": True, **report}, ensure_ascii=False, indent=2))
        return 0
    for line in summarize_contrast_eval(report):
        print(line)
    return 0


def _export_contrast(args, pack, items, banned) -> int:
    """人写 vs 机器：按长度 1:1 配长、按文件/模板分组切分。"""
    from .seed import collect_file_sentences

    human_rows = collect_file_sentences(
        [Path(item).expanduser() for item in args.human_from],
        max_chars=120,
        banned=banned,
    )
    if not human_rows:
        _error("paixu-textgen: --human-from 没取到可用句子（检查目录、长度与过滤线）")
        return 1
    pairs = match_human([item["text"] for item in items], human_rows, seed=args.seed or 0)
    if not pairs:
        _error("paixu-textgen: 人写样本与生成样本长度配不上，没有可导出的对比集")
        return 1
    if len(pairs) < len(items):
        _info(
            args.quiet,
            f"paixu-textgen: 严格配长后保留 {len(pairs)} 对，"
            f"丢弃 {len(items) - len(pairs)} 条机器样本（人写侧没有同长度句子）",
        )
    tags_by_template = {template.id: template.tags for template in pack.templates}
    records = []
    for machine_index, human in pairs:
        item = items[machine_index]
        template_id = item.get("template", "")
        machine = build_record(
            item,
            label="machine",
            tags=tags_by_template.get(template_id, set()),
            source=f"paixu-textgen {__version__}",
            seed=args.seed,
            fingerprint=pack.fingerprint(),
        )
        machine["group"] = f"template:{template_id or '?'}"
        records.append(machine)
        person = build_record(
            {"text": human["text"], "template": "", "skeleton": ""},
            label="human",
            tags=(),
            source="write",
            seed=None,
            fingerprint="",
        )
        person["group"] = f"file:{human['group']}"
        records.append(person)
    try:
        ratios = parse_ratios(args.dataset_split or "0.8,0.1,0.1")
    except ValueError as exc:
        _error(f"paixu-textgen: {exc}")
        return 2
    splits = group_split(records, ratios=ratios, seed=args.seed or 0)
    info = write_dataset(
        Path(args.export_dataset).expanduser(),
        records,
        splits,
        formats=args.dataset_format or "both",
    )
    for line in summarize_contrast(records, splits, directory=info["directory"]):
        print(line)
    print(f"  文件: {len(info['files'])} 个（{args.dataset_format or 'both'}）")
    return 0


def _export_mode(args, pack, items, banned) -> int:
    """训练集导出：jsonl 为主，tsv 三件套给 Chinese-Text-Classification-Pytorch 直接用。"""
    if args.human_from:
        return _export_contrast(args, pack, items, banned)
    try:
        ratios = parse_ratios(args.dataset_split or "0.8,0.1,0.1")
    except ValueError as exc:
        _error(f"paixu-textgen: {exc}")
        return 2
    tags_by_template = {template.id: template.tags for template in pack.templates}
    source = f"paixu-textgen {__version__}"
    records = []
    for item in items:
        template_id = item.get("template", "")
        tags = tags_by_template.get(template_id, set())
        records.append(
            build_record(
                item,
                label=args.label or infer_label(template_id, tags),
                tags=tags,
                source=source,
                seed=args.seed,
                fingerprint=pack.fingerprint(),
            )
        )
    if not records:
        _error("paixu-textgen: 没有可导出的样本")
        return 1
    splits = stratified_split(records, ratios=ratios, seed=args.seed or 0)
    info = write_dataset(
        Path(args.export_dataset).expanduser(),
        records,
        splits,
        formats=args.dataset_format or "both",
    )
    for line in summarize_dataset(records, splits, directory=info["directory"]):
        print(line)
    print(f"  文件: {len(info['files'])} 个（{args.dataset_format or 'both'}）")
    return 0


def _seed_mode(args, banned) -> int:
    """种子导入：把正文里的完整句子写进词库槽位，供 ``{种子}`` 模板复用。"""
    stats = import_seeds(
        [Path(item).expanduser() for item in args.seed_from],
        Path(args.feed).expanduser(),
        args.seed_slot,
        limit=args.seed_limit,
        banned=banned,
    )
    for line in summarize_seeds(stats):
        print(line)
    return 0 if stats["candidates"] or stats["total"] else 1


def _maintain_mode(args) -> int:
    """成品库整理：只演练不改文件，``--force`` 才压缩并删除日档。"""
    directory = Path(args.archive_maintain).expanduser()
    report = maintain_archive(
        directory, older_than_days=args.older_than, force=args.force
    )
    for line in summarize_maintenance(report):
        print(line)
    return 0 if report["ok"] else 1


def _grind_mode(args) -> int:
    """粉碎机：把外部正文切碎入库。这是循环的「燃料加注口」。"""
    from .archive import read_texts
    from .splitter import extract, feed_fragments

    feed_dir = Path(args.feed).expanduser()
    texts: List[str] = []
    for item in args.grind:
        path = Path(item).expanduser()
        if path.is_dir():
            for file in sorted(path.rglob("*")):
                if not file.is_file():
                    continue
                suffix = file.suffix.lower()
                if suffix == ".jsonl" or file.name.lower().endswith(".jsonl.gz"):
                    texts.extend(read_texts(file))   # 成品库（含月包）直接当原料
                elif suffix in {".txt", ".md", ".text", ""}:
                    texts.append(file.read_text("utf-8-sig", errors="ignore"))
        elif path.is_file():
            if path.suffix.lower() == ".jsonl" or path.name.lower().endswith(".jsonl.gz"):
                texts.extend(read_texts(path))
            else:
                texts.append(path.read_text("utf-8-sig", errors="ignore"))
        else:
            _error(f"paixu-textgen: 找不到 {item}")
            return 1
    if not texts:
        _error("paixu-textgen: --grind 没有读到任何正文")
        return 1

    candidates = extract(texts)
    added, total = feed_fragments(feed_dir, args.feed_slot, candidates, limit=args.grind_limit)
    print(
        f"粉碎 {sum(len(t) for t in texts):,} 字：候选 {len(candidates)} 个，"
        f"新增 {added} 条，库存 {total} 条 → {feed_dir / (args.feed_slot + '.txt')}"
    )
    if added == 0:
        print("（没有新片段：要么库存已覆盖，要么过滤条件太严 —— 调 --grind-limit 或看看切分规则）")
    return 0


def _cycle_mode(args, content_dirs, output_dirs, banned) -> int:
    """自动循环：每圈重新加载（才能读到上一圈落盘的碎片）。"""
    feed_dir = Path(args.feed).expanduser()
    dirs = list(output_dirs)
    if feed_dir not in dirs:
        dirs.append(feed_dir)
    entry_tags = set(args.entry_tags) if args.entry_tags else None
    weights_path = Path(args.weights).expanduser()

    def build(cycle: int):
        pack = load_content(
            content_dirs,
            output_dirs=dirs,
            builtin=not args.no_builtin,
            locale=args.locale,
        )
        validate(pack)
        if banned is not None:
            problems = audit_pack(pack, banned)
            if problems:
                raise ContentError("\n".join(problems))
        if not pack.templates:
            raise ContentError("没有任何模板；循环需要至少一个模板来生成")
        overrides, _ = load_weights(weights_path)
        apply_overrides(pack, overrides)
        # 每圈换种子：否则第 2 圈起会抽出一模一样的句子，循环静止
        seed = None if args.seed is None else args.seed + cycle - 1
        renderer = Renderer(
            pack, seed=seed, entry_tags=entry_tags, banned=banned, strict=args.strict
        )
        return pack, renderer

    def show(report, items) -> None:
        _info(args.quiet, f"--- {report.line()} ---")
        if not args.quiet:
            for item in items:
                print(item["text"])

    try:
        reports = run_cycles(
            build,
            cycles=args.cycle,
            count=args.count,
            feed_dir=feed_dir,
            slot=args.feed_slot,
            target=args.target,
            saturation=args.saturation,
            threshold=args.saturation_threshold,
            window=args.saturation_window,
            on_cycle=show,
        )
    except (ContentError, RenderError, LookupError) as exc:
        _error(f"paixu-textgen: 循环失败: {exc}")
        return 1

    for line in summarize_cycles(reports):
        _info(args.quiet, line)
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    _force_utf8_stdio()
    started = time.perf_counter()  # §4.1：计时只圈住生成阶段，不含打印
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.watch and args.format != "text":
        parser.error("--watch 只支持 text 格式（要 JSON 请直接重跑）")
    if args.watch and (args.list or args.validate or args.preview):
        parser.error("--watch 不能与 --list / --validate / --preview 同时使用")
    if args.watch and args.polish:
        parser.error("--watch 与 --polish 不能同时用（每次重载都调模型会互相拖慢）")
    if args.ab and (args.watch or args.list or args.validate or args.snapshot or args.diff or args.preview):
        parser.error("--ab 是独立模式，不能与 --watch / --list / --validate / --snapshot / --diff / --preview 同用")
    if args.snapshot and args.diff:
        parser.error("--snapshot 与 --diff 不能同时用")
    if args.review and args.apply:
        parser.error("--review（导出）与 --apply（折算）不能同时用")
    if args.review and args.format != "text":
        parser.error("--review 只支持 text 格式（评审文件是给人改的）")
    if args.apply and (args.list or args.validate or args.preview or args.watch):
        parser.error("--apply 是独立模式，不能与 --list / --validate / --preview / --watch 同用")
    if args.pipeline and (
        args.apply
        or args.review
        or args.list
        or args.validate
        or args.preview
        or args.watch
        or args.cycle
        or args.ab
        or args.grind
        or args.archive
        or args.archive_maintain
        or args.export_dataset
        or args.seed_from
        or args.human_from
        or args.eval_contrast
        or args.style_check
        or args.write_scan
        or args.train
        or args.predict
        or args.select
        or args.absorb
        or args.rerank
        or args.fingerprint_build
        or args.fingerprint_list
        or args.fingerprint_compare
        or args.select_style
        or args.review_status
    ):
        parser.error("--pipeline 是独立模式")
    if args.pipeline and not Path(args.pipeline).expanduser().is_dir():
        parser.error(f"--pipeline 指向的目录不存在: {args.pipeline}")
    if args.review_out and not args.pipeline:
        parser.error("--review-out 只用于 --pipeline")
    if args.review_status and (
        args.apply
        or args.review
        or args.list
        or args.validate
        or args.preview
        or args.watch
        or args.cycle
        or args.ab
        or args.grind
        or args.archive
        or args.archive_maintain
        or args.export_dataset
        or args.seed_from
        or args.human_from
        or args.eval_contrast
        or args.style_check
        or args.write_scan
        or args.train
        or args.predict
        or args.select
        or args.absorb
        or args.rerank
        or args.fingerprint_build
        or args.fingerprint_list
        or args.fingerprint_compare
    ):
        parser.error("--review-status 是独立模式")
    if args.review_status and not Path(args.review_status).expanduser().is_dir():
        parser.error(f"--review-status 指向的目录不存在: {args.review_status}")
    if args.ledger and not (args.apply or args.review_status or args.pipeline):
        parser.error("--ledger 只用于 --apply / --review-status")
    if args.cycle is not None:
        if args.cycle < 1:
            parser.error("--cycle 至少为 1")
        if args.watch or args.list or args.validate or args.snapshot or args.diff or args.ab:
            parser.error("--cycle 不能与 --watch / --list / --validate / --snapshot / --diff / --ab 同用")
        if args.review or args.apply:
            parser.error("--cycle 不能与 --review / --apply 同用（循环里不适合人工评审）")
    if args.grind and (
        args.list or args.validate or args.snapshot or args.diff or args.ab or args.cycle
    ):
        parser.error(
            "--grind 不能与 --list / --validate / --snapshot / --diff / --ab / --cycle 同用"
            "（可与 --watch 组合：素材变了先粉碎再重渲染）"
        )
    if args.archive and (args.cycle or args.grind or args.watch):
        parser.error("--archive 只在单次生成时写库，不能与 --cycle / --grind / --watch 同用")
    if args.archive_maintain and (
        args.archive
        or args.cycle
        or args.grind
        or args.watch
        or args.ab
        or args.list
        or args.validate
        or args.snapshot
        or args.diff
        or args.review
        or args.apply
        or args.preview
    ):
        parser.error("--archive-maintain 是独立的维护模式，不能与其它模式同用")
    if args.force and not args.archive_maintain:
        parser.error("--force 只用于 --archive-maintain")
    if args.rebuild_grind and not (args.watch and args.grind):
        parser.error("--rebuild-grind 只用于 --watch --grind")
    if args.export_dataset and (
        args.watch
        or args.cycle
        or args.grind
        or args.ab
        or args.list
        or args.validate
        or args.snapshot
        or args.diff
        or args.preview
        or args.review
        or args.apply
        or args.archive_maintain
    ):
        parser.error("--export-dataset 是独立模式，不能与其它模式同用")
    if args.export_dataset and args.format != "text":
        parser.error("--export-dataset 自带格式，不配合 --format")
    if not args.export_dataset and (args.dataset_format or args.dataset_split or args.label):
        parser.error("--dataset-format / --dataset-split / --label 只用于 --export-dataset")
    fingerprint_actions = [bool(args.fingerprint_build), bool(args.fingerprint_list), bool(args.fingerprint_compare)]
    if sum(fingerprint_actions) > 1:
        parser.error("--fingerprint-build / --fingerprint-list / --fingerprint-compare 只能选一个")
    if any(fingerprint_actions) and (
        args.train
        or args.predict
        or args.select
        or args.absorb
        or args.watch
        or args.cycle
        or args.ab
        or args.grind
        or args.seed_from
        or args.human_from
        or args.export_dataset
        or args.review
        or args.apply
        or args.style_check
        or args.eval_contrast
        or args.write_scan
        or args.archive
        or args.archive_maintain
        or args.rerank
    ):
        parser.error("--fingerprint-* 是独立模式，不能与其它模式同用")
    if args.fingerprint_from and not args.fingerprint_build:
        parser.error("--fingerprint-from 只用于 --fingerprint-build")
    if args.fingerprint_build and not args.fingerprint_from:
        parser.error("--fingerprint-build 需要 --fingerprint-from 指定语料")
    if args.fingerprint and not (
        args.fingerprint_compare or args.select_style or (args.rerank == "fingerprint")
    ):
        parser.error("--fingerprint 只用于 --fingerprint-compare / --select-style / --rerank fingerprint")
    if args.select_style and any(
        [
            args.watch,
            args.cycle,
            args.ab,
            args.grind,
            args.seed_from,
            args.human_from,
            args.export_dataset,
            args.review,
            args.apply,
            args.style_check,
            args.eval_contrast,
            args.write_scan,
            args.archive,
            args.archive_maintain,
            args.train,
            args.predict,
            args.select,
            args.absorb,
            args.rerank,
            args.fingerprint_build,
            args.fingerprint_list,
            args.fingerprint_compare,
        ]
    ):
        parser.error("--select-style 是独立模式")
    if args.select_style and not Path(args.select_style).expanduser().exists():
        parser.error(f"--select-style 指向的路径不存在: {args.select_style}")
    if args.select_out and not args.select_style:
        parser.error("--select-out 只用于 --select-style")
    train_modes = [bool(args.train), bool(args.predict), bool(args.select), bool(args.absorb)]
    if sum(train_modes) > 1:
        parser.error("--train / --predict / --select 只能选一个")
    if any(train_modes) and (
        args.watch
        or args.cycle
        or args.ab
        or args.grind
        or args.seed_from
        or args.human_from
        or args.export_dataset
        or args.review
        or args.apply
        or args.style_check
        or args.eval_contrast
        or args.write_scan
        or args.archive
        or args.archive_maintain
        or args.rerank
    ):
        parser.error("--train / --predict / --select 是独立模式，不能与生成/自检模式同用")
    if args.labels and not args.absorb:
        parser.error("--labels 只用于 --absorb")
    if args.absorb and not args.labels:
        parser.error("--absorb 需要 --labels 指定标签文件")
    if args.predict_out and not (args.predict or args.select):
        parser.error("--predict-out 只用于 --predict / --select")
    if args.select_n != 50 and not (args.select or args.pipeline):
        parser.error("--select-n 只用于 --select")
    if args.train_epochs != 60 and not args.train:
        parser.error("--train-epochs 只用于 --train")
    if args.promote and not args.train:
        parser.error("--promote 只用于 --train")
    if args.train_backend != "mlp" and not args.train:
        parser.error("--train-backend 只用于 --train")
    if args.rerank == "markov" and not args.rerank_corpus:
        parser.error("--rerank markov 需要 --rerank-corpus 指定目标语料")
    if args.rerank == "fingerprint" and not args.fingerprint:
        parser.error("--rerank fingerprint 需要 --fingerprint 指定目标")
    if args.rerank and (
        args.watch
        or args.cycle
        or args.ab
        or args.grind
        or args.seed_from
        or args.list
        or args.validate
        or args.snapshot
        or args.diff
        or args.preview
        or args.review
        or args.apply
        or args.style_check
        or args.eval_contrast
        or args.write_scan
        or args.archive_maintain
    ):
        parser.error("--rerank 只用于生成模式（不能与观察/导入/评审/自检模式同用）")
    if args.rerank_corpus:
        for item in args.rerank_corpus:
            if not Path(item).expanduser().exists():
                parser.error(f"--rerank-corpus 指向的路径不存在: {item}")
    if not args.rerank and (args.rerank_k != 3 or args.rerank_order != 3):
        parser.error("--rerank-k / --rerank-order 只用于 --rerank")
    if args.write_scan and (
        args.watch
        or args.cycle
        or args.grind
        or args.ab
        or args.list
        or args.validate
        or args.snapshot
        or args.diff
        or args.preview
        or args.review
        or args.apply
        or args.export_dataset
        or args.seed_from
        or args.human_from
        or args.archive
        or args.archive_maintain
        or args.eval_contrast
        or args.style_check
    ):
        parser.error("--write-scan 是独立模式，不能与其它模式同用")
    if args.write_scan and not Path(args.write_scan).expanduser().is_dir():
        parser.error(f"--write-scan 指向的目录不存在: {args.write_scan}")
    if not args.write_scan and args.write_out:
        parser.error("--write-out 只用于 --write-scan")
    if args.style_check and (
        args.watch
        or args.cycle
        or args.grind
        or args.ab
        or args.list
        or args.validate
        or args.snapshot
        or args.diff
        or args.preview
        or args.review
        or args.apply
        or args.export_dataset
        or args.seed_from
        or args.human_from
        or args.archive
        or args.archive_maintain
        or args.eval_contrast
    ):
        parser.error("--style-check 是独立模式，不能与其它模式同用")
    if args.style_check and not Path(args.style_check).expanduser().is_dir():
        parser.error(f"--style-check 指向的目录不存在: {args.style_check}")
    if not args.style_check and (args.style_profile or args.style_calibrate):
        parser.error("--style-profile / --style-calibrate 只用于 --style-check")
    if args.eval_contrast and (
        args.watch
        or args.cycle
        or args.grind
        or args.ab
        or args.list
        or args.validate
        or args.snapshot
        or args.diff
        or args.preview
        or args.review
        or args.apply
        or args.export_dataset
        or args.seed_from
        or args.human_from
        or args.archive
        or args.archive_maintain
    ):
        parser.error("--eval-contrast 是独立模式，不能与其它模式同用")
    if not args.eval_contrast and (args.eval_epochs != 30 or args.eval_folds != 5):
        parser.error("--eval-epochs / --eval-folds 只用于 --eval-contrast")
    if args.eval_contrast and not Path(args.eval_contrast).expanduser().is_dir():
        parser.error(f"--eval-contrast 指向的目录不存在: {args.eval_contrast}")
    if args.human_from and not args.export_dataset:
        parser.error("--human-from 只用于 --export-dataset")
    if args.human_from and args.label:
        parser.error("--human-from 时标签固定为 human/machine，不能再用 --label")
    if args.human_from:
        for item in args.human_from:
            if not Path(item).expanduser().exists():
                parser.error(f"--human-from 指向的路径不存在: {item}")
    if args.seed_from and (
        args.grind
        or args.cycle
        or args.watch
        or args.ab
        or args.list
        or args.validate
        or args.snapshot
        or args.diff
        or args.preview
        or args.review
        or args.apply
        or args.export_dataset
        or args.archive
        or args.archive_maintain
    ):
        parser.error("--seed-from 是独立的『导入种子』模式，不能与其它模式同用")
    if not args.seed_from and (
        args.seed_slot != DEFAULT_SEED_SLOT or args.seed_limit != 500
    ):
        parser.error("--seed-slot / --seed-limit 只用于 --seed-from")
    if args.seed_from:
        for item in args.seed_from:
            if not Path(item).expanduser().exists():
                parser.error(f"--seed-from 指向的路径不存在: {item}")
    if args.grind and args.watch:
        for item in args.grind:
            if not Path(item).expanduser().exists():
                parser.error(f"--grind 指向的素材不存在: {item}")

    if args.pipeline:
        return _pipeline_mode(args)

    if args.select_style:
        return _select_style_mode(args)

    if any([args.fingerprint_build, args.fingerprint_list, args.fingerprint_compare]):
        return _fingerprint_mode(args)

    if args.absorb:
        return _absorb_mode(args)

    if args.train:
        return _train_mode(args)

    if args.predict or args.select:
        return _predict_mode(args, select=bool(args.select))

    if args.write_scan:
        return _write_scan_mode(args)

    if args.style_check:
        return _style_mode(args)

    if args.eval_contrast:
        return _eval_mode(args)

    try:
        content_dirs = _resolve_dirs(args.content, DEFAULT_CONTENT_DIR, flag="--content")
        output_dirs = (
            []
            if args.no_output
            else _resolve_dirs(args.output_dir, DEFAULT_OUTPUT_DIR, flag="--output-dir")
        )
    except FileNotFoundError as exc:
        parser.error(str(exc))
        return 2  # pragma: no cover - parser.error 已退出

    try:
        banned = (
            BanList.from_paths([Path(item).expanduser() for item in args.ban])
            if args.ban
            else None
        )
    except FileNotFoundError as exc:
        parser.error(str(exc))
        return 2  # pragma: no cover
    if args.ban and banned is not None and not len(banned):
        _info(args.quiet, "paixu-textgen: 禁词表是空的，审核与过滤都不生效")

    if args.archive_maintain:
        return _maintain_mode(args)

    if args.seed_from:
        return _seed_mode(args, banned)

    if args.watch:
        return _watch_mode(args, content_dirs, output_dirs, banned)

    if args.grind:
        return _grind_mode(args)

    if args.cycle is not None:
        return _cycle_mode(args, content_dirs, output_dirs, banned)

    if args.ab:
        arms_spec = []
        for item in args.ab:
            name, sep, path = item.partition("=")
            if not sep or not name or not path:
                parser.error(f"--ab 需要 NAME=DIR 形式，收到 {item!r}")
            arms_spec.append((name, path))
        return _ab_mode(args, arms_spec, output_dirs, banned)

    try:
        pack = load_content(
            content_dirs,
            output_dirs=output_dirs,
            builtin=not args.no_builtin,
            locale=args.locale,
        )
        validate(pack)
    except ContentError as exc:
        for line in str(exc).splitlines():
            _error(f"paixu-textgen: {line}")
        if args.format != "text":
            envelope = {"ok": False, "version": __version__, "error": {"message": str(exc)}}
            print(json.dumps(envelope, ensure_ascii=False, indent=2))
        return 1

    # 禁词审核与结构校验分开报错源，但一次列全 —— 「文案库埋了不能出的词」
    # 是内容问题，等到抽中那一条才发现就太晚了。
    if banned is not None:
        problems = audit_pack(pack, banned)
        if problems:
            for line in problems:
                _error(f"paixu-textgen: {line}")
            if args.format != "text":
                envelope = {"ok": False, "version": __version__, "error": {"message": "\n".join(problems)}}
                print(json.dumps(envelope, ensure_ascii=False, indent=2))
            return 1

    load_ms = (time.perf_counter() - started) * 1000

    # 评审闭环：--apply 只写覆盖表、不渲染；正常渲染路径则先套用已有的覆盖表。
    if args.review_status:
        report = review_status(
            Path(args.review_status).expanduser(),
            Path(args.ledger or DEFAULT_LEDGER).expanduser(),
        )
        for line in summarize_status(report):
            print(line)
        return 0

    weights_path = Path(args.weights).expanduser()
    if args.apply:
        try:
            review_text = Path(args.apply).expanduser().read_text("utf-8")
        except OSError as exc:
            parser.error(f"读不到评审文件 {args.apply}: {exc}")
            return 2  # pragma: no cover
        verdicts, problems = parse_review(review_text)
        for problem in problems:
            _info(args.quiet, f"评审文件: {problem}")
        historical, stats = load_weights(weights_path)
        merged = merge_stats(stats, fold_verdicts(verdicts))
        overrides, changes = build_overrides(pack, merged)
        # 保留统计里没有的手改项：人可以直接写 overrides，不该被 apply 抹掉
        for tid, value in (historical.get("templates") or {}).items():
            if tid not in merged["templates"]:
                overrides["templates"].setdefault(tid, value)
        for slot, values in (historical.get("slots") or {}).items():
            for text, value in (values or {}).items():
                if text not in (merged["slots"].get(slot) or {}):
                    overrides["slots"].setdefault(slot, {}).setdefault(text, value)
        save_weights(weights_path, overrides, merged)
        ledger_path = Path(args.ledger or DEFAULT_LEDGER).expanduser()
        ledger_count = write_ledger(ledger_path, verdicts)
        for line in format_summary(verdicts, changes, weights_path):
            print(line)
        print(f"台账已写入 {ledger_path}（{ledger_count} 条）")
        return 0

    overrides, _ = load_weights(weights_path)
    applied = apply_overrides(pack, overrides)
    if applied:
        _info(args.quiet, f"paixu-textgen: 应用权重覆盖 {applied} 项（{weights_path}）")

    # 诊断类子命令先走：没有模板时 --list / --validate 依然有意义，
    # 只有真的要渲染了才需要模板。
    if args.snapshot:
        snapshot = build_snapshot(pack)
        Path(args.snapshot).write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        _info(
            args.quiet,
            f"paixu-textgen: 快照已写入 {args.snapshot}（指纹 {snapshot['fingerprint']}，"
            f"组合空间 {snapshot['space']:,}）",
        )
        if args.format == "json":
            print(
                json.dumps(
                    {"ok": True, "snapshot": args.snapshot, "fingerprint": snapshot["fingerprint"],
                     "space": snapshot["space"]},
                    ensure_ascii=False,
                    indent=2,
                )
            )
        return 0

    if args.diff:
        try:
            old = json.loads(Path(args.diff).read_text("utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            parser.error(f"读不到快照 {args.diff}: {exc}")
            return 2  # pragma: no cover
        diff = diff_snapshot(old, build_snapshot(pack))
        if args.format == "json":
            print(json.dumps(diff, ensure_ascii=False, indent=2))
            return 0
        for line in format_diff(diff):
            print(line)
        return 0

    if args.list:
        _emit_list(pack, args.quiet)
        return 0
    if args.validate:
        extra = f"，已过禁词 {len(banned)} 条" if banned else ""
        _info(
            args.quiet,
            f"paixu-textgen: 内容包合法（{len(pack.templates)} 模板 / {len(pack.slots)} 槽位{extra}）",
        )
        return 0

    if not pack.templates:
        message = "没有任何模板；用 --content 指定内容包，或去掉 --no-builtin"
        _error(f"paixu-textgen: {message}")
        if args.format != "text":
            print(json.dumps({"ok": False, "error": {"message": message}}, ensure_ascii=False, indent=2))
        return 1

    entry_tags = set(args.entry_tags) if args.entry_tags else None
    tags = set(args.tag) if args.tag else None

    if entry_tags:
        empty = [
            name
            for name, slot in pack.slots.items()
            if not any(entry.tags & entry_tags for entry in slot.entries)
        ]
        if empty:
            message = (
                f"--with {'/'.join(sorted(entry_tags))} 过滤后这些槽位没有词条: "
                f"{'、'.join(sorted(empty))}"
            )
            _error(f"paixu-textgen: {message}")
            if args.format != "text":
                print(json.dumps({"ok": False, "error": {"message": message}}, ensure_ascii=False, indent=2))
            return 1

    renderer = Renderer(
        pack, seed=args.seed, entry_tags=entry_tags, banned=banned, strict=args.strict
    )

    rerank_k = args.rerank_k if args.rerank else 1
    try:
        if args.preview:
            items = list(renderer.preview(tags))
        else:
            items = renderer.batch_items(args.count * rerank_k, tags, unique=args.unique)
    except (LookupError, RenderError) as exc:
        _error(f"paixu-textgen: {exc}")
        return 1
    render_ms = (time.perf_counter() - started) * 1000 - load_ms

    if args.rerank and not args.preview:
        try:
            if args.rerank == "fingerprint":
                directory = (
                    Path(args.fingerprint_dir).expanduser()
                    if args.fingerprint_dir
                    else DEFAULT_FINGERPRINT_DIR
                )
                target = load_fingerprint(args.fingerprint, directory)
                texts = [item.get("text", "") for item in items]
                chosen, selection_info = select_by_fingerprint(
                    texts, target["features"], args.count, seed=args.seed or 0
                )
                lookup: dict = {}
                for item in items:
                    lookup.setdefault(item.get("text", ""), item)
                items = [lookup[text] for text in chosen if text in lookup]
                _info(args.quiet, f"paixu-textgen: {summarize_selection(selection_info)}")
            else:
                scorer = build_scorer(
                    [Path(item).expanduser() for item in args.rerank_corpus],
                    order=args.rerank_order,
                )
                items, rerank_info = rerank_items(items, scorer, keep=args.count)
                _info(args.quiet, f"paixu-textgen: {summarize_rerank(rerank_info)}")
        except Exception as exc:  # easy_ai 未安装 / 语料读不了 / 模型训练失败
            _error(f"paixu-textgen: 重排失败：{type(exc).__name__}: {exc}")
            return 1

    if args.unique and not args.preview and len(items) < args.count:
        _info(
            args.quiet,
            f"paixu-textgen: 组合空间不足，去重后只给出 {len(items)} 条（要 {args.count} 条）",
        )

    # 脚本第一：下面整块是可撤掉的增强层。AI 出任何问题都退回脚本结果，
    # 只有 --polish-strict 才允许它把退出码改坏。
    polish_info = None
    polish_ms = 0.0
    polish_enabled = args.polish or args.polish_strict
    if polish_enabled and items:
        polish_started = time.perf_counter()
        from .llm import PolishError, Prompt, detect_backend, polish_items

        polish_info = {"backend": None, "polished": 0, "failed": 0}
        reason = ""
        spec = pack.prompts.get(args.polish_prompt)
        if spec is None:
            reason = (
                f"内容包里没有提示词 {args.polish_prompt}"
                f"（已有: {'、'.join(sorted(pack.prompts)) or '无'}）"
            )
        else:
            try:
                backend, note = detect_backend(
                    args.polish_backend,
                    model=args.polish_model,
                    host=args.polish_host,
                    temperature=args.polish_temperature,
                )
                _info(args.quiet, f"paixu-textgen: 润色后端 {backend.name} —— {note}")
                items, failures = polish_items(
                    items, backend, Prompt(**spec), max_chars=args.polish_max_chars
                )
                polish_info = {
                    "backend": backend.name,
                    "polished": sum(1 for item in items if item.get("polished")),
                    "failed": failures,
                }
            except PolishError as exc:
                reason = str(exc)
            except Exception as exc:  # 兼容层千奇百怪，一律降级
                reason = f"{type(exc).__name__}: {exc}"

        if reason:
            polish_info["reason"] = reason
            if args.polish_strict:
                _error(f"paixu-textgen: --polish-strict 要求润色，但 AI 层不可用: {reason}")
                return 1
            _info(args.quiet, f"paixu-textgen: AI 层不可用，已退回脚本输出（{reason}）")
        elif polish_info["failed"]:
            _info(args.quiet, f"paixu-textgen: {polish_info['failed']} 条润色失败，已退回原文")
        polish_ms = (time.perf_counter() - polish_started) * 1000
    if banned is not None and not args.preview and not args.strict:
        dropped = int(renderer.stats["dropped"])
        if dropped and len(items) < args.count:
            _info(
                args.quiet,
                f"paixu-textgen: 命中禁词丢弃 {dropped} 条，最终给出 {len(items)} 条",
            )

    distribution = None
    if args.stats:
        distribution = _distribution(renderer, pack, items)
        timing = {"load_ms": round(load_ms, 1), "render_ms": round(render_ms, 1)}
        if polish_info is not None:
            timing["polish_ms"] = round(polish_ms, 1)
        distribution["timing"] = timing

    # 成品库：脚本的输出先落盘，再由粉碎机取用 —— 全哥的图里「脚本 → 粉碎机」中间那块
    if args.archive:
        arch = append_items(
            Path(args.archive).expanduser(),
            items,
            seed=args.seed,
            fingerprint=pack.fingerprint(),
        )
        _info(args.quiet, f"paixu-textgen: {summarize_archive(arch)}")

    if args.export_dataset:
        return _export_mode(args, pack, items, banned)

    if args.format == "text":
        for item in items:
            print(item["text"])
        if args.review:
            review_text = build_review(items, pack, seed=args.seed)
            Path(args.review).expanduser().write_text(review_text, encoding="utf-8")
            _info(
                args.quiet,
                f"paixu-textgen: 评审文件已写入 {args.review}（{len(items)} 条；"
                f"标完 [+]/[-] 后跑 --apply {args.review}）",
            )
        if distribution is not None:
            _print_distribution(distribution, args.quiet)
        return 0

    if args.format == "json":
        payload = {
            "ok": True,
            "version": __version__,
            "seed": args.seed,
            "tags": sorted(tags) if tags else None,
            "items": items,
        }
        if distribution is not None:
            payload["stats"] = distribution
        if polish_info is not None:
            payload["polish"] = polish_info
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    for item in items:  # ndjson
        print(json.dumps(item, ensure_ascii=False))
    return 0
