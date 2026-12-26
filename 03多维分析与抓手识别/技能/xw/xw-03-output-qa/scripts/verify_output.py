#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""03 事件列表 JSON 自检（严格按《字段说明.docx》）。

用法：
  python verify_output.py --payload <事件列表.json> --graph <全景图.json> --directions <方向聚合.json> --relation <关系图.json> --entity <实体清单.json> --summary <概要页.json> --material <素材事件目录>

全景图按《数据示例全景图.docx》校验，规则在 入库脚本\\公共\\event_graph_schema.py。
关系图按《关系图字段.docx》校验，规则在 入库脚本\\公共\\event_relation_schema.py。
实体清单按《清单.docx》校验，规则在 入库脚本\\公共\\entity_list_schema.py。
概要页按《xw概要页.docx》校验，规则在 入库脚本\\公共\\summary_info_schema.py。

校验规则与入库脚本 xw_event_list 共用 入库脚本\\公共\\event_list_schema.py：
只允许文档列出的字段、必填与类型、importance 1–5、日期格式、6 个阶段顺序、
元素类型、元素 dir 在 02 方向名单内、各级 elements_count / element_types / directions 与元素一致。
add_date 是入库日期，由入库脚本填当天；这里同样先填当天再校验，模型可以不写。
task_id / task_title / keyword_list / entity_disambiguation 由入库脚本从任务头盖章，模型 JSON 不得自带。
"""
from __future__ import print_function

import argparse
import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

# 源目录：技能\xw\xw-03-output-qa\scripts 往上 4 层是 03 目录；hermes-home 副本找不到时用项目绝对路径
_STAGE03_CANDIDATES = (
    os.path.abspath(os.path.join(SCRIPT_DIR, "..", "..", "..", "..")),
    r"D:\AiProject\xw-hemres\03多维分析与抓手识别",
)
for _stage03 in _STAGE03_CANDIDATES:
    _common = os.path.join(_stage03, "入库脚本", "公共")
    if os.path.isfile(os.path.join(_common, "event_list_schema.py")):
        if _common not in sys.path:
            sys.path.insert(0, _common)
        break

from load_02 import load_delivery, inventory  # noqa: E402
import event_list_schema  # noqa: E402
import event_graph_schema  # noqa: E402
import event_direction_schema  # noqa: E402
import event_relation_schema  # noqa: E402
import entity_list_schema  # noqa: E402
import summary_info_schema  # noqa: E402


def validate_payload(payload, data, inv, search_on=False):
    """校验事件列表 JSON；search_on 保留参数，事件列表不含证据编号，不再区分扩搜编号。"""
    if isinstance(payload, dict):
        payload = dict(payload)
        # 与入库一致：add_date 取当天
        payload["add_date"] = event_list_schema.today_str()
    return event_list_schema.validate_event_doc(
        payload,
        allowed_directions=inv["directions"],
    )


def validate_graph(graph, inv):
    """校验全景图 JSON；fields / relationFields 与入库一致先填固定元说明。"""
    if isinstance(graph, dict):
        graph = event_graph_schema.fill_meta(graph)
    return event_graph_schema.validate_graph_doc(graph, allowed_directions=inv["directions"])


def main():
    parser = argparse.ArgumentParser(description="03 事件列表 JSON 自检")
    parser.add_argument("--payload", required=True, help="事件列表 JSON 路径")
    parser.add_argument("--graph", default="", help="全景图 JSON 路径（按《数据示例全景图.docx》）")
    parser.add_argument("--directions", default="", help="业务方向聚合 JSON 路径（按《xw业务方向聚合.docx》）")
    parser.add_argument("--relation", default="", help="关系图 JSON 路径（按《关系图字段.docx》）")
    parser.add_argument("--entity", default="", help="实体清单 JSON 路径（按《清单.docx》）")
    parser.add_argument("--summary", default="", help="概要页 JSON 路径（按《xw概要页.docx》）")
    parser.add_argument("--material", required=True, help="素材事件目录（含 02交付.json）")
    parser.add_argument("--search-on", action="store_true", help="本轮开启网上扩搜")
    args = parser.parse_args()

    errors, info = [], []
    if not os.path.isfile(args.payload):
        print("[ERR ] 找不到 JSON 文件: %s" % args.payload)
        print("RESULT: FAIL")
        return 1
    try:
        with open(args.payload, encoding="utf-8") as f:
            payload = json.load(f)
    except Exception as exc:
        print("[ERR ] JSON 无法解析: %s" % exc)
        print("RESULT: FAIL")
        return 1
    try:
        payload_src, data = load_delivery(args.material)
        inv = inventory(data)
    except Exception as exc:
        print("[ERR ] 无法读取 02 交付: %s" % exc)
        print("RESULT: FAIL")
        return 1

    info.append("JSON %s" % args.payload)
    info.append("02交付 %s" % payload_src)
    info.append("add_date 入库时取当天 %s" % event_list_schema.today_str())
    info.append("02 方向名单 %s" % "、".join(inv["directions"]))
    more_errors, more_info = validate_payload(payload, data, inv, search_on=args.search_on)
    errors.extend(more_errors)
    info.extend(more_info)

    if args.graph:
        info.append("全景图 JSON %s" % args.graph)
        try:
            with open(args.graph, encoding="utf-8") as f:
                graph = json.load(f)
            g_errors, g_info = validate_graph(graph, inv)
            errors.extend(["全景图：" + e for e in g_errors])
            info.extend(["全景图：" + i for i in g_info])
        except Exception as exc:
            errors.append("全景图 JSON 无法读取或解析: %s" % exc)
    else:
        errors.append("缺少 --graph：全景图 JSON 必须和事件列表一起质检")

    if args.directions:
        info.append("方向聚合 JSON %s" % args.directions)
        try:
            with open(args.directions, encoding="utf-8") as f:
                direction_doc = json.load(f)
            d_errors, d_info = event_direction_schema.validate_direction_doc(
                direction_doc,
                allowed_directions=inv["directions"],
                allowed_urls=event_direction_schema.collect_02_urls(data),
                # direction_id 顺序以同一轮事件列表 directions 为准
                event_directions=payload.get("directions") if isinstance(payload, dict) and isinstance(payload.get("directions"), list) else None,
            )
            errors.extend(["方向聚合：" + e for e in d_errors])
            info.extend(["方向聚合：" + i for i in d_info])
        except Exception as exc:
            errors.append("方向聚合 JSON 无法读取或解析: %s" % exc)
    else:
        errors.append("缺少 --directions：业务方向聚合 JSON 必须和事件列表一起质检")

    if args.relation:
        info.append("关系图 JSON %s" % args.relation)
        try:
            with open(args.relation, encoding="utf-8") as f:
                relation_doc = json.load(f)
            r_errors, r_info = event_relation_schema.validate_relation_doc(
                relation_doc, allowed_directions=inv["directions"]
            )
            errors.extend(["关系图：" + e for e in r_errors])
            info.extend(["关系图：" + i for i in r_info])
        except Exception as exc:
            errors.append("关系图 JSON 无法读取或解析: %s" % exc)
    else:
        errors.append("缺少 --relation：关系图 JSON 必须和事件列表一起质检")

    if args.entity:
        info.append("实体清单 JSON %s" % args.entity)
        try:
            with open(args.entity, encoding="utf-8") as f:
                entity_doc = json.load(f)
            t_errors, t_info = entity_list_schema.validate_entity_doc(
                entity_doc, allowed_directions=inv["directions"]
            )
            errors.extend(["实体清单：" + e for e in t_errors])
            info.extend(["实体清单：" + i for i in t_info])
        except Exception as exc:
            errors.append("实体清单 JSON 无法读取或解析: %s" % exc)
    else:
        errors.append("缺少 --entity：实体清单 JSON 必须和事件列表一起质检")

    if args.summary:
        info.append("概要页 JSON %s" % args.summary)
        try:
            with open(args.summary, encoding="utf-8") as f:
                summary_doc = json.load(f)
            m_errors, m_info = summary_info_schema.validate_summary_doc(summary_doc)
            errors.extend(["概要页：" + e for e in m_errors])
            info.extend(["概要页：" + i for i in m_info])
        except Exception as exc:
            errors.append("概要页 JSON 无法读取或解析: %s" % exc)
    else:
        errors.append("缺少 --summary：概要页 JSON 必须和事件列表一起质检")

    for line in info:
        print("[INFO]", line)
    for e in errors:
        print("[ERR ]", e)
    print("RESULT:", "PASS" if not errors else "FAIL")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
