# -*- coding: utf-8 -*-
"""业务完成校验：按 task_id 检查八张业务表是否已入库。

用于网关 completed 之后决定是否写 xw_task_dispatch.state_status=ending。
只认 ES，不认产出文件是否齐全。
"""

from __future__ import print_function

import os
import time

from 公共 import POLL_SECONDS
from 任务调度状态 import _es_request, _load_es_config

# 校验轮询：默认与网关轮询同间隔，最多约 3 分钟
COMPLETE_CHECK_INTERVAL = int(os.environ.get("XW03_COMPLETE_CHECK_INTERVAL", str(POLL_SECONDS)))
COMPLETE_CHECK_MAX_ROUNDS = int(os.environ.get("XW03_COMPLETE_CHECK_MAX_ROUNDS", "12"))

STAGE_CODES = ("hotspot", "source", "bill", "handoff", "overseas", "domestic")
COLUMN_CODES = ("us_actor", "keyword", "handle", "overseas", "domestic")

BUSINESS_CHECKS = (
    ("xw_event_hermes", "事件表"),
    ("xw_stage_item", "弹层表"),
    ("xw_overview_node", "关系图表"),
    ("xw_alert", "预警表"),
    ("xw_element_item", "要素清单表"),
    ("xw_panorama_node", "全景节点表"),
    ("xw_panorama_edge", "全景边表"),
    ("xw_panorama_group", "全景分组表"),
)


def _base_filter(task_id, event_id):
    return [
        {"term": {"task_id": task_id}},
        {"term": {"event_id": event_id}},
        {"term": {"is_current": True}},
    ]


def _search(cfg, index, body):
    return _es_request(cfg, "POST", "/%s/_search" % index, body, expected=(200,))


def _hit_total(result):
    hits = result.get("hits") or {}
    total = hits.get("total")
    if isinstance(total, dict):
        return int(total.get("value") or 0)
    return int(total or 0)


def _terms_keys(result, agg_name):
    buckets = (((result.get("aggregations") or {}).get(agg_name) or {}).get("buckets")) or []
    return set([str(item.get("key") or "") for item in buckets if item.get("key") is not None])


def _check_event(cfg, task_id, event_id):
    body = {
        "query": {"bool": {"filter": _base_filter(task_id, event_id)}},
        "size": 0,
        "track_total_hits": True,
    }
    total = _hit_total(_search(cfg, "xw_event_hermes", body))
    if total < 1:
        return False, "事件表无当前文档"
    return True, "事件表 %s 条" % total


def _check_stage(cfg, task_id, event_id):
    body = {
        "query": {"bool": {"filter": _base_filter(task_id, event_id)}},
        "size": 0,
        "track_total_hits": True,
        "aggs": {"codes": {"terms": {"field": "stage_code", "size": 20}}},
    }
    result = _search(cfg, "xw_stage_item", body)
    total = _hit_total(result)
    codes = _terms_keys(result, "codes")
    missing = [code for code in STAGE_CODES if code not in codes]
    if total < 1:
        return False, "弹层表无当前文档"
    if missing:
        return False, "弹层表缺少阶段: %s" % "、".join(missing)
    return True, "弹层表 %s 条，六阶段齐" % total


def _check_overview(cfg, task_id, event_id):
    body = {
        "query": {"bool": {"filter": _base_filter(task_id, event_id)}},
        "size": 0,
        "track_total_hits": True,
        "aggs": {"codes": {"terms": {"field": "column_code", "size": 20}}},
    }
    result = _search(cfg, "xw_overview_node", body)
    total = _hit_total(result)
    codes = _terms_keys(result, "codes")
    missing = [code for code in COLUMN_CODES if code not in codes]
    if total < 1:
        return False, "关系图表无当前文档"
    if missing:
        return False, "关系图表缺少列: %s" % "、".join(missing)
    return True, "关系图表 %s 条，五列齐" % total


def _check_alert(cfg, task_id, event_id):
    body = {
        "query": {"bool": {"filter": _base_filter(task_id, event_id)}},
        "size": 0,
        "track_total_hits": True,
    }
    total = _hit_total(_search(cfg, "xw_alert", body))
    if total < 1:
        return False, "预警表无当前文档"
    return True, "预警表 %s 条" % total


def _check_element(cfg, task_id, event_id):
    body = {
        "query": {"bool": {"filter": _base_filter(task_id, event_id)}},
        "size": 0,
        "track_total_hits": True,
    }
    total = _hit_total(_search(cfg, "xw_element_item", body))
    if total < 1:
        return False, "要素清单表无当前文档"
    return True, "要素清单表 %s 条" % total


def _check_panorama(cfg, task_id, event_id):
    # 全景三张表同一脚本入库，一起校验
    parts = []
    for index, label in (
        ("xw_panorama_node", "全景节点"),
        ("xw_panorama_edge", "全景边"),
        ("xw_panorama_group", "全景分组"),
    ):
        body = {
            "query": {"bool": {"filter": _base_filter(task_id, event_id)}},
            "size": 0,
            "track_total_hits": True,
        }
        total = _hit_total(_search(cfg, index, body))
        if total < 1:
            return False, "%s表无当前文档" % label
        parts.append("%s %s" % (label, total))
    return True, "，".join(parts)


_CHECKERS = (
    _check_event,
    _check_stage,
    _check_overview,
    _check_alert,
    _check_element,
    _check_panorama,
)


def check_business_complete(task_id, event_id):
    """
    检查八张业务表是否已按 task_id 入库。
    返回: (ok: bool, detail: dict)
    """
    task_id = (task_id or "").strip()
    event_id = (event_id or "").strip()
    if not task_id or not event_id:
        return False, {
            "ok": False,
            "error": "完成校验需要 task_id 与 event_id",
            "items": [],
        }

    cfg = _load_es_config()
    items = []
    all_ok = True
    for checker in _CHECKERS:
        try:
            ok, message = checker(cfg, task_id, event_id)
        except Exception as exc:
            ok = False
            message = "校验异常: %s" % exc
        items.append({"ok": ok, "message": message})
        if not ok:
            all_ok = False

    return all_ok, {
        "ok": all_ok,
        "task_id": task_id,
        "event_id": event_id,
        "items": items,
    }


def wait_business_complete(task_id, event_id, interval=None, max_rounds=None):
    """
    短轮询等待业务入库齐套。
    返回: (ok, detail) ；detail 含 attempts。
    """
    interval = COMPLETE_CHECK_INTERVAL if interval is None else int(interval)
    max_rounds = COMPLETE_CHECK_MAX_ROUNDS if max_rounds is None else int(max_rounds)
    if interval < 1:
        interval = 1
    if max_rounds < 1:
        max_rounds = 1

    attempts = []
    last_detail = {}
    for round_no in range(1, max_rounds + 1):
        ok, detail = check_business_complete(task_id, event_id)
        detail = dict(detail)
        detail["attempt"] = round_no
        attempts.append(detail)
        last_detail = detail
        if ok:
            # 必须浅拷贝后再挂 attempts，否则 last_detail 在 attempts 里会自引用，
            # json.dump 报 Circular reference detected，watch_job 误标 failed
            out = dict(last_detail)
            out["attempts"] = attempts
            out["polled"] = True
            return True, out
        if round_no < max_rounds:
            time.sleep(interval)

    out = dict(last_detail)
    out["attempts"] = attempts
    out["polled"] = True
    out["error"] = out.get("error") or "业务表入库未在时限内齐套"
    return False, out
