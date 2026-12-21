# -*- coding: utf-8 -*-
"""xw_element_item 建表、入库和要素关系清单查询。"""

from __future__ import print_function

import argparse
import json
import os
import re
import sys
from datetime import datetime

import requests
import urllib3
import yaml

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# 内网 ES 不走本机 HTTP 代理，避免代理把 HTTPS 握手掐掉
NO_PROXY = {"http": None, "https": None}

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
STAGE03_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))

def _payload_io():
    common_dir = os.path.join(STAGE03_DIR, "入库脚本", "公共")
    if common_dir not in sys.path:
        sys.path.insert(0, common_dir)
    import payload_io
    return payload_io


def _stamp_from_task(task_id):
    """按 task_id 读取任务头 4 字段；查不到直接失败。"""
    common_dir = os.path.join(STAGE03_DIR, "入库脚本", "公共")
    if common_dir not in sys.path:
        sys.path.insert(0, common_dir)
    import task_stamp
    return task_stamp.get_task_stamp(task_id)


def _ensure_task_mapping(cfg):
    """给已存在索引追加任务头字段 mapping。"""
    props = {
        "task_id": {"type": "keyword"},
        "title": {"type": "text", "fields": {"keyword": {"type": "keyword", "ignore_above": 256}}},
        "keyword_list": {"type": "keyword"},
        "entity_disambiguation": {"type": "object", "enabled": True},
    }
    if not index_exists(cfg):
        return
    try:
        es_request(cfg, "PUT", "/%s/_mapping" % cfg["index"], {"properties": props}, expected=(200,))
    except Exception as exc:
        print("追加 task 字段 mapping 跳过/失败：%s" % exc)

CONFIG_PATH = os.path.join(SCRIPT_DIR, "es_config.yaml")
MAPPING_PATH = os.path.join(SCRIPT_DIR, "mapping.json")
EVENT_INDEX = "xw_event_hermes"

STAGE_CODES = ["hotspot", "source", "bill", "handoff", "overseas", "domestic"]
STAGE_NAME_MAP = {
    "hotspot": "热点",
    "source": "源头",
    "bill": "法案",
    "handoff": "承接",
    "overseas": "境外影响",
    "domestic": "国内影响",
}
ELEMENT_TYPES = ("政治力量", "美国主体", "涉华事项")
CLAIM_TYPES = ("事实", "推测", "无法确认")
GRAPH_LABELS = ("官方", "自述", "表态", "待核实")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    es = raw.get("es") or {}
    host = os.environ.get("ES_LOGIN_HOST") or es.get("host") or "192.168.3.226"
    port = int(os.environ.get("ES_LOGIN_PORT") or es.get("port") or 9201)
    scheme = os.environ.get("ES_LOGIN_SCHEME") or es.get("scheme") or "https"
    username = os.environ.get("ES_LOGIN_USERNAME") or es.get("username") or "elastic"
    password = os.environ.get("ES_LOGIN_PASSWORD") or es.get("password") or ""
    connect_timeout = int(es.get("connect-timeout") or 10000)
    socket_timeout = int(es.get("socket-timeout") or 60000)
    index_name = es.get("index") or "xw_element_item"
    return {
        "base_url": "%s://%s:%s" % (scheme, host, port),
        "username": username,
        "password": password,
        "timeout": (connect_timeout / 1000.0, socket_timeout / 1000.0),
        "index": index_name,
        "host": host,
        "port": port,
        "scheme": scheme,
    }


def es_request(cfg, method, path, body=None, expected=None, raw_body=None, content_type=None):
    url = cfg["base_url"] + path
    headers = {"Content-Type": content_type or "application/json"}
    if raw_body is None:
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    else:
        data = raw_body
    resp = requests.request(
        method,
        url,
        data=data,
        headers=headers,
        auth=(cfg["username"], cfg["password"]),
        timeout=cfg["timeout"],
        verify=False,
        proxies=NO_PROXY,
    )
    if expected is None:
        expected = (200, 201)
    if resp.status_code not in expected:
        raise RuntimeError("ES %s %s 失败，HTTP %s：%s" % (method, path, resp.status_code, resp.text))
    if not resp.text:
        return {}
    try:
        return resp.json()
    except ValueError:
        return {"raw": resp.text}


def index_exists(cfg):
    url = cfg["base_url"] + "/" + cfg["index"]
    resp = requests.head(
        url,
        auth=(cfg["username"], cfg["password"]),
        timeout=cfg["timeout"],
        verify=False,
        proxies=NO_PROXY,
    )
    return resp.status_code == 200


