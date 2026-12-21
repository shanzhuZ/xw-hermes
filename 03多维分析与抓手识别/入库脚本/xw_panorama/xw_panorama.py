# -*- coding: utf-8 -*-
"""全景视图三张表建表、入库和查询：xw_panorama_node / xw_panorama_edge / xw_panorama_group。

节点上下游由边回填，节点分组名由分组表回填，所以三张表在同一脚本里一次入库。
"""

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


CONFIG_PATH = os.path.join(SCRIPT_DIR, "es_config.yaml")
EVENT_INDEX = "xw_event_hermes"

# 三张表：kind -> (mapping 文件, 主键字段)
TABLES = {
    "group": ("mapping_group.json", "group_id"),
    "node": ("mapping_node.json", "node_id"),
    "edge": ("mapping_edge.json", "edge_id"),
}
TABLE_ORDER = ("group", "node", "edge")

NODE_TYPES = ("person", "org", "bill", "committee", "hearing", "report", "letter", "event")
BACKBONE_TYPES = ("bill", "committee", "hearing")
LAYERS = ("left", "middle", "right")
CLAIM_TYPES = ("事实", "推测", "无法确认")
GRAPH_LABELS = ("官方", "自述", "表态", "待核实")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# 分组没给颜色时按顺序取默认色
DEFAULT_GROUP_COLORS = ["#E8684A", "#5B8FF9", "#5AD8A6", "#F6BD16", "#9270CA", "#6DC8EC", "#FF9D4D", "#269A99"]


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
        "indexes": {
            "node": es.get("index-node") or "xw_panorama_node",
            "edge": es.get("index-edge") or "xw_panorama_edge",
            "group": es.get("index-group") or "xw_panorama_group",
        },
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


def index_exists(cfg, index):
    url = cfg["base_url"] + "/" + index
    resp = requests.head(
        url,
        auth=(cfg["username"], cfg["password"]),
        timeout=cfg["timeout"],
        verify=False,
        proxies=NO_PROXY,
    )
    return resp.status_code == 200


def create_index(cfg, kind, recreate=False):
    index = cfg["indexes"][kind]
    mapping = load_json(os.path.join(SCRIPT_DIR, TABLES[kind][0]))
    if index_exists(cfg, index):
        if not recreate:
            print("索引已存在，跳过建表：%s" % index)
            return
        es_request(cfg, "DELETE", "/" + index, expected=(200,))
        print("已删除旧索引：%s" % index)
    es_request(cfg, "PUT", "/" + index, mapping, expected=(200,))
    print("已创建索引：%s" % index)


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


def _as_bool(value, default):
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "1", "yes", "y", "是")


def _full_node_id(event_id, raw_id):
    # 载荷里可写短编号（如 hr6875），入库统一成 {event_id}_pn_{短编号}
    raw_id = str(raw_id or "").strip()
    if not raw_id:
        return ""
    if raw_id.startswith(event_id + "_"):
        return raw_id
    return "%s_pn_%s" % (event_id, raw_id)


