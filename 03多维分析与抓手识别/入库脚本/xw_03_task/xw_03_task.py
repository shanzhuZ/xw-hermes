# -*- coding: utf-8 -*-
"""xw_03_task 任务头：下发前写入，业务表入库按 task_id 盖章。"""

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

NO_PROXY = {"http": None, "https": None}

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
COMMON_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, "..", "公共"))
if COMMON_DIR not in sys.path:
    sys.path.insert(0, COMMON_DIR)
CONFIG_PATH = os.path.join(SCRIPT_DIR, "es_config.yaml")
MAPPING_PATH = os.path.join(SCRIPT_DIR, "mapping.json")

import recreate_guard  # noqa: E402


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
    index_name = es.get("index") or "xw_03_task"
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


def create_index(cfg=None, recreate=False):
    recreate_guard.require_recreate_allowed(recreate)
    cfg = cfg or load_config()
    mapping = load_json(MAPPING_PATH)
    if index_exists(cfg):
        if not recreate:
            print("索引已存在，跳过建表：%s" % cfg["index"])
            return cfg
        es_request(cfg, "DELETE", "/" + cfg["index"], expected=(200,))
        print("已删除旧索引：%s" % cfg["index"])
    es_request(cfg, "PUT", "/" + cfg["index"], mapping, expected=(200,))
    print("已创建索引：%s" % cfg["index"])
    return cfg


def normalize_task_fields(task_id, title=None, keyword_list=None, entity_disambiguation=None):
    task_id = (task_id or "").strip()
    if not task_id:
        raise RuntimeError("task_id 不能为空")
    if keyword_list is None:
        keyword_list = []
    if not isinstance(keyword_list, list):
        raise RuntimeError("keyword_list 必须是数组")
    if entity_disambiguation is None:
        entity_disambiguation = []
    if not isinstance(entity_disambiguation, (list, dict)):
        raise RuntimeError("entity_disambiguation 必须是数组或对象")
    return {
        "task_id": task_id,
        "title": title or "",
        "keyword_list": keyword_list,
        "entity_disambiguation": entity_disambiguation,
    }


def upsert_task(
    task_id,
    event_id,
    title="",
    keyword_list=None,
    entity_disambiguation=None,
    job_id="",
    gateway_run_id="",
    status="accepted",
    search_enabled=False,
    cfg=None,
):
    """下发前写入或更新任务头。文档 _id = task_id。"""
    cfg = cfg or load_config()
    if not index_exists(cfg):
        create_index(cfg, recreate=False)
    fields = normalize_task_fields(task_id, title, keyword_list, entity_disambiguation)
    event_id = (event_id or "").strip()
    if not event_id:
        raise RuntimeError("event_id 不能为空")
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    existing = get_task(fields["task_id"], cfg=cfg)
    doc = {
        "task_id": fields["task_id"],
        "event_id": event_id,
        "title": fields["title"],
        "keyword_list": fields["keyword_list"],
        "entity_disambiguation": fields["entity_disambiguation"],
        "job_id": job_id or "",
        "gateway_run_id": gateway_run_id or "",
        "status": status or "accepted",
        "search_enabled": bool(search_enabled),
        "updated_at": now,
        "ingest_time": now,
        "created_at": (existing or {}).get("created_at") or now,
    }
    es_request(
        cfg,
        "PUT",
        "/%s/_doc/%s?refresh=true" % (cfg["index"], fields["task_id"]),
        doc,
        expected=(200, 201),
    )
    return doc


def patch_task(task_id, cfg=None, **fields):
    """更新任务头部分字段（状态、gateway_run_id 等）。"""
    cfg = cfg or load_config()
    task_id = (task_id or "").strip()
    if not task_id:
        raise RuntimeError("task_id 不能为空")
    if not get_task(task_id, cfg=cfg):
        raise RuntimeError("xw_03_task 中找不到任务头：%s" % task_id)
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    doc = dict(fields)
    doc["updated_at"] = now
    es_request(
        cfg,
        "POST",
        "/%s/_update/%s?refresh=true" % (cfg["index"], task_id),
        {"doc": doc},
        expected=(200,),
    )
    return get_task(task_id, cfg=cfg)


def get_task(task_id, cfg=None):
    """按 task_id 读取任务头；不存在返回 None。"""
    cfg = cfg or load_config()
    task_id = (task_id or "").strip()
    if not task_id:
        return None
    url = cfg["base_url"] + "/%s/_doc/%s" % (cfg["index"], task_id)
    resp = requests.get(
        url,
        auth=(cfg["username"], cfg["password"]),
        timeout=cfg["timeout"],
        verify=False,
        proxies=NO_PROXY,
    )
    if resp.status_code == 404:
        return None
    if resp.status_code != 200:
        raise RuntimeError("读取任务头失败，HTTP %s：%s" % (resp.status_code, resp.text))
    payload = resp.json()
    return payload.get("_source") or {}


def get_task_stamp(task_id, cfg=None):
    """业务表盖章用：只返回 4 个固定字段。"""
    src = get_task(task_id, cfg=cfg)
    if not src:
        raise RuntimeError("xw_03_task 中找不到任务头：%s" % task_id)
    return normalize_task_fields(
        src.get("task_id") or task_id,
        src.get("title"),
        src.get("keyword_list"),
        src.get("entity_disambiguation"),
    )


def main():
    parser = argparse.ArgumentParser(description="xw_03_task 任务头建表与查询")
    parser.add_argument("command", choices=["create", "get", "upsert"], help="create / get / upsert")
    parser.add_argument("--task-id", default="", help="任务号")
    parser.add_argument("--event-id", default="", help="事件简称")
    parser.add_argument("--title", default="", help="上游标题")
    parser.add_argument("--status", default="accepted", help="任务状态")
    parser.add_argument("--recreate", action="store_true", help="create 时删除后重建")
    args = parser.parse_args()

    cfg = load_config()
    print("ES %s://%s:%s  index=%s" % (cfg["scheme"], cfg["host"], cfg["port"], cfg["index"]))

    if args.command == "create":
        create_index(cfg, recreate=args.recreate)
        return
    if args.command == "get":
        if not args.task_id:
            raise RuntimeError("get 需要 --task-id")
        src = get_task(args.task_id, cfg=cfg)
        if not src:
            raise RuntimeError("任务不存在：%s" % args.task_id)
        print(json.dumps(src, ensure_ascii=False, indent=2))
        return
    if args.command == "upsert":
        if not args.task_id or not args.event_id:
            raise RuntimeError("upsert 需要 --task-id 与 --event-id")
        doc = upsert_task(
            args.task_id,
            args.event_id,
            title=args.title,
            status=args.status,
            cfg=cfg,
        )
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("失败：%s" % exc)
        sys.exit(1)
