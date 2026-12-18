# -*- coding: utf-8 -*-
"""按 task_id 从 xw_03_task 读取盖章字段，供各业务表入库使用。"""

from __future__ import print_function

import json
import os
import sys

# 允许从任意入库脚本目录 import
_HERE = os.path.dirname(os.path.abspath(__file__))
_TASK_DIR = os.path.abspath(os.path.join(_HERE, "..", "xw_03_task"))
if _TASK_DIR not in sys.path:
    sys.path.insert(0, _TASK_DIR)

import xw_03_task as task_mod  # noqa: E402


def get_task_stamp(task_id):
    """返回必须写入业务文档的 4 个字段；查不到则抛错。"""
    task_id = (task_id or "").strip()
    if not task_id:
        raise RuntimeError("缺少 task_id：业务表入库必须按任务头盖章")
    src = task_mod.get_task(task_id)
    if not src:
        raise RuntimeError("xw_03_task 中找不到任务头：%s" % task_id)
    return {
        "task_id": src.get("task_id") or task_id,
        "title": src.get("title") or "",
        "keyword_list": src.get("keyword_list") if isinstance(src.get("keyword_list"), list) else [],
        "entity_disambiguation": src.get("entity_disambiguation")
        if isinstance(src.get("entity_disambiguation"), (list, dict))
        else [],
    }


def apply_stamp(doc, stamp):
    """把任务头 4 字段写入业务文档。"""
    if not isinstance(doc, dict):
        raise RuntimeError("业务文档必须是对象")
    doc["task_id"] = stamp["task_id"]
    doc["title"] = stamp["title"]
    doc["keyword_list"] = list(stamp["keyword_list"] or [])
    # entity_disambiguation 原样透传；ES object 字段可接收 list/dict
    doc["entity_disambiguation"] = stamp["entity_disambiguation"]
    return doc


def stamp_json_preview(stamp):
    """调试打印用。"""
    return json.dumps(stamp, ensure_ascii=False)
