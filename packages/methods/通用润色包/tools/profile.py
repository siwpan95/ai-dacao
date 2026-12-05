#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""profile.py —— 多项目配置（v7.0）

分层：config.base.json（通用） + profiles/<分类>/profile.json（差异） → config.json（生成物）
      stylebook.json 同理：profiles/<分类>/stylebook.json → 根 stylebook.json

为什么这样做：包里 14 个工具都读根 config.json，改它们的读取路径风险大；
        真源放在 profiles/，根文件由本工具生成，工具零改动，换项目一条命令。

用法
    python3 tools/profile.py list                 # 有哪些分类
    python3 tools/profile.py use shushan          # 切到 shushan（生成 config.json / stylebook.json）
    python3 tools/profile.py check                # 校验根配置与 profile 是否同步（退出码 1 = 不同步）
    python3 tools/profile.py new <名字> --book 书名  # 新项目骨架（复制通用项，留空项目项）

命名：小写 + 连字符（spring/hermes 的 profile 惯例），如 shushan、xiuzhen-2。
"""
import os
import sys
import json
import copy
import argparse
import collections
from paths import expand
from paths import D as _D

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASE = os.path.join(ROOT, 'config.base.json')
PROFILES = os.path.join(ROOT, 'profiles')
OD = collections.OrderedDict


def _load(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f, object_pairs_hook=OD)


def list_profiles():
    if not os.path.isdir(PROFILES):
        return []
    return sorted(d for d in os.listdir(PROFILES)
                  if os.path.isfile(os.path.join(PROFILES, d, 'profile.json')))


def deep_merge(base, over):
    """dict 深合并；list 与标量整体替换。"""
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


# 品类必需参数：缺失就拒绝生成 config.json。
# 为什么必填：这些是**品类决策**，不是通用默认。曾经它们住在 config.base.json 里，
# 结果是新品类静默继承蜀山的「每章 3000 字 / 零全角括号 / 六条文风红线」——
# 名义上是通用配置，实际是全品类照抄一本书的规矩。
REQUIRED = ('min_han',)
RECOMMENDED = ('target_han', 'style', 'quality', 'deslop')


def build(name):
    """返回 (config_dict, stylebook_path or None)"""
    pp = os.path.join(PROFILES, name, 'profile.json')
    if not os.path.isfile(pp):
        raise SystemExit('没有这个分类：%s（现有：%s）' % (name, ', '.join(list_profiles()) or '无'))
    base = _load(BASE)
    prof = _load(pp)
    cfg = deep_merge(base, prof)

    # 品类参数校验（2026-12-05）：缺必需项直接拒绝，别让工具的 3000 兜底
    # 悄悄生效 —— 那等于把蜀山的字数标准安到别的品类头上。
    missing = [k for k in REQUIRED if cfg.get(k) in (None, '', [])]
    if missing:
        raise SystemExit(
            '分类 %s 缺必填品类参数：%s\n'
            '  请在 profiles/%s/profile.json 填上再 use。\n'
            '  参考 profiles/_template/profile.json（含各项说明）。'
            % (name, ', '.join(missing), name)
        )
    weak = [k for k in RECOMMENDED if cfg.get(k) in (None, '', [], {})]
    if weak:
        print('提示：%s 未配置建议项 %s —— 相关检查会用保守默认值，建议补齐。'
              % (name, ', '.join(weak)))
    # v8.4：配置里可以写 ${WORKSPACE}/uploads 这类占位，生成时展开成绝对路径
    for k in ('src_dir', 'draft_dir', 'out_dir', 'report_dir', 'upload_script'):
        if isinstance(cfg.get(k), str):
            cfg[k] = expand(cfg[k])
    if isinstance(cfg.get('corpus_dirs'), list):
        cfg['corpus_dirs'] = [expand(x) for x in cfg['corpus_dirs']]
    cfg['_profile'] = name
    cfg['_generated'] = '由 tools/profile.py use %s 生成，勿手改；改 profiles/%s/profile.json' % (name, name)
    sb = os.path.join(PROFILES, name, 'stylebook.json')
    return cfg, (sb if os.path.isfile(sb) else None)


def _clean(d):
    d = copy.deepcopy(d)
    d.pop('_generated', None)
    return d


def cmd_use(name):
    cfg, sb = build(name)
    json.dump(cfg, open(os.path.join(ROOT, 'config.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    if sb:
        data = _load(sb)
        json.dump(data, open(os.path.join(ROOT, 'stylebook.json'), 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=2)
    print('已切到分类：%s' % name)
    print('  书名：%s' % cfg.get('book', ''))
    print('  知识库：%s' % cfg.get('kb_id', ''))
    print('  原稿目录：%s' % cfg.get('src_dir', ''))
    print('  基线档案：%s' % ('profiles/%s/stylebook.json' % name if sb else '（无，用默认）'))


def cmd_check(name=None):
    names = list_profiles()
    if not names:
        print('没有分类')
        return 1
    cur = None
    cfgp = os.path.join(ROOT, 'config.json')
    if os.path.isfile(cfgp):
        cur = _load(cfgp)
        name = name or cur.get('_profile')
    if not name:
        print('根 config.json 没有 _profile 标记；请先 profile.py use <分类>')
        return 1
    want, sb = build(name)
    ok = True
    if cur is None:
        print('缺少 config.json')
        ok = False
    else:
        if _clean(cur) != _clean(want):
            diff = [k for k in set(list(cur.keys()) + list(want.keys()))
                    if _clean(cur).get(k) != _clean(want).get(k)]
            print('配置不同步（%s）：%s' % (name, ', '.join(sorted(diff))))
            ok = False
        if sb:
            rootsb = os.path.join(ROOT, 'stylebook.json')
            if not os.path.isfile(rootsb) or _load(rootsb) != _load(sb):
                print('stylebook.json 与 profiles/%s/stylebook.json 不同步' % name)
                ok = False
    if ok:
        print('配置同步：%s（%d 个分类：%s）' % (name, len(names), ', '.join(names)))
        return 0
    print('修复：python3 tools/profile.py use %s' % name)
    return 1


def cmd_new(name, book=''):
    d = os.path.join(PROFILES, name)
    if os.path.exists(d):
        raise SystemExit('分类已存在：%s' % name)
    os.makedirs(d)
    prof = OD([
        ('_说明', '本分类的项目差异项；通用项不要抄过来，只写不同的。'),
        ('series', ''), ('book', book), ('kb_id', ''),
        ('src_dir', _D('uploads')),
        ('draft_dir', _D('draft')),
        ('out_dir', _D('')),
        ('report_dir', _D('reports')),
        ('deslop', OD([('book_patterns', [])])),
    ])
    json.dump(prof, open(os.path.join(d, 'profile.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('已建骨架：profiles/%s/profile.json（填好 kb_id 与路径后 use %s）' % (name, name))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['list', 'use', 'check', 'new'])
    ap.add_argument('name', nargs='?')
    ap.add_argument('--book', default='')
    a = ap.parse_args()
    if a.cmd == 'list':
        names = list_profiles()
        cur = ''
        if os.path.isfile(os.path.join(ROOT, 'config.json')):
            cur = _load(os.path.join(ROOT, 'config.json')).get('_profile', '')
        for n in names:
            print(('* ' if n == cur else '  ') + n)
        if not names:
            print('（无）')
        return 0
    if a.cmd == 'use':
        if not a.name:
            raise SystemExit('用法：profile.py use <分类>')
        cmd_use(a.name)
        return 0
    if a.cmd == 'check':
        return cmd_check(a.name)
    if a.cmd == 'new':
        if not a.name:
            raise SystemExit('用法：profile.py new <名字> --book 书名')
        cmd_new(a.name, a.book)
        return 0


if __name__ == '__main__':
    sys.exit(main())
