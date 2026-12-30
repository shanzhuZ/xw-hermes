# -*- coding: utf-8 -*-
"""xw_event_direction 建表、入库、查询：严格按《xw业务方向聚合.docx》存业务方向聚合 JSON。

一个任务一条文档，文档 _id = task_id。文档 = 模型产出的 directions
+ 任务头盖章的 task_id / task_title / keyword_list / entity_disambiguation。
同一 task_id 重跑只覆盖自己这条，不会碰到别的任务。
"""

from __future__ import print_function

import argparse
import json
import os
import sys

import requests
import urllib3
import yaml

try:
    from urllib.parse import quote
except ImportError:  # Python 2
    from urllib import quote

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# 内网 ES 不走本机 HTTP 代理，避免代理把 HTTPS 握手掐掉
NO_PROXY = {"http": None, "https": None}

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
STAGE03_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
COMMON_DIR = os.path.join(STAGE03_DIR, "入库脚本", "公共")
QA_SCRIPT_DIR = os.path.join(STAGE03_DIR, "技能", "xw", "xw-03-output-qa", "scripts")
for _path in (COMMON_DIR, QA_SCRIPT_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import event_direction_schema  # noqa: E402
import payload_io  # noqa: E402
import recreate_guard  # noqa: E402
import task_stamp  # noqa: E402

CONFIG_PATH = os.path.join(SCRIPT_DIR, "es_config.yaml")
MAPPING_PATH = os.path.join(SCRIPT_DIR, "mapping.json")
MATERIAL_ROOT = os.path.join(STAGE03_DIR, "素材")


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
    return {
        "base_url": "%s://%s:%s" % (scheme, host, port),
        "username": username,
        "password": password,
        "timeout": (connect_timeout / 1000.0, socket_timeout / 1000.0),
        "index": es.get("index") or "xw_event_direction",
        "host": host,
        "port": port,
        "scheme": scheme,
    }


def es_request(cfg, method, path, body=None, expected=None):
    resp = requests.request(
        method,
        cfg["base_url"] + path,
        data=None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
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
    resp = requests.head(
        cfg["base_url"] + "/" + cfg["index"],
        auth=(cfg["username"], cfg["password"]),
        timeout=cfg["timeout"],
        verify=False,
        proxies=NO_PROXY,
    )
    return resp.status_code == 200


def create_index(cfg, recreate=False):
    recreate_guard.require_recreate_allowed(recreate)
    mapping = load_json(MAPPING_PATH)
    if index_exists(cfg):
        if not recreate:
            print("索引已存在，跳过建表：%s" % cfg["index"])
            return
        es_request(cfg, "DELETE", "/" + cfg["index"], expected=(200,))
        print("已删除旧索引：%s" % cfg["index"])
    es_request(cfg, "PUT", "/" + cfg["index"], mapping, expected=(200,))
    print("已创建索引：%s" % cfg["index"])


def doc_path(cfg, task_id):
    # task_id 可能带空格、冒号，放进 URL 前转义
    return "/%s/_doc/%s" % (cfg["index"], quote(task_id, safe=""))


def material_rules(event_id):
    """从 02 交付取方向名单和 URL；取不到时只做结构校验。"""
    material_dir = os.path.join(MATERIAL_ROOT, event_id)
    try:
        from load_02 import load_delivery, inventory
        _, data = load_delivery(material_dir)
        return inventory(data).get("directions") or [], event_direction_schema.collect_02_urls(data)
    except Exception as exc:
        print("提示：读取 02 交付失败，跳过方向名单和来源对账：%s" % exc)
        return [], None


def event_list_directions(cfg, task_id):
    """读同一任务已入库的事件列表 directions，方向表的 direction_id 顺序以它为准。"""
    path = "/xw_event_list/_doc/%s" % quote(task_id, safe="")
    result = es_request(cfg, "GET", path, expected=(200, 404))
    if not result.get("found"):
        raise RuntimeError("xw_event_list 中还没有该任务，请先入库事件列表再入库方向聚合：%s" % task_id)
    return (result.get("_source") or {}).get("directions") or []


def ensure_mapping(cfg):
    """索引不存在则建；已存在则补齐 mapping.json 中的新字段（ES 只允许追加字段）。"""
    if not index_exists(cfg):
        create_index(cfg, recreate=False)
        return
    props = load_json(MAPPING_PATH)["mappings"]["properties"]
    try:
        es_request(cfg, "PUT", "/%s/_mapping" % cfg["index"], {"properties": props}, expected=(200,))
    except RuntimeError as exc:
        raise recreate_guard.mapping_error(exc)


def ingest_direction(cfg, event_id, task_id, payload):
    task_id = (task_id or "").strip()
    # 任务头必须存在，防止写入没有下发记录的任务；4 个字段按任务头盖章
    stamp = task_stamp.get_task_stamp(task_id)
    if not isinstance(payload, dict):
        raise RuntimeError("业务方向聚合 JSON 必须是对象")
    directions, urls = material_rules(event_id)
    errors, info = event_direction_schema.validate_direction_doc(
        payload, allowed_directions=directions, allowed_urls=urls,
        event_directions=event_list_directions(cfg, task_id),
    )
    if errors:
        raise RuntimeError("业务方向聚合 JSON 不合规，共 %s 处：%s" % (len(errors), "；".join(errors[:20])))
    doc = {
        "task_id": stamp["task_id"],
        # 上游 title 存为 task_title
        "task_title": stamp["title"],
        "keyword_list": stamp["keyword_list"],
        "entity_disambiguation": stamp["entity_disambiguation"],
    }
    doc.update(payload)
    ensure_mapping(cfg)
    es_request(cfg, "PUT", doc_path(cfg, task_id) + "?refresh=true", doc, expected=(200, 201))
    print("已入库：%s  task_id=%s  task_title=%s  index=%s  %s" % (
        event_id, task_id, stamp["title"], cfg["index"], "；".join(info)))


def get_doc(cfg, task_id):
    result = es_request(cfg, "GET", doc_path(cfg, task_id), expected=(200, 404))
    if not result.get("found"):
        raise RuntimeError("xw_event_direction 中没有该任务：%s" % task_id)
    src = result.get("_source") or {}
    print(json.dumps(src, ensure_ascii=False, indent=2))
    return src


def main():
    parser = argparse.ArgumentParser(description="xw_event_direction 建表与入库（按《xw业务方向聚合.docx》）")
    parser.add_argument("command", choices=["create", "ingest", "get"], help="create / ingest / get")
    parser.add_argument("event_id", nargs="?", help="事件简称，ingest 需要，用于读取 02 交付对账")
    parser.add_argument("--task-id", default="", help="上游 task_id，ingest / get 必填，也是文档 _id")
    parser.add_argument("--recreate", action="store_true", help="create 时删除后重建")
    payload_io.add_payload_arguments(parser)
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
            payload = payload_io.payload_from_args(args)
            ingest_direction(cfg, args.event_id, args.task_id, payload)

        # 成功 / 失败都写入 接口\logs\xw03_ingest.YYYY-MM-DD.log
        ingest_log.run_logged("xw_event_direction", args.event_id, args.task_id, _do_ingest)
        return
    if args.command == "get":
        if not args.task_id:
            raise RuntimeError("get 需要 --task-id")
        get_doc(cfg, args.task_id)
        return


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("失败：%s" % exc)
        sys.exit(1)