def build_docs(cfg, event_id, task_id, payload):
    if not isinstance(payload, dict):
        raise RuntimeError("入库载荷必须是 JSON 对象")
    payload_event_id = payload.get("event_id") or event_id
    if payload_event_id != event_id:
        raise RuntimeError("入库载荷 event_id 与命令参数不一致：%s" % payload_event_id)
    groups = payload.get("panorama_groups") or []
    nodes = payload.get("panorama_nodes") or []
    edges = payload.get("panorama_edges") or []
    if not isinstance(groups, list) or not groups:
        raise RuntimeError("入库载荷缺少 panorama_groups")
    if not isinstance(nodes, list) or not nodes:
        raise RuntimeError("入库载荷缺少 panorama_nodes")
    if not isinstance(edges, list) or not edges:
        raise RuntimeError("入库载荷缺少 panorama_edges")

    stamp = _stamp_from_task(task_id)
    run_id, event_check_date = load_current_run_id(cfg, event_id, task_id)
    check_date = payload.get("check_date") or event_check_date
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

    def base_doc():
        return {
            "event_id": event_id,
            "task_id": stamp["task_id"],
            "title": stamp["title"],
            "keyword_list": stamp["keyword_list"],
            "entity_disambiguation": stamp["entity_disambiguation"],
            "run_id": run_id,
            "is_current": False,
            "check_date": check_date,
            "ingest_time": now,
        }

    # 1. 分组
    group_docs = []
    group_names = {}
    for index, item in enumerate(groups):
        if not isinstance(item, dict):
            raise RuntimeError("panorama_groups 第 %s 条不是对象" % (index + 1))
        group_code = str(item.get("group_code") or "").strip()
        group_name = str(item.get("group_name") or "").strip()
        if not group_code or not group_name:
            raise RuntimeError("panorama_groups 第 %s 条缺少 group_code / group_name" % (index + 1))
        if group_code in group_names:
            raise RuntimeError("panorama_groups 出现重复 group_code：%s" % group_code)
        group_names[group_code] = group_name
        doc = base_doc()
        doc.update({
            "group_id": "%s_%s" % (event_id, group_code),
            "group_code": group_code,
            "group_name": group_name,
            "group_color": item.get("group_color") or DEFAULT_GROUP_COLORS[index % len(DEFAULT_GROUP_COLORS)],
            "sort_no": int(item.get("sort_no") or (index + 1)),
            "legend_visible": _as_bool(item.get("legend_visible"), True),
            "member_count": 0,
        })
        group_docs.append(doc)

    # 2. 节点
    node_docs = []
    node_map = {}
    for index, item in enumerate(nodes):
        if not isinstance(item, dict):
            raise RuntimeError("panorama_nodes 第 %s 条不是对象" % (index + 1))
        node_id = _full_node_id(event_id, item.get("node_id"))
        node_name = str(item.get("node_name") or "").strip()
        if not node_id or not node_name:
            raise RuntimeError("panorama_nodes 第 %s 条缺少 node_id / node_name" % (index + 1))
        if node_id in node_map:
            raise RuntimeError("panorama_nodes 出现重复 node_id：%s" % node_id)
        node_type = item.get("node_type") or ""
        if node_type not in NODE_TYPES:
            raise RuntimeError(
                "panorama_nodes 第 %s 条 node_type 只能是 %s：%s" % (index + 1, " / ".join(NODE_TYPES), node_type)
            )
        layer = item.get("layer") or ""
        if layer not in LAYERS:
            raise RuntimeError("panorama_nodes 第 %s 条 layer 只能是 left / middle / right：%s" % (index + 1, layer))
        graph_label = item.get("graph_label") or ""
        if graph_label not in GRAPH_LABELS:
            raise RuntimeError(
                "panorama_nodes 第 %s 条 graph_label 只能是 官方 / 自述 / 表态 / 待核实：%s" % (index + 1, graph_label)
            )
        group_code = str(item.get("group_code") or "").strip()
        if group_code and group_code not in group_names:
            raise RuntimeError("panorama_nodes 第 %s 条 group_code 不在 panorama_groups 中：%s" % (index + 1, group_code))
        is_backbone = _as_bool(item.get("is_backbone"), node_type in BACKBONE_TYPES)
        in_group = _as_bool(item.get("in_group"), bool(group_code) and not is_backbone)
        if in_group and not group_code:
            raise RuntimeError("panorama_nodes 第 %s 条 in_group=true 但没有 group_code" % (index + 1))
        doc = base_doc()
        doc.update({
            "node_id": node_id,
            "node_name": node_name,
            "node_type": node_type,
            "node_role": item.get("node_role") or "",
            "layer": layer,
            "group_code": group_code,
            "group_name": group_names.get(group_code, ""),
            "in_group": in_group,
            "is_backbone": is_backbone,
            "sort_no": int(item.get("sort_no") or (index + 1)),
            "summary": item.get("summary") or "",
            "intro": item.get("intro") or "",
            "tags": item.get("tags") or [],
            "entity_id": item.get("entity_id") or "",
            "upstream_ids": [],
            "downstream_ids": [],
            "upstream_names": [],
            "downstream_names": [],
            "source_basis": item.get("source_basis") or "",
            "evidence_ids": item.get("evidence_ids") or [],
            "graph_visible": _as_bool(item.get("graph_visible"), True),
            "graph_label": graph_label,
        })
        node_date = item.get("node_date") or ""
        if DATE_RE.match(node_date):
            doc["node_date"] = node_date
        node_docs.append(doc)
        node_map[node_id] = doc

    # 3. 边
    edge_docs = []
    seen_edges = []
    for index, item in enumerate(edges):
        if not isinstance(item, dict):
            raise RuntimeError("panorama_edges 第 %s 条不是对象" % (index + 1))
        from_id = _full_node_id(event_id, item.get("from_node_id"))
        to_id = _full_node_id(event_id, item.get("to_node_id"))
        if from_id not in node_map or to_id not in node_map:
            raise RuntimeError(
                "panorama_edges 第 %s 条端点不在 panorama_nodes 中：%s -> %s"
                % (index + 1, item.get("from_node_id"), item.get("to_node_id"))
            )
        if from_id == to_id:
            raise RuntimeError("panorama_edges 第 %s 条起点终点相同：%s" % (index + 1, from_id))
        relation_type = str(item.get("relation_type") or "").strip()
        if not relation_type:
            raise RuntimeError("panorama_edges 第 %s 条缺少 relation_type" % (index + 1))
        claim_type = item.get("claim_type") or ""
        if claim_type not in CLAIM_TYPES:
            raise RuntimeError(
                "panorama_edges 第 %s 条 claim_type 只能是 事实 / 推测 / 无法确认：%s" % (index + 1, claim_type)
            )
        graph_label = item.get("graph_label") or ""
        if graph_label not in GRAPH_LABELS:
            raise RuntimeError(
                "panorama_edges 第 %s 条 graph_label 只能是 官方 / 自述 / 表态 / 待核实：%s" % (index + 1, graph_label)
            )
        sort_no = int(item.get("sort_no") or (index + 1))
        edge_id = str(item.get("edge_id") or "").strip() or ("%s_pe_%02d" % (event_id, sort_no))
        if not edge_id.startswith(event_id + "_"):
            edge_id = "%s_pe_%s" % (event_id, edge_id)
        if edge_id in seen_edges:
            raise RuntimeError("panorama_edges 出现重复 edge_id：%s" % edge_id)
        seen_edges.append(edge_id)
        # 待核实的边默认不上图
        graph_visible = _as_bool(item.get("graph_visible"), graph_label != "待核实")
        doc = base_doc()
        doc.update({
            "edge_id": edge_id,
            "sort_no": sort_no,
            "from_node_id": from_id,
            "to_node_id": to_id,
            "from_name": node_map[from_id]["node_name"],
            "to_name": node_map[to_id]["node_name"],
            "relation_type": relation_type,
            "edge_label": item.get("edge_label") or "",
            "flow_value": int(item.get("flow_value") or 1),
            "edge_group": item.get("edge_group") or "",
            "claim_type": claim_type,
            "evidence_ids": item.get("evidence_ids") or [],
            "graph_visible": graph_visible,
            "graph_label": graph_label,
            "relation_id": item.get("relation_id") or "",
        })
        edge_docs.append(doc)
        # 只用上图的边回填节点上下游，避免悬停露出待核实关系
        if graph_visible:
            from_doc = node_map[from_id]
            to_doc = node_map[to_id]
            if to_id not in from_doc["downstream_ids"]:
                from_doc["downstream_ids"].append(to_id)
                from_doc["downstream_names"].append(to_doc["node_name"])
            if from_id not in to_doc["upstream_ids"]:
                to_doc["upstream_ids"].append(from_id)
                to_doc["upstream_names"].append(from_doc["node_name"])

    # 分组成员数只算进圈的节点
    member_counts = {}
    for doc in node_docs:
        if doc["in_group"]:
            member_counts[doc["group_code"]] = member_counts.get(doc["group_code"], 0) + 1
    for doc in group_docs:
        doc["member_count"] = member_counts.get(doc["group_code"], 0)

    return {"group": group_docs, "node": node_docs, "edge": edge_docs}, run_id


