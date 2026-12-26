# -*- coding: utf-8 -*-
"""业务完成校验：按 task_id 检查事件列表、全景图、业务方向聚合、关系图、实体清单、概要页是否都已入库。

用于网关 completed 之后决定是否写 xw_task_dispatch.state_status=ending。
只认 ES：文档 _id = task_id，且结构按《字段说明.docx》校验通过。
"""

from __future__ import print_function

import os
import sys
import time

from 公共 import POLL_SECONDS, STAGE03
from 任务调度状态 import _es_request, _load_es_config

try:
    from urllib.parse import quote
except ImportError:  # Python 2
    from urllib import quote

_COMMON_DIR = os.path.join(STAGE03, "入库脚本", "公共")
if _COMMON_DIR not in sys.path:
    sys.path.insert(0, _COMMON_DIR)
import event_list_schema  # noqa: E402
import event_graph_schema  # noqa: E402
import event_direction_schema  # noqa: E402
import event_relation_schema  # noqa: E402
import entity_list_schema  # noqa: E402
import summary_info_schema  # noqa: E402

_QA_SCRIPT_DIR = os.path.join(STAGE03, "技能", "xw", "xw-03-output-qa", "scripts")
if _QA_SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _QA_SCRIPT_DIR)
from load_02 import load_delivery, inventory  # noqa: E402

# 校验轮询：默认与网关轮询同间隔，最多约 3 分钟
COMPLETE_CHECK_INTERVAL = int(os.environ.get("XW03_COMPLETE_CHECK_INTERVAL", str(POLL_SECONDS)))
COMPLETE_CHECK_MAX_ROUNDS = int(os.environ.get("XW03_COMPLETE_CHECK_MAX_ROUNDS", "12"))

EVENT_LIST_INDEX = os.environ.get("XW03_EVENT_LIST_INDEX", "xw_event_list")
EVENT_GRAPH_INDEX = os.environ.get("XW03_EVENT_GRAPH_INDEX", "xw_event_graph")
EVENT_DIRECTION_INDEX = os.environ.get("XW03_EVENT_DIRECTION_INDEX", "xw_event_direction")
EVENT_RELATION_INDEX = os.environ.get("XW03_EVENT_RELATION_INDEX", "xw_event_relation")
ENTITY_LIST_INDEX = os.environ.get("XW03_ENTITY_LIST_INDEX", "xw_entity_list")
SUMMARY_INFO_INDEX = os.environ.get("XW03_SUMMARY_INFO_INDEX", "xw_summary_info")


def _check_event_list(cfg, task_id, event_id):
    path = "/%s/_doc/%s" % (EVENT_LIST_INDEX, quote(task_id, safe=""))
    result = _es_request(cfg, "GET", path, None, expected=(200, 404))
    if not result.get("found"):
        return False, "事件列表无本任务文档"
    errors, info = event_list_schema.validate_event_doc(result.get("_source") or {}, stored=True)
    if errors:
        return False, "事件列表结构不合规 %s 处：%s" % (len(errors), "；".join(errors[:5]))
    return True, "事件列表已入库，%s" % "；".join(info)


def _check_event_graph(cfg, task_id, event_id):
    path = "/%s/_doc/%s" % (EVENT_GRAPH_INDEX, quote(task_id, safe=""))
    result = _es_request(cfg, "GET", path, None, expected=(200, 404))
    if not result.get("found"):
        return False, "全景图无本任务文档"
    errors, info = event_graph_schema.validate_graph_doc(result.get("_source") or {}, stored=True)
    if errors:
        return False, "全景图结构不合规 %s 处：%s" % (len(errors), "；".join(errors[:5]))
    return True, "全景图已入库，%s" % "；".join(info)


