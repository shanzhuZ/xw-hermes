# -*- coding: utf-8 -*-
"""xw_alert 建表、入库和重点预警查询。"""

from __future__ import print_function

import argparse
import json
import os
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

ALERT_LEVELS = ("紧急", "关注", "持续", "预测")
CLAIM_TYPES = ("事实", "推测", "预测")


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
    index_name = es.get("index") or "xw_alert"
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
    items = payload.get("alerts") or []
    if not isinstance(items, list) or not items:
        raise RuntimeError("入库载荷缺少 alerts")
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
            raise RuntimeError("alerts 第 %s 条不是对象" % (index + 1))
        alert_level = item.get("alert_level") or ""
        if alert_level not in ALERT_LEVELS:
            raise RuntimeError(
                "alerts 第 %s 条 alert_level 只能是 紧急 / 关注 / 持续 / 预测：%s"
                % (index + 1, alert_level)
            )
        claim_type = item.get("claim_type") or ""
        if claim_type not in CLAIM_TYPES:
            raise RuntimeError(
                "alerts 第 %s 条 claim_type 只能是 事实 / 推测 / 预测：%s"
                % (index + 1, claim_type)
            )
        alert_content = item.get("alert_content") or ""
        track_action = item.get("track_action") or ""
        if not alert_content or not track_action:
            raise RuntimeError("alerts 第 %s 条缺少 alert_content 或 track_action" % (index + 1))
        sort_no = item.get("sort_no") or (index + 1)
        alert_id = item.get("alert_id") or ("%s_alert_%02d" % (event_id, int(sort_no)))
        if alert_id in seen_ids:
            raise RuntimeError("alerts 出现重复 alert_id：%s" % alert_id)
        seen_ids.append(alert_id)
        docs.append({
            "alert_id": alert_id,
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
            "alert_level": alert_level,
            "alert_title": item.get("alert_title") or "",
            "alert_content": alert_content,
            "track_action": track_action,
            "evidence_ids": item.get("evidence_ids") or [],
            "claim_type": claim_type,
        })
    return docs, run_id, event_id


def bulk_index(cfg, docs):
    lines = []
    for doc in docs:
        doc_id = "%s_%s_%s" % (doc["event_id"], doc["run_id"], doc["alert_id"])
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
    return ["%s_%s_%s" % (doc["event_id"], doc["run_id"], doc["alert_id"]) for doc in docs]


def switch_current(cfg, event_id, doc_ids):
    # 先把新批次全部标成当前，再把同事件旧预警改成非当前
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
        counts[doc["alert_level"]] = counts.get(doc["alert_level"], 0) + 1
    print("已入库：%s  task_id=%s  run_id=%s  预警 %s 条  %s" % (
        event_id,
        task_id,
        run_id,
        len(docs),
        " ".join(["%s=%s" % (level, counts.get(level, 0)) for level in ALERT_LEVELS if counts.get(level)]),
    ))


def search_current(cfg, event_id):
    body = {
        "query": {
            "bool": {
                "filter": [
                    {"term": {"event_id": event_id}},
                    {"term": {"is_current": True}},
                ]
            }
        },
        "sort": [{"sort_no": "asc"}],
        "size": 200,
    }
    result = es_request(cfg, "POST", "/%s/_search" % cfg["index"], body, expected=(200,))
    return (((result.get("hits") or {}).get("hits")) or [])


def list_current(cfg, event_id):
    hits = search_current(cfg, event_id)
    counts = {}
    for hit in hits:
        src = hit.get("_source") or {}
        level = src.get("alert_level") or ""
        counts[level] = counts.get(level, 0) + 1
    print("当前预警 %s 条" % len(hits))
    for level in ALERT_LEVELS:
        if counts.get(level):
            print("%s %s" % (level, counts.get(level)))
    return hits


def get_current(cfg, event_id):
    hits = search_current(cfg, event_id)
    print("当前预警 %s 条" % len(hits))
    rows = []
    for hit in hits:
        src = hit.get("_source") or {}
        row = {
            "alert_id": src.get("alert_id"),
            "sort_no": src.get("sort_no"),
            "alert_level": src.get("alert_level"),
            "alert_title": src.get("alert_title"),
            "alert_content": src.get("alert_content"),
            "track_action": src.get("track_action"),
            "claim_type": src.get("claim_type"),
            "evidence_ids": src.get("evidence_ids"),
        }
        rows.append(row)
        print("%s | %s | %s | %s" % (
            src.get("sort_no"),
            src.get("alert_level") or "",
            (src.get("alert_title") or src.get("alert_content") or "")[:60],
            src.get("claim_type") or "",
        ))
    return rows


def main():
    parser = argparse.ArgumentParser(description="xw_alert 建表与入库")
    parser.add_argument("command", choices=["create", "ingest", "list", "get"], help="create / ingest / list / get")
    parser.add_argument("event_id", nargs="?", help="事件简称")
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
        ingest_log.run_logged("xw_alert", args.event_id, args.task_id, _do_ingest)
        return
    if args.command == "list":
        if not args.event_id:
            raise RuntimeError("list 需要事件简称，例如 AI_OVERWATCH")
        list_current(cfg, args.event_id)
        return
    if args.command == "get":
        if not args.event_id:
            raise RuntimeError("get 需要事件简称，例如 AI_OVERWATCH")
        get_current(cfg, args.event_id)
        return


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("失败：%s" % exc)
        sys.exit(1)