def _doc_id(kind, doc):
    return "%s_%s_%s" % (doc["event_id"], doc["run_id"], doc[TABLES[kind][1]])


def bulk_index(cfg, kind, docs):
    index = cfg["indexes"][kind]
    lines = []
    for doc in docs:
        lines.append(json.dumps({"index": {"_index": index, "_id": _doc_id(kind, doc)}}, ensure_ascii=False))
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
        raise RuntimeError("%s 批量写入失败：%s" % (index, json.dumps(result, ensure_ascii=False)[:1000]))
    return [_doc_id(kind, doc) for doc in docs]


def switch_current(cfg, kind, event_id, doc_ids):
    # 先把新批次全部标成当前，再把同事件旧文档改成非当前
    index = cfg["indexes"][kind]
    es_request(
        cfg,
        "POST",
        "/%s/_update_by_query?refresh=true" % index,
        {
            "query": {"ids": {"values": doc_ids}},
            "script": {"source": "ctx._source.is_current = true", "lang": "painless"},
        },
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
        "/%s/_update_by_query?refresh=true" % index,
        query,
        expected=(200,),
    )


def ingest_event(cfg, event_id, task_id, payload):
    for kind in TABLE_ORDER:
        if not index_exists(cfg, cfg["indexes"][kind]):
            create_index(cfg, kind, recreate=False)
    all_docs, run_id = build_docs(cfg, event_id, task_id, payload)
    # 三张表都写成功后再统一切当前，避免只切了一半
    all_ids = {}
    for kind in TABLE_ORDER:
        all_ids[kind] = bulk_index(cfg, kind, all_docs[kind])
    for kind in TABLE_ORDER:
        switch_current(cfg, kind, event_id, all_ids[kind])
    hidden_edges = len([d for d in all_docs["edge"] if not d["graph_visible"]])
    print("已入库：%s  run_id=%s  分组 %s 个  节点 %s 个  边 %s 条（不上图 %s 条）" % (
        event_id,
        run_id,
        len(all_docs["group"]),
        len(all_docs["node"]),
        len(all_docs["edge"]),
        hidden_edges,
    ))


