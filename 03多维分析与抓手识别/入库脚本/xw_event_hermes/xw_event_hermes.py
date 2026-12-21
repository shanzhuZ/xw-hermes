# -*- coding: utf-8 -*-
"""xw_event_hermes 建表、入库、列表和详情读取。"""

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
STAGE_CODES = ["hotspot", "source", "bill", "handoff", "overseas", "domestic"]
STAGE_NAMES = ["热点", "源头", "法案", "承接", "境外", "国内"]


def _payload_io():
    common_dir = os.path.join(STAGE03_DIR, "入库脚本", "公共")
    if common_dir not in sys.path:
        sys.path.insert(0, common_dir)
    import payload_io
    return payload_io


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def read_text(path):
    if not os.path.isfile(path):
        return ""
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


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
    index_name = es.get("index") or "xw_event_hermes"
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


def es_request(cfg, method, path, body=None, expected=None):
    url = cfg["base_url"] + path
    headers = {"Content-Type": "application/json"}
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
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


def split_sections(text):
    sections = []
    current_title = ""
    current_lines = []
    for line in text.splitlines():
        if line.startswith("## "):
            if current_title or current_lines:
                sections.append((current_title, "\n".join(current_lines).strip()))
            current_title = line[3:].strip()
            current_lines = []
        else:
            current_lines.append(line)
    if current_title or current_lines:
        sections.append((current_title, "\n".join(current_lines).strip()))
    return sections


def pick_section(sections, keywords):
    for title, body in sections:
        for keyword in keywords:
            if keyword in title:
                return body
    return ""


def drop_empty_numbers(doc):
    for key in ("event_level", "star_score", "star_chart_count"):
        if doc.get(key) is None:
            doc.pop(key, None)
    return doc


def load_02_delivery(event_id):
    path = os.path.join(STAGE03_DIR, "素材", event_id, "02交付.json")
    if not os.path.isfile(path):
        return None
    data = load_json(path)
    return data if isinstance(data, dict) else None


def list_date_of(data):
    if not data:
        return ""
    post = str(((data.get("current_hotspot") or {}).get("post_date") or ""))
    m = re.match(r"(\d{4}-\d{2}-\d{2})", post)
    return m.group(1) if m else ""


def directions_of(data):
    if not data:
        return []
    directions = []
    seen = set()
    for m in data.get("aggregated_materials") or []:
        d = m.get("direction")
        if d and d not in seen:
            seen.add(d)
            directions.append(d)
    for stage in data.get("six_stage_dissection") or []:
        for match in stage.get("nine_direction_matches") or []:
            d = match.get("direction")
            if d and d not in seen:
                seen.add(d)
                directions.append(d)
        for belong in stage.get("belonging_data") or []:
            for d in belong.get("event_direction") or []:
                if d and d not in seen:
                    seen.add(d)
                    directions.append(d)
    return directions


def normalize_stage_summaries(items):
    rows = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        row = dict(item)
        if not row.get("stage"):
            row["stage"] = row.get("stage_name") or row.get("stage_code") or ""
        if not row.get("what_happened"):
            row["what_happened"] = row.get("summary") or ""
        rows.append(row)
    return rows


def normalize_six_results(items):
    rows = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        row = dict(item)
        if not row.get("result_type"):
            row["result_type"] = row.get("title") or ""
        if not row.get("summary"):
            row["summary"] = row.get("content") or ""
        rows.append(row)
    return rows


def require_text(payload, key):
    value = payload.get(key)
    if value is None or str(value).strip() == "":
        raise RuntimeError("入库载荷缺少字段：%s" % key)
    return value


def check_stage_list(items, key):
    if not isinstance(items, list) or len(items) != 6:
        raise RuntimeError("%s 必须固定 6 条" % key)
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise RuntimeError("%s 第 %s 条不是对象" % (key, index + 1))
        if item.get("stage_code") != STAGE_CODES[index]:
            raise RuntimeError("%s 第 %s 条 stage_code 应为 %s" % (key, index + 1, STAGE_CODES[index]))
        if item.get("stage_name") != STAGE_NAMES[index]:
            raise RuntimeError("%s 第 %s 条 stage_name 应为 %s" % (key, index + 1, STAGE_NAMES[index]))
    return items


