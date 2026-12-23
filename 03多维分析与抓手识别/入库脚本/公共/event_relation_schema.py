# -*- coding: utf-8 -*-
"""关系图 JSON 校验：严格按《关系图字段.docx》，只允许文档列出的字段。

质检脚本和 xw_event_relation 入库脚本共用这一份规则。
结构：nodes 实体节点 + edges 实体关联。
"""

from __future__ import print_function

from event_list_schema import TASK_FIELDS, _check_fields, _is_day, _is_month

DOC_FIELDS = (
    ("nodes", "obj_list", True),
    ("edges", "obj_list", True),
)
NODE_FIELDS = (
    ("id", "str", True),
    ("type", "str", True),
    ("name", "str", True),
    ("desc", "str", True),
    ("country", "str", True),
    ("directions", "str_list", True),
    ("url", "str", True),
    # group 可以是字符串，兼多角色时为数组，单独校验
)
EDGE_FIELDS = (
    ("id", "str", True),
    ("source", "str", True),
    ("target", "str", True),
    ("type", "str", True),
    ("label", "str", True),
    ("date", "str", True),
)

# 文档第四节枚举值
NODE_TYPES = ("人员", "组织", "法案", "报告", "媒体", "企业", "事件", "议题", "影响对象")
NODE_DIRECTIONS = ("美西", "NGO", "媒体", "智库", "企业", "宗教组织", "州地方",
                   "政府机构", "盟友", "反华势力", "境内关联", "社交平台")
NODE_GROUPS = ("提案", "承接", "舆论宣传", "国内数据流出", "资金支持", "人员参与",
               "资源提供", "组织协调", "反对退出", "响应承接", "反华势力介入")
EDGE_TYPES = ("提出", "联署", "支持", "资助", "人员参与", "数据提供", "资源提供",
              "舆论宣传", "组织协调", "反对", "响应承接", "影响", "升级", "执行", "产出")
# 日期不明时文档允许只到月或标「待核」
DATE_PENDING = "待核"


def _check_group(node, where, errors):
    if "group" not in node or node.get("group") is None:
        errors.append("%s 缺少必填字段: group" % where)
        return
    value = node.get("group")
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, list) and value:
        items = value
    else:
        errors.append("%s.group 必须是字符串或非空字符串数组" % where)
        return
    for item in items:
        if not isinstance(item, str) or not item.strip():
            errors.append("%s.group 必须是字符串或非空字符串数组" % where)
        elif item not in NODE_GROUPS:
            errors.append("%s.group 只能是 %s: %s" % (where, "、".join(NODE_GROUPS), item))


def _check_date(value, where, errors):
    if not isinstance(value, str) or not value.strip():
        return
    text = value.strip()
    if text == DATE_PENDING or _is_day(text) or _is_month(text):
        return
    errors.append("%s.date 应为 YYYY-MM-DD、YYYY-MM 或 待核: %s" % (where, text))


def validate_relation_doc(doc, stored=False):
    """
    校验一份关系图 JSON。
    stored：校验已入库文档时为 True，允许任务头盖章的 TASK_FIELDS。
    返回 (errors, info)。
    """
    errors, info = [], []
    extra_allowed = TASK_FIELDS if stored else ()
    if not _check_fields(doc, DOC_FIELDS, "关系图", errors, extra_allowed):
        return errors, info
    if stored and not doc.get("task_id"):
        errors.append("关系图 缺少任务头盖章字段 task_id")

    nodes = doc.get("nodes") if isinstance(doc.get("nodes"), list) else []
    node_ids = set()
    for n_index, node in enumerate(nodes):
        where = "nodes[%s]" % n_index
        if not _check_fields(node, NODE_FIELDS, where, errors, extra_allowed=("group",)):
            continue
        node_id = node.get("id")
        if isinstance(node_id, str) and node_id.strip():
            if node_id in node_ids:
                errors.append("%s.id 重复: %s" % (where, node_id))
            node_ids.add(node_id)
        node_type = node.get("type")
        if isinstance(node_type, str) and node_type.strip() and node_type not in NODE_TYPES:
            errors.append("%s.type 只能是 %s: %s" % (where, "、".join(NODE_TYPES), node_type))
        for value in node.get("directions") or []:
            if isinstance(value, str) and value not in NODE_DIRECTIONS:
                errors.append("%s.directions 只能是 %s: %s" % (where, "、".join(NODE_DIRECTIONS), value))
        _check_group(node, where, errors)

    edges = doc.get("edges") if isinstance(doc.get("edges"), list) else []
    edge_ids = set()
    for e_index, edge in enumerate(edges):
        where = "edges[%s]" % e_index
        if not _check_fields(edge, EDGE_FIELDS, where, errors):
            continue
        edge_id = edge.get("id")
        if isinstance(edge_id, str) and edge_id.strip():
            if edge_id in edge_ids:
                errors.append("%s.id 重复: %s" % (where, edge_id))
            edge_ids.add(edge_id)
        for end in ("source", "target"):
            value = edge.get(end)
            if isinstance(value, str) and value.strip() and value not in node_ids:
                errors.append("%s.%s 指向不存在的节点 id: %s" % (where, end, value))
        edge_type = edge.get("type")
        if isinstance(edge_type, str) and edge_type.strip() and edge_type not in EDGE_TYPES:
            errors.append("%s.type 只能是 %s: %s" % (where, "、".join(EDGE_TYPES), edge_type))
        _check_date(edge.get("date"), where, errors)

    info.append("节点 %s 个；关联 %s 条" % (len(nodes), len(edges)))
    return errors, info