def create_index(cfg, recreate=False):
    mapping = load_json(MAPPING_PATH)
    if index_exists(cfg):
        if not recreate:
            print("索引已存在，跳过建表：%s" % cfg["index"])
            return
        es_request(cfg, "DELETE", "/" + cfg["index"], expected=(200,))
        print("已删除旧索引：%s" % cfg["index"])
    es_request(cfg, "PUT", "/" + cfg["index"], mapping, expected=(200,))
    print("已创建索引：%s" % cfg["index"])




def load_current_run_id(cfg, event_id, task_id):
    # 批次号只认任务头里由事件表回写的 business_run_id，不再取事件表“当前批次”，避免借用别的任务的批次
    common_dir = os.path.join(STAGE03_DIR, "入库脚本", "公共")
    if common_dir not in sys.path:
        sys.path.insert(0, common_dir)
    import task_stamp
    run_id = task_stamp.get_task_run_id(task_id)
    body = {
        "query": {
            "bool": {
                "filter": [
                    {"term": {"event_id": event_id}},
                    {"term": {"run_id": run_id}},
                ]
            }
        },
        "size": 1,
        "_source": ["run_id", "check_date", "task_id"],
    }
    result = es_request(cfg, "POST", "/%s/_search" % EVENT_INDEX, body, expected=(200,))
    hits = (((result.get("hits") or {}).get("hits")) or [])
    if not hits:
        raise RuntimeError("事件表找不到本任务批次 %s，请先入库 xw_event_hermes：%s" % (run_id, event_id))
    src = hits[0].get("_source") or {}
    if (src.get("task_id") or "") != task_id:
        raise RuntimeError("事件表批次 %s 属于任务 %s，不是本任务 %s" % (run_id, src.get("task_id"), task_id))
    # 本表同一批次下不能已有别的任务的数据
    indexes = [cfg["index"]] if cfg.get("index") else list((cfg.get("indexes") or {}).values())
    for index in indexes:
        task_stamp.check_run_owner(index, run_id, task_id)
    return run_id, src.get("check_date")


def build_docs(cfg, event_id, task_id, payload):
    if not isinstance(payload, dict):
        raise RuntimeError("入库载荷必须是 JSON 对象")
    stamp = _stamp_from_task(task_id)
    items = payload.get("element_items") or []
    if not isinstance(items, list) or not items:
        raise RuntimeError("入库载荷缺少 element_items")
    run_id, event_check_date = load_current_run_id(cfg, event_id, task_id)
    check_date = payload.get("check_date") or event_check_date
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    payload_event_id = payload.get("event_id") or event_id
    if payload_event_id != event_id:
        raise RuntimeError("入库载荷 event_id 与命令参数不一致：%s" % payload_event_id)

    docs = []
    seen_ids = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise RuntimeError("element_items 第 %s 条不是对象" % (index + 1))
        stage_code = item.get("stage_code") or ""
        if stage_code not in STAGE_CODES:
            raise RuntimeError("element_items 第 %s 条 stage_code 非法：%s" % (index + 1, stage_code))
        element_type = item.get("element_type") or ""
        if element_type not in ELEMENT_TYPES:
            raise RuntimeError(
                "element_items 第 %s 条 element_type 只能是 政治力量 / 美国主体 / 涉华事项：%s"
                % (index + 1, element_type)
            )
        claim_type = item.get("claim_type") or ""
        if claim_type not in CLAIM_TYPES:
            raise RuntimeError(
                "element_items 第 %s 条 claim_type 只能是 事实 / 推测 / 无法确认：%s"
                % (index + 1, claim_type)
            )
        graph_label = item.get("graph_label") or ""
        if graph_label not in GRAPH_LABELS:
            raise RuntimeError(
                "element_items 第 %s 条 graph_label 只能是 官方 / 自述 / 表态 / 待核实：%s"
                % (index + 1, graph_label)
            )
        subject_name = item.get("subject_name") or ""
        action = item.get("action") or ""
        content = item.get("content") or ""
        if not subject_name or not action or not content:
            raise RuntimeError("element_items 第 %s 条缺少 subject_name / action / content" % (index + 1))
        sort_no = item.get("sort_no") or (index + 1)
        element_id = item.get("element_id") or ("%s_el_%02d" % (event_id, int(sort_no)))
        if element_id in seen_ids:
            raise RuntimeError("element_items 出现重复 element_id：%s" % element_id)
        seen_ids.append(element_id)

        doc = {
            "element_id": element_id,
            "event_id": event_id,
            "task_id": stamp["task_id"],
            "title": stamp["title"],
            "keyword_list": stamp["keyword_list"],
            "entity_disambiguation": stamp["entity_disambiguation"],
            "run_id": run_id,
            "is_current": False,
            "check_date": check_date,
            "ingest_time": now,
            "sort_no": int(sort_no),
            "subject_name": subject_name,
            "subject_subtitle": item.get("subject_subtitle") or "",
            "stage_code": stage_code,
            "stage_name": item.get("stage_name") or STAGE_NAME_MAP.get(stage_code),
            "element_type": element_type,
            "action": action,
            "content": content,
            "direction_tags": item.get("direction_tags") or [],
            "entity_ids": item.get("entity_ids") or [],
            "relation_id": item.get("relation_id") or "",
            "handle_id": item.get("handle_id") or "",
            "evidence_ids": item.get("evidence_ids") or [],
            "claim_type": claim_type,
            "graph_label": graph_label,
        }
        item_time = item.get("item_time") or ""
        if DATE_RE.match(item_time):
            doc["item_time"] = item_time
        item_time_text = item.get("item_time_text") or ""
        if item_time_text:
            doc["item_time_text"] = item_time_text
        elif DATE_RE.match(item_time):
            doc["item_time_text"] = item_time
        # 星级没有正式值时不写入，避免 ES 存 0
        if item.get("star_score") is not None and item.get("star_score") != "":
            doc["star_score"] = int(item.get("star_score"))
        docs.append(doc)
    return docs, run_id, event_id