def next_run_id(cfg, event_id):
    # 每次入库生成新批次，保留历史批次
    day = datetime.now().strftime("%Y%m%d")
    prefix = "%s_%s_" % (event_id, day)
    seq = 1
    if index_exists(cfg):
        body = {
            "query": {"term": {"event_id": event_id}},
            "size": 200,
            "_source": ["run_id"],
        }
        result = es_request(cfg, "POST", "/%s/_search" % cfg["index"], body, expected=(200,))
        hits = (((result.get("hits") or {}).get("hits")) or [])
        for hit in hits:
            run_id = ((hit.get("_source") or {}).get("run_id") or "")
            if run_id.startswith(prefix):
                tail = run_id[len(prefix):]
                if tail.isdigit():
                    seq = max(seq, int(tail) + 1)
    return "%s%02d" % (prefix, seq)


def build_doc(event_id, run_id, task_id, payload):
    if not isinstance(payload, dict):
        raise RuntimeError("入库载荷必须是 JSON 对象")
    stamp = _stamp_from_task(task_id)
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    stage_cards = check_stage_list(payload.get("stage_cards") or [], "stage_cards")
    stage_overviews = check_stage_list(payload.get("stage_overviews") or [], "stage_overviews")
    for card in stage_cards:
        require_text(card, "card_title")
        require_text(card, "card_summary")
    for item in stage_overviews:
        require_text(item, "overview_text")
        claim = item.get("claim_type") or ""
        if claim not in ("事实", "推测", "无法确认"):
            raise RuntimeError("stage_overviews claim_type 只能是 事实 / 推测 / 无法确认：%s" % claim)

    delivery = load_02_delivery(event_id)
    expect_date = list_date_of(delivery)
    list_date = payload.get("list_date") or expect_date
    if expect_date and list_date != expect_date:
        raise RuntimeError("list_date 应为 02 热点日期 %s，实际为 %s" % (expect_date, list_date))
    direction_tags = payload.get("direction_tags") or directions_of(delivery)
    involved_directions = payload.get("involved_directions") or list(direction_tags)
    stage_summaries = normalize_stage_summaries(payload.get("stage_summaries") or [])
    six_results = normalize_six_results(payload.get("six_results") or [])
    for item in stage_summaries:
        for key in ("stage", "what_happened", "actors_actions", "handoff", "handles", "stage_output"):
            if not str(item.get(key) or "").strip():
                raise RuntimeError("stage_summaries 缺少字段：%s" % key)
    for item in six_results:
        if not str(item.get("result_type") or "").strip() or not str(item.get("summary") or "").strip():
            raise RuntimeError("six_results 须含 result_type 和 summary")

    doc = {
        "event_id": payload.get("event_id") or event_id,
        "task_id": stamp["task_id"],
        "title": stamp["title"],
        "keyword_list": stamp["keyword_list"],
        "entity_disambiguation": stamp["entity_disambiguation"],
        "run_id": run_id,
        "is_current": False,
        "check_date": payload.get("check_date"),
        "ingest_time": now,
        "display_title": require_text(payload, "display_title"),
        "event_name": require_text(payload, "event_name"),
        "direction_tags": direction_tags,
        "event_level": payload.get("event_level"),
        "list_date": list_date,
        "time_start": payload.get("time_start"),
        "time_end": payload.get("time_end"),
        "overview_headline": require_text(payload, "overview_headline"),
        "overview_subhead": payload.get("overview_subhead") or "",
        "stage_status": payload.get("stage_status") or "",
        "risk_level": payload.get("risk_level") or "",
        "china_impact_scope": payload.get("china_impact_scope") or "",
        "time_range_text": payload.get("time_range_text") or "",
        "star_score": payload.get("star_score"),
        "star_chart_count": payload.get("star_chart_count"),
        "importance_level": payload.get("importance_level") or "",
        "involved_directions": involved_directions,
        "topic_types": payload.get("topic_types") or [],
        "core_claim": payload.get("core_claim") or "",
        "china_related_targets": payload.get("china_related_targets") or [],
        "direction_count": payload.get("direction_count") or len(direction_tags),
        "handle_count": payload.get("handle_count") or 0,
        "verified_relation_count": payload.get("verified_relation_count") or 0,
        "pending_relation_count": payload.get("pending_relation_count") or 0,
        "report_text": payload.get("report_text") or "",
        "summary_text": payload.get("summary_text") or "",
        "stage_cards": stage_cards,
        "stage_overviews": stage_overviews,
        "stage_summaries": stage_summaries,
        "six_results": six_results,
    }
    if doc["event_id"] != event_id:
        raise RuntimeError("入库载荷 event_id 与命令参数不一致：%s" % doc["event_id"])
    if not payload.get("stage_items"):
        raise RuntimeError("入库载荷缺少 stage_items")
    return drop_empty_numbers(doc)


