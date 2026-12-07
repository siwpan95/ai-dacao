#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""deliver.py —— 交付说明生成器（v5.5）

借 ima-report 的报告结构：结论先行、数据可追溯、缺口显式、下一步明确。
读最新一份 gate 报告，生成一份交付说明 md；人工只补「本章补了什么」一段。

用法
    python3 tools/deliver.py 341 342            # 打印
    python3 tools/deliver.py 341 342 --write    # 写 reports/交付说明-341-342.md
"""
import os
import sys
import glob
import json
import argparse
import datetime as dt
from paths import D as _D
TZ = dt.timezone(dt.timedelta(hours=8))

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _cfg():
    try:
        return json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))
    except Exception:
        return {}


REPORT_DIR = _cfg().get('report_dir', _D('reports'))
OUT_DIR = REPORT_DIR


def load(chs):
    files = sorted(glob.glob(os.path.join(REPORT_DIR, 'gate-*.json')),
                   key=os.path.getmtime, reverse=True)
    for f in files:
        try:
            d = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        # gate 报告的 ch 字段历史上有三种形态：int 910 / "910" / "ch910"。
        # CLI 这里统一收 int，比较前也统一归一成 int，避免拿 'ch376' 和 376 比永远不中。
        pre = str(_cfg().get('chapter_prefix') or 'ch')
        got = set()
        for r in d.get('rows', []):
            raw = r.get('ch')
            if isinstance(raw, int):
                got.add(raw)
                continue
            s = str(raw).strip()
            digits = s[len(pre):] if pre and s.startswith(pre) else s
            if digits.isdigit():
                got.add(int(digits))
        if set(chs) <= got:
            return f, d
    return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('chs', nargs='+', type=int)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args()
    chs = sorted(a.chs)
    path, d = load(chs)
    if not d:
        print('没找到覆盖 %s 的 gate 报告，先跑：python3 tools/gate.py --start %d --end %d'
              % (chs, chs[0], chs[-1]))
        return 2
    rows = [r for r in d['rows'] if r.get('ch') in chs]
    rows.sort(key=lambda r: r['ch'])
    fails = [r for r in rows if r.get('hard')]
    warns = [(r['ch'], w) for r in rows for w in r.get('warn', [])]
    th = d.get('thresholds', {})
    drift = d.get('drift') or {}

    L = []
    L.append('# 交付说明 · 第%d—%d章' % (chs[0], chs[-1]))
    L.append('')
    L.append('> 生成于 %s ／ 数据源 `%s`' % (dt.datetime.now(TZ).strftime('%Y-%m-%d %H:%M'),
                                          os.path.basename(path)))
    L.append('')
    # 结论先行
    verdict = ('**结论：可交。** %d 章全部通过硬门槛，%d 处软告警已知来源。'
               % (len(rows), len(warns))) if not fails else \
              ('**结论：不可交。** %s 章存在硬门槛失败。'
               % '、'.join(str(r['ch']) for r in fails))
    L.append('## 一句话结论')
    L.append('')
    L.append(verdict)
    L.append('')
    # 数据表
    L.append('## 一、数据')
    L.append('')
    L.append('| 章 | 字数 | 句长 | σ | 段长 | CV | 长句% | 分号/千 | 指纹/千 | 保真 | 硬门槛 |')
    L.append('|---|---|---|---|---|---|---|---|---|---|---|')
    # r3 起部分字段会显式写 None（例如 fid 未取到），%f/%d 遇到 None 会抛
    # TypeError。这里统一归一成 0，保证交付说明永远能生成，不因可选字段缺失而崩。
    def _num(v, default=0):
        return default if v is None else v

    for r in rows:
        L.append('| %d | %d | %.1f | %.1f | %.1f | %.2f | %.1f | %.0f | %.1f | %.2f | %s |'
                 % (r['ch'], _num(r['n']), _num(r['mean']), _num(r['sd']), _num(r['avg_p']),
                    _num(r['cv']), _num(r['long25']), _num(r['semi']),
                    _num(r.get('deslop')), _num(r.get('fid')),
                    'PASS' if not r.get('hard') else 'FAIL'))
    L.append('')
    if drift:
        L.append('批次漂移：本批句长 %.1f，上一批 %.1f，变化 %+.1f%%。%s'
                 % (drift.get('cur', 0), drift.get('base', 0), drift.get('drop', 0),
                    '**已触发告警**' if drift.get('warn') else '在正常区间。'))
        L.append('')
    # 补了什么
    L.append('## 二、补了什么（实内容）')
    L.append('')
    L.append('> 人工填写：本章从原稿的哪些"事实句"扩成了场景，补了哪些感官、动作分解、'
             '已有物件的状态。不许写"润色了语言"这类空话。')
    L.append('')
    for ch in chs:
        L.append('- **%d**：' % ch)
    L.append('')
    # 问题
    L.append('## 三、发现的问题')
    L.append('')
    if warns:
        for ch, w in warns:
            L.append('- ch%d：%s' % (ch, w))
    else:
        L.append('- 无软告警。')
    if d.get('cross_dup'):
        L.append('- 跨章重复：%s' % json.dumps(d['cross_dup'], ensure_ascii=False))
    L.append('')
    # 缺口
    L.append('## 四、缺口与待办')
    L.append('')
    L.append('- [信息缺口] 原稿自相矛盾处未统一，按"只报备不改动"处理，见各章情报卡。')
    L.append('- 下一批：第%d、%d章，动笔前先跑 `brief.py`。' % (chs[-1] + 1, chs[-1] + 2))
    L.append('')
    L.append('## 五、复现')
    L.append('')
    L.append('```bash')
    L.append('python3 tools/gate.py --start %d --end %d' % (chs[0], chs[-1]))
    L.append('python3 tools/deliver.py %s' % ' '.join(str(x) for x in chs))
    L.append('```')
    md = '\n'.join(L)
    if a.write:
        p = os.path.join(OUT_DIR, '交付说明-%d-%d.md' % (chs[0], chs[-1]))
        open(p, 'w', encoding='utf-8').write(md)
        print('已写入 %s' % p)
    else:
        print(md)
    return 0


if __name__ == '__main__':
    sys.exit(main())
