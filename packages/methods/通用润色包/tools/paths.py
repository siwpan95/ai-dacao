#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""paths.py —— 路径的唯一来源（v8.4）

以前每个工具都写 os.getcwd() 之外的绝对路径兜底（'/sandbox/workspace/uploads'），
换机器、换沙箱、换工作目录就全错。这里一处定义：

    PACKAGE   = 本包所在目录
    WORKSPACE = 包的上一级（约定：包放在工作区里）
    D(x)      = WORKSPACE/x

配置里的 ${WORKSPACE} / ${PACKAGE} / ~ 由 profile.py 在生成 config.json 时展开；
工具拿到的仍是绝对路径，不需要改调用方式。
"""
import os

PACKAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKSPACE = os.path.dirname(PACKAGE)


def D(x=''):
    return os.path.join(WORKSPACE, x) if x else WORKSPACE


def expand(p):
    """展开 ${WORKSPACE} ${PACKAGE} ~ 与环境变量；相对路径按 WORKSPACE 解。"""
    if not p:
        return p
    p = str(p).replace('${WORKSPACE}', WORKSPACE).replace('$WORKSPACE', WORKSPACE)
    p = p.replace('${PACKAGE}', PACKAGE).replace('$PACKAGE', PACKAGE)
    p = os.path.expandvars(os.path.expanduser(p))
    if not os.path.isabs(p):
        p = os.path.join(WORKSPACE, p)
    return os.path.normpath(p)