def switch_current(cfg, event_id, doc_id):
    # 先把新批次标成当前，再把同事件其他文档改成非当前，失败时旧当前批次仍可读取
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
                    {"ids": {"values": [doc_id]}},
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
    run_id = next_run_id(cfg, event_id)
    doc = build_doc(event_id, run_id, task_id, payload)
    doc_id = "%s_%s" % (doc["event_id"], doc["run_id"])
    common_dir = os.path.join(STAGE03_DIR, "入库脚本", "公共")
    if common_dir not in sys.path:
        sys.path.insert(0, common_dir)
    import task_stamp
    # 新批次号下不能已有别的任务的事件文档
    task_stamp.check_run_owner(cfg["index"], run_id, doc["task_id"])
    es_request(
        cfg,
        "PUT",
        "/%s/_doc/%s?refresh=true" % (cfg["index"], doc_id),
        doc,
        expected=(200, 201),
    )
    switch_current(cfg, doc["event_id"], doc_id)
    # 批次号写回任务头，其他业务表只认任务头里的批次号
    task_stamp.set_task_run_id(doc["task_id"], run_id)
    print("已入库：%s  task_id=%s  _id=%s  handle_count=%s  verified=%s  pending=%s" % (
        doc["event_id"],
        doc.get("task_id"),
        doc_id,
        doc.get("handle_count"),
        doc.get("verified_relation_count"),
        doc.get("pending_relation_count"),
    ))


def list_current(cfg):
    body = {
        "query": {"bool": {"filter": [{"term": {"is_current": True}}]}},
        "sort": [{"list_date": "desc"}],
        "_source": [
            "event_id",
            "display_title",
            "event_name",
            "direction_tags",
            "event_level",
            "list_date",
            "run_id",
            "stage_cards",
        ],
        "size": 100,
    }
    result = es_request(cfg, "POST", "/%s/_search" % cfg["index"], body, expected=(200,))
    hits = (((result.get("hits") or {}).get("hits")) or [])
    print("当前事件 %s 条" % len(hits))
    for hit in hits:
        src = hit.get("_source") or {}
        print("%s | %s | %s | 卡片 %s 张" % (
            src.get("event_id"),
            src.get("list_date"),
            src.get("display_title"),
            len(src.get("stage_cards") or []),
        ))
    return hits


def get_current(cfg, event_id):
    body = {
        "query": {
            "bool": {
                "filter": [
                    {"term": {"event_id": event_id}},
                    {"term": {"is_current": True}},
                ]
            }
        },
        "size": 1,
    }
    result = es_request(cfg, "POST", "/%s/_search" % cfg["index"], body, expected=(200,))
    hits = (((result.get("hits") or {}).get("hits")) or [])
    if not hits:
        print("未找到当前事件：%s" % event_id)
        return None
    src = hits[0].get("_source") or {}
    print(json.dumps({
        "event_id": src.get("event_id"),
        "run_id": src.get("run_id"),
        "display_title": src.get("display_title"),
        "overview_headline": src.get("overview_headline"),
        "stage_status": src.get("stage_status"),
        "risk_level": src.get("risk_level"),
        "list_date": src.get("list_date"),
        "stage_cards": len(src.get("stage_cards") or []),
        "stage_overviews": len(src.get("stage_overviews") or []),
        "handle_count": src.get("handle_count"),
        "verified_relation_count": src.get("verified_relation_count"),
        "pending_relation_count": src.get("pending_relation_count"),
        "direction_tags": src.get("direction_tags"),
        "event_level": src.get("event_level"),
        "star_score": src.get("star_score"),
        "ingest_time": src.get("ingest_time"),
        "stage_card_titles": [item.get("card_title") for item in (src.get("stage_cards") or [])],
    }, ensure_ascii=False, indent=2))
    return src


def main():
    parser = argparse.ArgumentParser(description="xw_event_hermes 建表与入库")
    parser.add_argument("command", choices=["create", "ingest", "list", "get"], help="create / ingest / list / get")
    parser.add_argument("event_id", nargs="?", help="事件简称，ingest 和 get 需要")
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
        ingest_log.run_logged("xw_event_hermes", args.event_id, args.task_id, _do_ingest)
        return
    if args.command == "list":
        list_current(cfg)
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
