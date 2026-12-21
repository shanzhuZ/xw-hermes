#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""03 入库载荷自检。

用法：
  python verify_output.py --payload <临时载荷.json> --material <素材事件目录>
  python verify_output.py --payload <临时载荷.json> --material <素材事件目录> --search-on

不再检查输出目录 md / 入库.json / 交接04。正式产出只认 ES，本脚本只校验即将入库的载荷。
"""
from __future__ import print_function

import argparse
import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from load_02 import load_delivery, inventory, list_date_of


def validate_payload(payload, data, inv, search_on=False):
    errors, info = [], []
    if not isinstance(payload, dict):
        return ["入库载荷必须是 JSON 对象"], info

    expect_date = list_date_of(data)
    if expect_date and payload.get("list_date") != expect_date:
        errors.append("list_date 应为 %s，实际为 %s" % (expect_date, payload.get("list_date")))

    dirs = inv["directions"]
    if dirs and set(payload.get("direction_tags") or []) != set(dirs):
        errors.append("direction_tags 应写入 02 方向名单")
    if dirs and set(payload.get("involved_directions") or []) != set(dirs):
        errors.append("involved_directions 应写入 02 方向名单")

    for key in ("display_title", "event_name", "overview_headline"):
        if not str(payload.get(key) or "").strip():
            errors.append("缺少字段: %s" % key)

    stage_codes = ["hotspot", "source", "bill", "handoff", "overseas", "domestic"]
    stage_names = ["热点", "源头", "法案", "承接", "境外", "国内"]
    for list_key in ("stage_cards", "stage_overviews"):
        items = payload.get(list_key)
        if not isinstance(items, list) or len(items) != 6:
            errors.append("%s 必须固定 6 条" % list_key)
            continue
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                errors.append("%s 第 %s 条不是对象" % (list_key, index + 1))
                break
            if item.get("stage_code") != stage_codes[index] or item.get("stage_name") != stage_names[index]:
                errors.append("%s 第 %s 条 stage_code/stage_name 顺序错误" % (list_key, index + 1))
                break

    for item in payload.get("stage_summaries") or []:
        for key in ("stage", "what_happened", "actors_actions", "handoff", "handles", "stage_output"):
            if not str(item.get(key) or "").strip():
                errors.append("stage_summaries 缺少字段: %s" % key)
                break
    if not (payload.get("stage_summaries") or []):
        errors.append("缺少 stage_summaries")

    for item in payload.get("six_results") or []:
        if not str(item.get("result_type") or "").strip() or not str(item.get("summary") or "").strip():
            errors.append("six_results 须含 result_type 和 summary")
            break
    if not (payload.get("six_results") or []):
        errors.append("缺少 six_results")

    allowed_claim = {"事实", "推测", "无法确认"}
    for item in payload.get("stage_overviews") or []:
        if (item.get("claim_type") or "") not in allowed_claim:
            errors.append("stage_overviews claim_type 非法: %s" % item.get("claim_type"))
            break

    mids = inv["mid_set"]
    hotspot_text = []
    stage_items = payload.get("stage_items")
    if not isinstance(stage_items, list) or not stage_items:
        errors.append("stage_items 不能为空")
    else:
        seen_stages = set()
        for item in stage_items:
            if not isinstance(item, dict):
                errors.append("stage_items 含非对象")
                break
            claim = item.get("claim_type") or ""
            if claim not in allowed_claim:
                errors.append("stage_items claim_type 非法: %s" % claim)
                break
            code = item.get("stage_code") or ""
            seen_stages.add(code)
            for eid in item.get("evidence_ids") or []:
                eid = str(eid)
                if eid.startswith("mat_") and eid not in mids:
                    errors.append("stage_items 引用不存在的素材编号: %s" % eid)
                if eid.startswith("S") and not search_on:
                    errors.append("扩搜关闭时 stage_items 不得使用 S 编号: %s" % eid)
            if code == "hotspot":
                hotspot_text.append("%s %s" % (item.get("topic") or "", item.get("content") or ""))
                topic_text = "%s %s" % (item.get("topic") or "", item.get("content") or "")
                if "S.4456" in topic_text and "提出" in topic_text:
                    errors.append("S.4456 这类法案节点不得写入热点弹层")
        missing_stages = [c for c in stage_codes if c not in seen_stages]
        if missing_stages:
            errors.append("stage_items 缺少阶段: %s" % "、".join(missing_stages))
        else:
            info.append("弹层节点 %d 条；六阶段齐" % len(stage_items))
        joined = " ".join(hotspot_text)
        if hotspot_text:
            if "提出" not in joined:
                errors.append("热点弹层缺少主法案提出节点")
            if ("纳入" not in joined) and ("NDAA" not in joined) and ("宣布" not in joined):
                errors.append("热点弹层缺少提案人宣布纳入节点")

    overview_nodes = payload.get("overview_nodes")
    if not isinstance(overview_nodes, list) or not overview_nodes:
        errors.append("overview_nodes 不能为空")
    else:
        allowed_cols = {"us_actor", "keyword", "handle", "overseas", "domestic"}
        allowed_labels = {"官方", "自述", "表态", "待核实"}
        cols = set()
        for idx, item in enumerate(overview_nodes):
            if not isinstance(item, dict):
                errors.append("overview_nodes 第 %s 条不是对象" % (idx + 1))
                break
            code = item.get("column_code") or ""
            if code not in allowed_cols:
                errors.append("overview_nodes column_code 非法: %s" % code)
                break
            cols.add(code)
            label = item.get("graph_label") or ""
            if label not in allowed_labels:
                errors.append("overview_nodes graph_label 非法: %s" % label)
                break
            if not str(item.get("card_title") or "").strip() or not str(item.get("card_summary") or "").strip():
                errors.append("overview_nodes 缺少 card_title 或 card_summary")
                break
        missing_cols = sorted(allowed_cols - cols)
        if missing_cols:
            errors.append("overview_nodes 缺少列: %s" % "、".join(missing_cols))
        else:
            info.append("关系图卡片 %d 张；五列齐全" % len(overview_nodes))

    alerts = payload.get("alerts")
    if not isinstance(alerts, list) or not alerts:
        errors.append("alerts 不能为空")
    else:
        allowed_levels = {"紧急", "关注", "持续", "预测"}
        allowed_claims = {"事实", "推测", "预测"}
        for idx, item in enumerate(alerts):
            if not isinstance(item, dict):
                errors.append("alerts 第 %s 条不是对象" % (idx + 1))
                break
            level = item.get("alert_level") or ""
            if level not in allowed_levels:
                errors.append("alerts alert_level 非法: %s" % level)
                break
            claim = item.get("claim_type") or ""
            if claim not in allowed_claims:
                errors.append("alerts claim_type 非法: %s" % claim)
                break
            if not str(item.get("alert_content") or "").strip() or not str(item.get("track_action") or "").strip():
                errors.append("alerts 缺少 alert_content 或 track_action")
                break
        else:
            info.append("预警 %d 条" % len(alerts))

    element_items = payload.get("element_items")
    if not isinstance(element_items, list) or not element_items:
        errors.append("element_items 不能为空")
    else:
        allowed_stages = set(stage_codes)
        allowed_types = {"政治力量", "美国主体", "涉华事项"}
        allowed_labels = {"官方", "自述", "表态", "待核实"}
        for idx, item in enumerate(element_items):
            if not isinstance(item, dict):
                errors.append("element_items 第 %s 条不是对象" % (idx + 1))
                break
            code = item.get("stage_code") or ""
            if code not in allowed_stages:
                errors.append("element_items stage_code 非法: %s" % code)
                break
            etype = item.get("element_type") or ""
            if etype not in allowed_types:
                errors.append("element_items element_type 非法: %s" % etype)
                break
            claim = item.get("claim_type") or ""
            if claim not in allowed_claim:
                errors.append("element_items claim_type 非法: %s" % claim)
                break
            label = item.get("graph_label") or ""
            if label not in allowed_labels:
                errors.append("element_items graph_label 非法: %s" % label)
                break
            if (
                not str(item.get("subject_name") or "").strip()
                or not str(item.get("action") or "").strip()
                or not str(item.get("content") or "").strip()
            ):
                errors.append("element_items 缺少 subject_name / action / content")
                break
        else:
            info.append("要素清单 %d 条" % len(element_items))

    # 全景视图：分组、节点、边
    allowed_labels = {"官方", "自述", "表态", "待核实"}
    group_codes = set()
    groups = payload.get("panorama_groups")
    if not isinstance(groups, list) or not groups:
        errors.append("panorama_groups 不能为空")
    else:
        for idx, item in enumerate(groups):
            if not isinstance(item, dict):
                errors.append("panorama_groups 第 %s 条不是对象" % (idx + 1))
                break
            code = str(item.get("group_code") or "").strip()
            if not code or not str(item.get("group_name") or "").strip():
                errors.append("panorama_groups 缺少 group_code 或 group_name")
                break
            if code in group_codes:
                errors.append("panorama_groups group_code 重复: %s" % code)
                break
            group_codes.add(code)

    node_ids = set()
    nodes = payload.get("panorama_nodes")
    if not isinstance(nodes, list) or not nodes:
        errors.append("panorama_nodes 不能为空")
    else:
        allowed_node_types = {"person", "org", "bill", "committee", "hearing", "report", "letter", "event"}
        allowed_layers = {"left", "middle", "right"}
        layers = set()
        for idx, item in enumerate(nodes):
            if not isinstance(item, dict):
                errors.append("panorama_nodes 第 %s 条不是对象" % (idx + 1))
                break
            nid = str(item.get("node_id") or "").strip()
            if not nid or not str(item.get("node_name") or "").strip():
                errors.append("panorama_nodes 缺少 node_id 或 node_name")
                break
            if nid in node_ids:
                errors.append("panorama_nodes node_id 重复: %s" % nid)
                break
            node_ids.add(nid)
            if (item.get("node_type") or "") not in allowed_node_types:
                errors.append("panorama_nodes node_type 非法: %s" % item.get("node_type"))
                break
            layer = item.get("layer") or ""
            if layer not in allowed_layers:
                errors.append("panorama_nodes layer 非法: %s" % layer)
                break
            layers.add(layer)
            if (item.get("graph_label") or "") not in allowed_labels:
                errors.append("panorama_nodes graph_label 非法: %s" % item.get("graph_label"))
                break
            gcode = str(item.get("group_code") or "").strip()
            if gcode and gcode not in group_codes:
                errors.append("panorama_nodes group_code 不在 panorama_groups 中: %s" % gcode)
                break
            for eid in item.get("evidence_ids") or []:
                eid = str(eid)
                if eid.startswith("mat_") and eid not in mids:
                    errors.append("panorama_nodes 引用不存在的素材编号: %s" % eid)
                if eid.startswith("S") and not search_on:
                    errors.append("扩搜关闭时 panorama_nodes 不得使用 S 编号: %s" % eid)
        else:
            info.append("全景节点 %d 个；层级 %s" % (len(nodes), "、".join(sorted(layers))))

    edges = payload.get("panorama_edges")
    if not isinstance(edges, list) or not edges:
        errors.append("panorama_edges 不能为空")
    else:
        for idx, item in enumerate(edges):
            if not isinstance(item, dict):
                errors.append("panorama_edges 第 %s 条不是对象" % (idx + 1))
                break
            from_id = str(item.get("from_node_id") or "").strip()
            to_id = str(item.get("to_node_id") or "").strip()
            if from_id not in node_ids or to_id not in node_ids:
                errors.append("panorama_edges 端点不在 panorama_nodes 中: %s -> %s" % (from_id, to_id))
                break
            if from_id == to_id:
                errors.append("panorama_edges 起点终点相同: %s" % from_id)
                break
            if not str(item.get("relation_type") or "").strip():
                errors.append("panorama_edges 缺少 relation_type")
                break
            if (item.get("claim_type") or "") not in allowed_claim:
                errors.append("panorama_edges claim_type 非法: %s" % item.get("claim_type"))
                break
            if (item.get("graph_label") or "") not in allowed_labels:
                errors.append("panorama_edges graph_label 非法: %s" % item.get("graph_label"))
                break
            for eid in item.get("evidence_ids") or []:
                eid = str(eid)
                if eid.startswith("mat_") and eid not in mids:
                    errors.append("panorama_edges 引用不存在的素材编号: %s" % eid)
                if eid.startswith("S") and not search_on:
                    errors.append("扩搜关闭时 panorama_edges 不得使用 S 编号: %s" % eid)
        else:
            hidden = len([e for e in edges if e.get("graph_label") == "待核实"])
            info.append("全景边 %d 条；待核实 %d 条" % (len(edges), hidden))
    if group_codes:
        info.append("群体分组 %d 个" % len(group_codes))

    # 禁止把任务头字段塞进载荷兜底
    for banned in ("task_id", "title", "keyword_list", "entity_disambiguation"):
        if banned in payload and payload.get(banned) not in (None, "", [], {}):
            info.append("提示: 载荷含 %s，入库时仍以 --task-id 盖章为准" % banned)

    return errors, info


def main():
    parser = argparse.ArgumentParser(description="03 入库载荷自检")
    parser.add_argument("--payload", required=True, help="临时入库载荷 JSON 路径")
    parser.add_argument("--material", required=True, help="素材事件目录（含 02交付.json）")
    parser.add_argument("--search-on", action="store_true", help="本轮开启网上扩搜")
    args = parser.parse_args()

    errors, info = [], []
    payload_path = args.payload
    mat_dir = args.material

    if not os.path.isfile(payload_path):
        errors.append("找不到载荷文件: %s" % payload_path)
        for e in errors:
            print("[ERR ]", e)
        print("RESULT: FAIL")
        return 1

    try:
        with open(payload_path, encoding="utf-8") as f:
            payload = json.load(f)
    except Exception as exc:
        errors.append("载荷无法解析: %s" % exc)
        for e in errors:
            print("[ERR ]", e)
        print("RESULT: FAIL")
        return 1

    try:
        payload_src, data = load_delivery(mat_dir)
        inv = inventory(data)
    except Exception as exc:
        errors.append("无法读取 02 交付: %s" % exc)
        for e in errors:
            print("[ERR ]", e)
        print("RESULT: FAIL")
        return 1

    info.append("载荷 %s" % payload_path)
    info.append("02交付 %s" % payload_src)
    info.append("素材总数 %d；按阶段 %s；按方向 %s" % (
        len(inv["materials"]), inv["by_stage"], inv["by_dir"],
    ))
    info.append("方向名单 %s" % "、".join(inv["directions"]))
    info.append("扩搜: %s" % ("开启" if args.search_on else "关闭"))

    more_errors, more_info = validate_payload(payload, data, inv, search_on=args.search_on)
    errors.extend(more_errors)
    info.extend(more_info)

    for line in info:
        print("[INFO]", line)
    for e in errors:
        print("[ERR ]", e)
    print("RESULT:", "PASS" if not errors else "FAIL")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