def search_current(cfg, kind, event_id, extra_filters=None, sort_field="sort_no"):
    filters = [
        {"term": {"event_id": event_id}},
        {"term": {"is_current": True}},
    ]
    filters.extend(extra_filters or [])
    body = {
        "query": {"bool": {"filter": filters}},
        "sort": [{sort_field: "asc"}],
        "size": 1000,
    }
    result = es_request(cfg, "POST", "/%s/_search" % cfg["indexes"][kind], body, expected=(200,))
    return [hit.get("_source") or {} for hit in (((result.get("hits") or {}).get("hits")) or [])]


def list_current(cfg, event_id):
    groups = search_current(cfg, "group", event_id)
    nodes = search_current(cfg, "node", event_id)
    edges = search_current(cfg, "edge", event_id)
    print("当前分组 %s 个  节点 %s 个  边 %s 条" % (len(groups), len(nodes), len(edges)))
    for src in groups:
        print("group %s %s 成员 %s %s" % (
            src.get("group_code"), src.get("group_name"), src.get("member_count"), src.get("group_color")))
    layer_counts = {}
    type_counts = {}
    for src in nodes:
        layer_counts[src.get("layer") or ""] = layer_counts.get(src.get("layer") or "", 0) + 1
        type_counts[src.get("node_type") or ""] = type_counts.get(src.get("node_type") or "", 0) + 1
    print("layer %s" % " ".join(["%s=%s" % (k, layer_counts[k]) for k in LAYERS if layer_counts.get(k)]))
    print("node_type %s" % " ".join(["%s=%s" % (k, type_counts[k]) for k in NODE_TYPES if type_counts.get(k)]))
    hidden = len([e for e in edges if not e.get("graph_visible")])
    print("边上图 %s 条，不上图 %s 条" % (len(edges) - hidden, hidden))


def get_current(cfg, event_id, group_code=None):
    # 不传分组：打印全景图；传分组：只看该组节点
    extra = [{"term": {"group_code": group_code}}] if group_code else None
    nodes = search_current(cfg, "node", event_id, extra_filters=extra)
    print("%s 节点 %s 个" % (group_code or "全部", len(nodes)))
    for src in nodes:
        print("%s | %s | %s | %s | 上游:%s | 下游:%s | %s" % (
            src.get("layer") or "",
            src.get("node_name") or "",
            src.get("node_type") or "",
            src.get("group_name") or "-",
            ",".join(src.get("upstream_names") or []),
            ",".join(src.get("downstream_names") or []),
            src.get("graph_label") or "",
        ))
    if group_code:
        return nodes
    edges = search_current(cfg, "edge", event_id)
    print("边 %s 条" % len(edges))
    for src in edges:
        print("%s -> %s | %s | %s | %s%s" % (
            src.get("from_name") or "",
            src.get("to_name") or "",
            src.get("relation_type") or "",
            src.get("claim_type") or "",
            src.get("graph_label") or "",
            "" if src.get("graph_visible") else " | 不上图",
        ))
    return nodes


def main():
    parser = argparse.ArgumentParser(description="xw_panorama_node / edge / group 建表与入库")
    parser.add_argument("command", choices=["create", "ingest", "list", "get"], help="create / ingest / list / get")
    parser.add_argument("event_id", nargs="?", help="事件简称")
    parser.add_argument("group_code", nargs="?", help="get 时可选分组编码")
    parser.add_argument("--task-id", default="", help="上游 task_id，ingest 必填，用于盖章")
    parser.add_argument("--recreate", action="store_true", help="create 时删除后重建")
    _payload_io().add_payload_arguments(parser)
    args = parser.parse_args()

    cfg = load_config()
    print("ES %s://%s:%s  index=%s" % (
        cfg["scheme"], cfg["host"], cfg["port"], ",".join([cfg["indexes"][k] for k in TABLE_ORDER])))

    if args.command == "create":
        for kind in TABLE_ORDER:
            create_index(cfg, kind, recreate=args.recreate)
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
        ingest_log.run_logged("xw_panorama", args.event_id, args.task_id, _do_ingest)
        return
    if args.command == "list":
        if not args.event_id:
            raise RuntimeError("list 需要事件简称，例如 AI_OVERWATCH")
        list_current(cfg, args.event_id)
        return
    if args.command == "get":
        if not args.event_id:
            raise RuntimeError("get 需要事件简称，例如 AI_OVERWATCH")
        get_current(cfg, args.event_id, group_code=args.group_code)
        return


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("失败：%s" % exc)
        sys.exit(1)