def bulk_index(cfg, docs):
    lines = []
    for doc in docs:
        doc_id = "%s_%s_%s" % (doc["event_id"], doc["run_id"], doc["element_id"])
        lines.append(json.dumps({"index": {"_index": cfg["index"], "_id": doc_id}}, ensure_ascii=False))
        lines.append(json.dumps(doc, ensure_ascii=False))
    raw_body = ("\n".join(lines) + "\n").encode("utf-8")
    result = es_request(
        cfg,
        "POST",
        "/_bulk?refresh=true",
        raw_body=raw_body,
        content_type="application/x-ndjson",
        expected=(200,),
    )
    if result.get("errors"):
        raise RuntimeError("批量写入失败：%s" % json.dumps(result, ensure_ascii=False)[:1000])
    return ["%s_%s_%s" % (doc["event_id"], doc["run_id"], doc["element_id"]) for doc in docs]


def switch_current(cfg, event_id, doc_ids):
    # 先把新批次全部标成当前，再把同事件旧清单改成非当前
    for doc_id in doc_ids:
        es_request(
            cfg,
            "POST",
            "/%s/_update/%s?refresh=true" % (cfg["index"], doc_id),
            {"doc": {"is_current": True}},
            expected=(200,),
        )
    query = {
        "query": {
            "bool": {
                "filter": [
                    {"term": {"event_id": event_id}},
                    {"term": {"is_current": True}},
                ],
                "must_not": [
                    {"ids": {"values": doc_ids}},
                ],
            }
        },
        "script": {
            "source": "ctx._source.is_current = false",
            "lang": "painless",
        },
    }
    es_request(
        cfg,
        "POST",
        "/%s/_update_by_query?refresh=true" % cfg["index"],
        query,
        expected=(200,),
    )


def ingest_event(cfg, event_id, task_id, payload):
    if not index_exists(cfg):
        create_index(cfg, recreate=False)
    _ensure_task_mapping(cfg)
    docs, run_id, event_id = build_docs(cfg, event_id, task_id, payload)
    doc_ids = bulk_index(cfg, docs)
    switch_current(cfg, event_id, doc_ids)
    counts = {}
    for doc in docs:
        counts[doc["stage_code"]] = counts.get(doc["stage_code"], 0) + 1
    print("已入库：%s  run_id=%s  清单 %s 条  %s" % (
        event_id,
        run_id,
        len(docs),
        " ".join(["%s=%s" % (code, counts.get(code, 0)) for code in STAGE_CODES if counts.get(code)]),
    ))


def search_current(cfg, event_id, direction=None):
    filters = [
        {"term": {"event_id": event_id}},
        {"term": {"is_current": True}},
    ]
    if direction:
        filters.append({"term": {"direction_tags": direction}})
    body = {
        "query": {"bool": {"filter": filters}},
        "sort": [{"item_time": "asc"}, {"sort_no": "asc"}],
        "size": 500,
    }
    result = es_request(cfg, "POST", "/%s/_search" % cfg["index"], body, expected=(200,))
    return (((result.get("hits") or {}).get("hits")) or [])


