# -*- coding: utf-8 -*-
"""全景图 JSON 校验。

质检脚本和 xw_event_graph 入库脚本共用这一份规则。
结构：title + fields + relationFields + nodes（含 evidence）+ relations。
fields / relationFields 是固定元说明，由脚本统一填写，模型可以不写。
关系 tag 写本条关系性质用语；chinaDirect 入库前转成布尔。
"""

from __future__ import print_function

from event_list_schema import TASK_FIELDS, _check_fields, direction_allowed

GRAPH_FIELDS = (
    ("title", "str", True),
    ("fields", "obj", True),
    ("relationFields", "obj", True),
    ("nodes", "obj_list", True),
    ("relations", "obj_list", True),
)
NODE_FIELDS = (
    ("id", "str", True),
    ("name", "str", True),
    ("kind", "str", True),
    ("chinaDirect", "boolish", True),
    ("directions", "str_list", True),
    ("date", "str", False),
    ("url", "str", False),
    ("blurb", "str", True),
    ("profile", "str", True),
    ("grip", "str", True),
    ("evidence", "obj_list", True),
    ("tag", "str", False),
)
NODE_EVIDENCE_FIELDS = (
    ("step", "str", True),
    ("text", "str", True),
    ("locator", "str", False),
    ("url", "str", False),
)
RELATION_FIELDS = (
    ("from", "str", True),
    ("to", "str", True),
    ("type", "str", True),
    ("state", "str", True),
    ("tag", "str", True),
    ("grip", "str", False),
    ("evidence", "str", True),
)

# 关系所处阶段，与事件列表阶段 name 一致
RELATION_STATES = ("热点", "源头", "法案", "承接", "境外影响", "国内影响")
# 文档第四节元说明，入库时统一写入
FIELDS_META = {
    "id": "节点唯一标识（单实体一节点）",
    "name": "名称",
    "kind": "实体类型",
    "chinaDirect": "是否直接涉华",
    "directions": "该实体涉及的方向标识数组，取值如：美西、媒体、NGO",
    "date": "关键日期或任期",
    "url": "主链接（原文未给则留空）",
    "blurb": "图上短句",
    "profile": "简介",
    "grip": "抓手：该实体在证据链中的具体落点",
    "evidence": "听证/文件内容与出处，step/text/locator/url",
    "tag": "节点自身性质标签（可选）",
}
RELATION_FIELDS_META = {
    "from": "源实体 id",
    "to": "目标实体 id",
    "type": "关系类型，多对多",
    "state": "该关系所处阶段",
    "tag": "关系性质",
    "grip": "该关系对应的抓手（可选）",
    "evidence": "原文句子与脚注号",
}


def _as_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip().lower()
        if text == "true":
            return True
        if text == "false":
            return False
    return value


def fill_meta(doc):
    """fields / relationFields 固定为文档元说明；chinaDirect 字符串转成布尔后再入库。"""
    doc = dict(doc)
    doc["fields"] = dict(FIELDS_META)
    doc["relationFields"] = dict(RELATION_FIELDS_META)
    nodes = []
    for node in doc.get("nodes") or []:
        if isinstance(node, dict):
            node = dict(node)
            if "chinaDirect" in node:
                node["chinaDirect"] = _as_bool(node.get("chinaDirect"))
        nodes.append(node)
    doc["nodes"] = nodes
    return doc


def validate_graph_doc(doc, allowed_directions=None, stored=False):
    """
    校验一份全景图 JSON（先 fill_meta 再调用）。
    allowed_directions：02 方向名单，给了就要求节点 directions 都在名单里。
    stored：校验 ES 里已入库的文档时为 True，允许任务头盖章的 TASK_FIELDS。
    返回 (errors, info)。
    """
    errors, info = [], []
    extra_allowed = TASK_FIELDS if stored else ()
    if not _check_fields(doc, GRAPH_FIELDS, "全景图", errors, extra_allowed):
        return errors, info
    if stored and not doc.get("task_id"):
        errors.append("全景图 缺少任务头盖章字段 task_id")
    for key, meta in (("fields", FIELDS_META), ("relationFields", RELATION_FIELDS_META)):
        if isinstance(doc.get(key), dict) and set(doc.get(key)) != set(meta):
            errors.append("全景图.%s 应为固定元说明，键为 %s" % (key, "、".join(meta)))

    allowed_dirs = set(allowed_directions or [])
    nodes = doc.get("nodes") if isinstance(doc.get("nodes"), list) else []
    node_ids = set()
    china_count = 0
    for n_index, node in enumerate(nodes):
        where = "nodes[%s]" % n_index
        if not _check_fields(node, NODE_FIELDS, where, errors):
            continue
        node_id = node.get("id")
        if isinstance(node_id, str) and node_id.strip():
            if node_id in node_ids:
                errors.append("%s.id 重复: %s（单实体一节点）" % (where, node_id))
            node_ids.add(node_id)
        china_value = _as_bool(node.get("chinaDirect"))
        if china_value is True:
            china_count += 1
        for value in node.get("directions") or []:
            if allowed_dirs and isinstance(value, str) and not direction_allowed(value, allowed_dirs):
                errors.append("%s.directions 不在 02 方向名单中: %s" % (where, value))
        for e_index, ev in enumerate(node.get("evidence") or []):
            _check_fields(ev, NODE_EVIDENCE_FIELDS, "%s.evidence[%s]" % (where, e_index), errors)

    relations = doc.get("relations") if isinstance(doc.get("relations"), list) else []
    linked = set()
    for r_index, rel in enumerate(relations):
        where = "relations[%s]" % r_index
        if not _check_fields(rel, RELATION_FIELDS, where, errors):
            continue
        for end in ("from", "to"):
            value = rel.get(end)
            if isinstance(value, str) and value.strip():
                if value not in node_ids:
                    errors.append("%s.%s 指向不存在的节点 id: %s" % (where, end, value))
                linked.add(value)
        if rel.get("from") and rel.get("from") == rel.get("to"):
            errors.append("%s from 与 to 相同: %s" % (where, rel.get("from")))
        if isinstance(rel.get("state"), str) and rel.get("state") not in RELATION_STATES:
            errors.append("%s.state 只能是 %s: %s" % (where, " / ".join(RELATION_STATES), rel.get("state")))
        # tag 写本条关系的性质用语，不再限定 13 类固定枚举

    isolated = sorted(node_ids - linked)
    if isolated:
        errors.append("以下节点没有任何关系，不能上图: %s" % "、".join(isolated))
    info.append("节点 %s 个（直接涉华 %s 个）；关系 %s 条" % (len(nodes), china_count, len(relations)))
    return errors, info
