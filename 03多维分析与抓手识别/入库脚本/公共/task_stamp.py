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


def _ensure_run_mapping(cfg):
    """给已存在的 xw_03_task 追加 business_run_id 字段 mapping（幂等）。"""
    try:
        task_mod.es_request(
            cfg,
            "PUT",
            "/%s/_mapping" % cfg["index"],
            {"properties": {"business_run_id": {"type": "keyword"}}},
            expected=(200,),
        )
    except Exception as exc:
        print("追加 business_run_id mapping 跳过/失败：%s" % exc)


def set_task_run_id(task_id, run_id):
    """事件表入库成功后，把本任务的业务批次号写回任务头。"""
    task_id = (task_id or "").strip()
    run_id = (run_id or "").strip()
    if not task_id or not run_id:
        raise RuntimeError("回写业务批次号需要 task_id 与 run_id")
    cfg = task_mod.load_config()
    _ensure_run_mapping(cfg)
    task_mod.patch_task(task_id, cfg=cfg, business_run_id=run_id)
    return run_id


def get_task_run_id(task_id):
    """按 task_id 取本任务的业务批次号；事件表还没为本任务入库则直接失败。"""
    task_id = (task_id or "").strip()
    if not task_id:
        raise RuntimeError("缺少 task_id：业务表入库必须按任务头取批次号")
    src = task_mod.get_task(task_id)
    if not src:
        raise RuntimeError("xw_03_task 中找不到任务头：%s" % task_id)
    run_id = (src.get("business_run_id") or "").strip()
    if not run_id:
        raise RuntimeError(
            "任务 %s 还没有业务批次号：请先成功入库 xw_event_hermes，再入其他业务表" % task_id
        )
    return run_id


def check_run_owner(index, run_id, task_id):
    """写入前检查：同一批次下不能已有别的任务的文档，防止覆盖别人的数据。"""
    cfg = task_mod.load_config()
    body = {
        "query": {
            "bool": {
                "filter": [{"term": {"run_id": run_id}}],
                "must_not": [{"term": {"task_id": task_id}}],
            }
        },
        "size": 3,
        "_source": ["task_id"],
        "track_total_hits": True,
    }
    result = task_mod.es_request(cfg, "POST", "/%s/_search" % index, body, expected=(200, 404))
    hits = result.get("hits") or {}
    total = hits.get("total")
    if isinstance(total, dict):
        total = total.get("value")
    total = int(total or 0)
    if total > 0:
        others = sorted(set(((h.get("_source") or {}).get("task_id") or "") for h in (hits.get("hits") or [])))
        raise RuntimeError(
            "拒绝写入 %s：批次 %s 下已有其他任务的数据 %s 条（task_id=%s），本任务 %s 不能覆盖"
            % (index, run_id, total, "、".join(others), task_id)
        )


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
