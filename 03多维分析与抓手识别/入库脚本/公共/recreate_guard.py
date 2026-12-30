# -*- coding: utf-8 -*-
"""禁止任务执行中删除或重建 ES 索引。

create --recreate 会清空整张表。03 任务只能 ingest，不能自行重建。
运维确需重建时，先设置环境变量 XW03_ALLOW_RECREATE=1。
"""

from __future__ import print_function

import os

ALLOW_ENV = "XW03_ALLOW_RECREATE"
REFUSE_TEXT = (
    "禁止在任务执行中删除或重建索引。create --recreate 会清空整张表，已有数据会全部丢失。"
    "入库失败时只按报错修改 JSON 后重试 ingest，不要执行 create 或 create --recreate。"
    "确需重建时由运维设置环境变量 XW03_ALLOW_RECREATE=1 后再执行。"
)


def recreate_allowed():
    value = (os.environ.get(ALLOW_ENV) or "").strip().lower()
    return value in ("1", "true", "yes")


def require_recreate_allowed(recreate):
    """未授权时拒绝 --recreate。"""
    if not recreate:
        return
    if recreate_allowed():
        return
    raise RuntimeError(REFUSE_TEXT)


def mapping_error(exc):
    """mapping 类型冲突只报错，不提示自行重建。"""
    text = str(exc)
    if (
        "cannot be changed from type" in text
        or "/_mapping" in text
        or "illegal_argument_exception" in text
    ):
        return RuntimeError(
            "索引 mapping 与当前脚本不一致，ES 不能直接改已有字段类型。"
            "已停止入库，现有数据未改动。"
            "禁止执行 create、create --recreate 或删除索引。"
            "请把该报错交给运维处理，不要自行重建。"
            "原始错误：%s" % text
        )
    return exc
