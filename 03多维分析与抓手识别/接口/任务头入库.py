# -*- coding: utf-8 -*-
"""任务头入库：下发 Hermes 之前，把上游 4 字段写入 xw_03_task。"""

from __future__ import print_function

import os
import sys

from 公共 import TASK_SCRIPT_DIR

# 复用入库脚本里的 ES 逻辑，避免接口再抄一套连接代码
if TASK_SCRIPT_DIR not in sys.path:
    sys.path.insert(0, TASK_SCRIPT_DIR)

import xw_03_task as task_mod  # noqa: E402


def extract_task_fields(delivery):
    """从 02 交付取出任务头字段；task_id 必填。"""
    if not isinstance(delivery, dict):
        raise RuntimeError("02 交付不是对象，无法取任务头")
    task_id = str(delivery.get("task_id") or "").strip()
    if not task_id:
        raise RuntimeError("02 交付缺少 task_id")
    title = delivery.get("title")
    if title is None:
        title = ""
    else:
        title = str(title)
    keyword_list = delivery.get("keyword_list")
    if keyword_list is None:
        keyword_list = []
    if not isinstance(keyword_list, list):
        raise RuntimeError("keyword_list 必须是数组")
    entity_disambiguation = delivery.get("entity_disambiguation")
    if entity_disambiguation is None:
        entity_disambiguation = []
    if not isinstance(entity_disambiguation, (list, dict)):
        raise RuntimeError("entity_disambiguation 必须是数组或对象")
    return {
        "task_id": task_id,
        "title": title,
        "keyword_list": keyword_list,
        "entity_disambiguation": entity_disambiguation,
    }


def ensure_task_index():
    """确保任务头索引存在。"""
    task_mod.create_index(recreate=False)


def save_task_header(event_id, delivery, job_id="", search_enabled=False, status="accepted"):
    """
    写入任务头到 ES。
    返回写入后的文档（含 task_id 等）。
    """
    fields = extract_task_fields(delivery)
    ensure_task_index()
    return task_mod.upsert_task(
        task_id=fields["task_id"],
        event_id=event_id,
        title=fields["title"],
        keyword_list=fields["keyword_list"],
        entity_disambiguation=fields["entity_disambiguation"],
        job_id=job_id,
        status=status,
        search_enabled=search_enabled,
    )


def bind_gateway_run(task_id, gateway_run_id, status="queued"):
    """网关返回 run_id 后回写任务头。"""
    return task_mod.patch_task(
        task_id,
        gateway_run_id=gateway_run_id or "",
        status=status,
    )


def update_task_status(task_id, status, **extra):
    """任务结束或失败时更新状态。"""
    payload = {"status": status}
    payload.update(extra)
    return task_mod.patch_task(task_id, **payload)


def get_task_header(task_id):
    """按 task_id 读任务头。"""
    return task_mod.get_task(task_id)


def find_task_by_job_id(job_id):
    """按 job_id 反查任务头；没有则 None。"""
    job_id = (job_id or "").strip()
    if not job_id:
        return None
    cfg = task_mod.load_config()
    body = {
        "query": {"term": {"job_id": job_id}},
        "size": 1,
    }
    result = task_mod.es_request(
        cfg,
        "POST",
        "/%s/_search" % cfg["index"],
        body,
        expected=(200,),
    )
    hits = ((result.get("hits") or {}).get("hits")) or []
    if not hits:
        return None
    return hits[0].get("_source") or {}