def list_current(cfg, event_id):
    hits = search_current(cfg, event_id)
    stage_counts = {}
    type_counts = {}
    direction_counts = {}
    for hit in hits:
        src = hit.get("_source") or {}
        stage_counts[src.get("stage_code") or ""] = stage_counts.get(src.get("stage_code") or "", 0) + 1
        type_counts[src.get("element_type") or ""] = type_counts.get(src.get("element_type") or "", 0) + 1
        for tag in (src.get("direction_tags") or []):
            direction_counts[tag] = direction_counts.get(tag, 0) + 1
    print("当前清单 %s 条" % len(hits))
    for code in STAGE_CODES:
        if stage_counts.get(code):
            print("%s %s %s" % (code, STAGE_NAME_MAP.get(code), stage_counts.get(code)))
    for name in ELEMENT_TYPES:
        if type_counts.get(name):
            print("type %s %s" % (name, type_counts.get(name)))
    if direction_counts:
        print("direction_tags %s" % " ".join(["%s=%s" % (k, direction_counts[k]) for k in sorted(direction_counts)]))
    else:
        print("direction_tags 空")
    return hits


def get_current(cfg, event_id, direction=None):
    hits = search_current(cfg, event_id, direction=direction)
    label = direction or "全部"
    print("%s 当前清单 %s 条" % (label, len(hits)))
    rows = []
    for hit in hits:
        src = hit.get("_source") or {}
        row = {
            "element_id": src.get("element_id"),
            "sort_no": src.get("sort_no"),
            "item_time": src.get("item_time"),
            "item_time_text": src.get("item_time_text"),
            "subject_name": src.get("subject_name"),
            "stage_name": src.get("stage_name"),
            "element_type": src.get("element_type"),
            "action": src.get("action"),
            "relation_id": src.get("relation_id"),
            "handle_id": src.get("handle_id"),
            "evidence_ids": src.get("evidence_ids"),
            "claim_type": src.get("claim_type"),
            "graph_label": src.get("graph_label"),
        }
        rows.append(row)
        print("%s | %s | %s | %s | %s | %s" % (
            src.get("item_time_text") or src.get("item_time") or "",
            src.get("subject_name") or "",
            src.get("stage_name") or "",
            src.get("element_type") or "",
            src.get("action") or "",
            ",".join(src.get("evidence_ids") or []),
        ))
    return rows


def main():
    parser = argparse.ArgumentParser(description="xw_element_item 建表与入库")
    parser.add_argument("command", choices=["create", "ingest", "list", "get"], help="create / ingest / list / get")
    parser.add_argument("event_id", nargs="?", help="事件简称")
    parser.add_argument("direction", nargs="?", help="get 时可选方向标签")
    parser.add_argument("--task-id", default="", help="上游 task_id，ingest 必填，用于盖章")
    parser.add_argument("--recreate", action="store_true", help="create 时删除后重建")
    _payload_io().add_payload_arguments(parser)
    args = parser.parse_args()

    cfg = load_config()
    print("ES %s://%s:%s  index=%s" % (cfg["scheme"], cfg["host"], cfg["port"], cfg["index"]))

    if args.command == "create":
        create_index(cfg, recreate=args.recreate)
        return
    if args.command == "ingest":
        if not args.event_id:
            raise RuntimeError("ingest 需要事件简称，例如 AI_OVERWATCH")
        if not args.task_id:
            raise RuntimeError("ingest 需要 --task-id（先由接口写入 xw_03_task）")
        import ingest_log

        def _do_ingest():
            payload = _payload_io().payload_from_args(args)
            ingest_event(cfg, args.event_id, args.task_id, payload)

        # 成功 / 失败 / 被拒都写入 接口\logs\xw03_ingest.YYYY-MM-DD.log
        ingest_log.run_logged("xw_element_item", args.event_id, args.task_id, _do_ingest)
        return
    if args.command == "list":
        if not args.event_id:
            raise RuntimeError("list 需要事件简称，例如 AI_OVERWATCH")
        list_current(cfg, args.event_id)
        return
    if args.command == "get":
        if not args.event_id:
            raise RuntimeError("get 需要事件简称，例如 AI_OVERWATCH")
        get_current(cfg, args.event_id, direction=args.direction)
        return


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("失败：%s" % exc)
        sys.exit(1)