def _check_event_direction(cfg, task_id, event_id):
    path = "/%s/_doc/%s" % (EVENT_DIRECTION_INDEX, quote(task_id, safe=""))
    result = _es_request(cfg, "GET", path, None, expected=(200, 404))
    if not result.get("found"):
        return False, "方向聚合无本任务文档"
    try:
        _, data = load_delivery(os.path.join(STAGE03, "素材", event_id))
        inv = inventory(data)
        directions = inv.get("directions") or []
        urls = event_direction_schema.collect_02_urls(data)
    except Exception as exc:
        return False, "方向聚合无法读取 02 交付：%s" % exc
    # direction_id 顺序以同一任务事件列表 directions 为准
    list_path = "/%s/_doc/%s" % (EVENT_LIST_INDEX, quote(task_id, safe=""))
    list_result = _es_request(cfg, "GET", list_path, None, expected=(200, 404))
    if not list_result.get("found"):
        return False, "方向聚合无法核对顺序：事件列表无本任务文档"
    errors, info = event_direction_schema.validate_direction_doc(
        result.get("_source") or {},
        allowed_directions=directions,
        stored=True,
        allowed_urls=urls,
        event_directions=(list_result.get("_source") or {}).get("directions") or [],
    )
    if errors:
        return False, "方向聚合结构不合规 %s 处：%s" % (len(errors), "；".join(errors[:5]))
    return True, "方向聚合已入库，%s" % "；".join(info)


def _check_event_relation(cfg, task_id, event_id):
    path = "/%s/_doc/%s" % (EVENT_RELATION_INDEX, quote(task_id, safe=""))
    result = _es_request(cfg, "GET", path, None, expected=(200, 404))
    if not result.get("found"):
        return False, "关系图无本任务文档"
    try:
        _, data = load_delivery(os.path.join(STAGE03, "素材", event_id))
        directions = inventory(data).get("directions") or []
    except Exception as exc:
        return False, "关系图无法读取 02 交付：%s" % exc
    errors, info = event_relation_schema.validate_relation_doc(
        result.get("_source") or {}, stored=True, allowed_directions=directions
    )
    if errors:
        return False, "关系图结构不合规 %s 处：%s" % (len(errors), "；".join(errors[:5]))
    return True, "关系图已入库，%s" % "；".join(info)


def _check_entity_list(cfg, task_id, event_id):
    path = "/%s/_doc/%s" % (ENTITY_LIST_INDEX, quote(task_id, safe=""))
    result = _es_request(cfg, "GET", path, None, expected=(200, 404))
    if not result.get("found"):
        return False, "实体清单无本任务文档"
    try:
        _, data = load_delivery(os.path.join(STAGE03, "素材", event_id))
        directions = inventory(data).get("directions") or []
    except Exception as exc:
        return False, "实体清单无法读取 02 交付：%s" % exc
    errors, info = entity_list_schema.validate_entity_doc(
        result.get("_source") or {},
        allowed_directions=directions,
        stored=True,
    )
    if errors:
        return False, "实体清单结构不合规 %s 处：%s" % (len(errors), "；".join(errors[:5]))
    return True, "实体清单已入库，%s" % "；".join(info)


def _check_summary_info(cfg, task_id, event_id):
    path = "/%s/_doc/%s" % (SUMMARY_INFO_INDEX, quote(task_id, safe=""))
    result = _es_request(cfg, "GET", path, None, expected=(200, 404))
    if not result.get("found"):
        return False, "概要页无本任务文档"
    errors, info = summary_info_schema.validate_summary_doc(result.get("_source") or {}, stored=True)
    if errors:
        return False, "概要页结构不合规 %s 处：%s" % (len(errors), "；".join(errors[:5]))
    return True, "概要页已入库，%s" % "；".join(info)


_CHECKERS = (
    _check_event_list,
    _check_event_graph,
    _check_event_direction,
    _check_event_relation,
    _check_entity_list,
    _check_summary_info,
)


def check_business_complete(task_id, event_id):
    """
    检查事件列表、全景图、业务方向聚合、关系图、实体清单、概要页是否都已按 task_id 入库。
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
    短轮询等待事件列表、全景图、业务方向聚合、关系图、实体清单、概要页入库。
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
    out["error"] = out.get("error") or "事件列表、全景图、方向聚合、关系图、实体清单或概要页未在时限内入库"
    return False, out
