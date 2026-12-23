# -*- coding: utf-8 -*-
"""概要页 JSON 校验：严格按《xw概要页.docx》，只允许文档列出的字段。

质检脚本和 xw_summary_info 入库脚本共用这一份规则。
结构：bill / title / verdict / metrics / overview / relationGraph / alerts。
"""

from __future__ import print_function

import re

from event_list_schema import TASK_FIELDS, _check_fields, _is_day, _is_month

DOC_FIELDS = (
    ("bill", "str", True),
    ("title", "str", True),
    ("verdict", "obj", True),
    ("metrics", "obj_list", True),
    ("overview", "obj", True),
    ("relationGraph", "obj", True),
    ("alerts", "obj_list", True),
)
VERDICT_FIELDS = (
    ("status", "str", True),
    ("detail", "str", True),
)
METRIC_FIELDS = (
    ("label", "str", True),
    ("value", "str", True),
    ("sub", "str", True),
    ("risk", "str", True),
)
OVERVIEW_FIELDS = (
    ("header", "obj", True),
    ("paragraphs", "obj_list", True),
    ("currentNode", "str", True),
)
HEADER_FIELDS = (
    ("time", "str", True),
    ("stage", "str", True),
    ("stars", "str", True),
    ("starCount", "str", True),
    ("importance", "str", True),
    ("directions", "str", True),
)
PARAGRAPH_FIELDS = (
    ("tags", "obj_list", True),
    ("text", "str", True),
    ("highlights", "obj_list0", True),
    ("grip", "str", False),
)
TAG_FIELDS = (
    ("type", "str", True),
    ("label", "str", True),
)
HIGHLIGHT_FIELDS = (
    ("text", "str", True),
    ("type", "str", True),
)
GRAPH_FIELDS = (
    ("columns", "obj_list", True),
    ("legend", "obj_list", True),
    ("metaNote", "str", True),
)
COLUMN_FIELDS = (
    ("id", "str", True),
    ("header", "str", True),
    ("nodes", "obj_list0", True),
)
NODE_FIELDS = (
    ("type", "str", True),
    ("who", "str", True),
    ("doing", "str", True),
    ("time", "str", True),
    ("direction", "str", True),
    ("sub", "str", True),
)
LEGEND_FIELDS = (
    ("type", "str", True),
    ("label", "str", True),
)
ALERT_FIELDS = (
    ("level", "str", True),
    ("badge", "str", True),
    ("text", "str", True),
)

# 文档枚举
METRIC_LABELS = ("阶段", "风险等级", "涉华打击面")
METRIC_RISKS = ("info", "mid", "high")
IMPORTANCE_VALUES = ("高", "中", "低")
# 六阶段段落顺序按文档写作模板：热点、源头、法案、承接、境外影响、国内影响
STAGE_TYPES = ("hotspot", "source", "bill", "carry", "overseas", "domestic")
STAGE_LABELS = ("热点", "源头", "法案", "承接", "境外影响", "国内影响")
HIGHLIGHT_TYPES = ("name", "risk")
COLUMN_IDS = ("col1", "col2", "col3", "col4", "col5")
COLUMN_HEADERS = ("①美国主体", "②中美博弈关键词", "③涉华事项/抓手", "④境外影响·涉华利益", "⑤国内影响·抓手")
# 各列允许的节点类型
COLUMN_NODE_TYPES = (("actor",), ("key",), ("target",), ("impact",), ("impact",))
NODE_TYPES = ("actor", "key", "target", "impact")
ALERT_BADGES = {"critical": ("紧急",), "warning": ("关注",), "info": ("持续", "预测")}

STAR_COUNT_RE = re.compile(r"^\d+星$")
YEAR_RE = re.compile(r"^\d{4}$")
NODE_TIME_PREDICT = "预测"


def _enum(value, allowed, where, errors):
    if isinstance(value, str) and value.strip() and value not in allowed:
        errors.append("%s 只能是 %s: %s" % (where, "、".join(allowed), value))


def _check_node_time(value, where, errors):
    """节点时间可多个用 / 分隔，每段为日期、年月、年份或「预测」。"""
    if not isinstance(value, str) or not value.strip():
        return
    for part in value.split("/"):
        text = part.strip()
        if text == NODE_TIME_PREDICT or _is_day(text) or _is_month(text) or YEAR_RE.match(text):
            continue
        errors.append("%s.time 每段应为 YYYY-MM-DD、YYYY-MM、YYYY 或 预测，多个用 / 分隔: %s" % (where, value))
        return


def _check_verdict(verdict, errors):
    if not _check_fields(verdict, VERDICT_FIELDS, "verdict", errors):
        return
    detail = verdict.get("detail")
    if isinstance(detail, str) and "【事实】" not in detail:
        errors.append("verdict.detail 须用【事实】【推测】分段，缺少【事实】")


def _check_metrics(metrics, errors):
    labels = []
    for index, metric in enumerate(metrics):
        where = "metrics[%s]" % index
        if not _check_fields(metric, METRIC_FIELDS, where, errors):
            continue
        labels.append(metric.get("label"))
        _enum(metric.get("label"), METRIC_LABELS, where + ".label", errors)
        _enum(metric.get("risk"), METRIC_RISKS, where + ".risk", errors)
    if sorted([x for x in labels if isinstance(x, str)]) != sorted(METRIC_LABELS) or len(labels) != len(METRIC_LABELS):
        errors.append("metrics 必须且只能各有一条：%s，实际为 %s" % ("、".join(METRIC_LABELS), "、".join([str(x) for x in labels])))


def _check_overview(overview, errors):
    if not _check_fields(overview, OVERVIEW_FIELDS, "overview", errors):
        return
    header = overview.get("header")
    if _check_fields(header, HEADER_FIELDS, "overview.header", errors):
        _enum(header.get("importance"), IMPORTANCE_VALUES, "overview.header.importance", errors)
        star_count = header.get("starCount")
        if isinstance(star_count, str) and star_count.strip() and not STAR_COUNT_RE.match(star_count.strip()):
            errors.append("overview.header.starCount 应写成「N星」: %s" % star_count)

    paragraphs = overview.get("paragraphs") if isinstance(overview.get("paragraphs"), list) else []
    stage_order = []
    for p_index, para in enumerate(paragraphs):
        where = "overview.paragraphs[%s]" % p_index
        if not _check_fields(para, PARAGRAPH_FIELDS, where, errors):
            continue
        tags = para.get("tags") if isinstance(para.get("tags"), list) else []
        for t_index, tag in enumerate(tags):
            t_where = "%s.tags[%s]" % (where, t_index)
            if not _check_fields(tag, TAG_FIELDS, t_where, errors):
                continue
            t_type = tag.get("type")
            if t_type in STAGE_TYPES:
                expect = STAGE_LABELS[STAGE_TYPES.index(t_type)]
                if tag.get("label") != expect:
                    errors.append("%s.label 应为 %s，实际为 %s" % (t_where, expect, tag.get("label")))
            else:
                _enum(t_type, STAGE_TYPES, t_where + ".type", errors)
        if tags and isinstance(tags[0], dict):
            stage_order.append(tags[0].get("type"))
        text = para.get("text")
        if isinstance(text, str) and "【事实】" not in text:
            errors.append("%s.text 须用【事实】【推测】标注，缺少【事实】" % where)
        highlights = para.get("highlights") if isinstance(para.get("highlights"), list) else []
        for h_index, item in enumerate(highlights):
            h_where = "%s.highlights[%s]" % (where, h_index)
            if _check_fields(item, HIGHLIGHT_FIELDS, h_where, errors):
                _enum(item.get("type"), HIGHLIGHT_TYPES, h_where + ".type", errors)
    if tuple(stage_order) != STAGE_TYPES:
        errors.append("overview.paragraphs 须按六阶段各一段，依次为 %s（取每段第一个 tag），实际为 %s" % (
            "、".join(STAGE_TYPES), "、".join([str(x) for x in stage_order])))


def _check_graph(graph, errors):
    if not _check_fields(graph, GRAPH_FIELDS, "relationGraph", errors):
        return 0
    columns = graph.get("columns") if isinstance(graph.get("columns"), list) else []
    ids = [c.get("id") for c in columns if isinstance(c, dict)]
    if tuple(ids) != COLUMN_IDS:
        errors.append("relationGraph.columns 必须依次为 %s，实际为 %s" % ("、".join(COLUMN_IDS), "、".join([str(x) for x in ids])))
    total = 0
    for c_index, column in enumerate(columns):
        where = "relationGraph.columns[%s]" % c_index
        if not _check_fields(column, COLUMN_FIELDS, where, errors):
            continue
        col_id = column.get("id")
        allowed_types = NODE_TYPES
        if col_id in COLUMN_IDS:
            pos = COLUMN_IDS.index(col_id)
            if column.get("header") != COLUMN_HEADERS[pos]:
                errors.append("%s.header 应为 %s，实际为 %s" % (where, COLUMN_HEADERS[pos], column.get("header")))
            allowed_types = COLUMN_NODE_TYPES[pos]
        nodes = column.get("nodes") if isinstance(column.get("nodes"), list) else []
        for n_index, node in enumerate(nodes):
            n_where = "%s.nodes[%s]" % (where, n_index)
            if not _check_fields(node, NODE_FIELDS, n_where, errors):
                continue
            total += 1
            _enum(node.get("type"), allowed_types, n_where + ".type", errors)
            _check_node_time(node.get("time"), n_where, errors)

    legend = graph.get("legend") if isinstance(graph.get("legend"), list) else []
    legend_types = []
    for l_index, item in enumerate(legend):
        l_where = "relationGraph.legend[%s]" % l_index
        if _check_fields(item, LEGEND_FIELDS, l_where, errors):
            legend_types.append(item.get("type"))
            _enum(item.get("type"), NODE_TYPES, l_where + ".type", errors)
    if sorted([x for x in legend_types if isinstance(x, str)]) != sorted(NODE_TYPES) or len(legend_types) != len(NODE_TYPES):
        errors.append("relationGraph.legend 须对 %s 各写一条，实际为 %s" % ("、".join(NODE_TYPES), "、".join([str(x) for x in legend_types])))
    return total


def _check_alerts(alerts, errors):
    for index, alert in enumerate(alerts):
        where = "alerts[%s]" % index
        if not _check_fields(alert, ALERT_FIELDS, where, errors):
            continue
        level = alert.get("level")
        if level not in ALERT_BADGES:
            _enum(level, tuple(ALERT_BADGES.keys()), where + ".level", errors)
            continue
        _enum(alert.get("badge"), ALERT_BADGES[level], where + ".badge", errors)


def validate_summary_doc(doc, stored=False):
    """
    校验一份概要页 JSON。
    stored：校验已入库文档时为 True，允许任务头盖章的 TASK_FIELDS。
    返回 (errors, info)。
    """
    errors, info = [], []
    extra_allowed = TASK_FIELDS if stored else ()
    if not _check_fields(doc, DOC_FIELDS, "概要页", errors, extra_allowed):
        return errors, info
    if stored and not doc.get("task_id"):
        errors.append("概要页 缺少任务头盖章字段 task_id")

    if isinstance(doc.get("verdict"), dict):
        _check_verdict(doc.get("verdict"), errors)
    metrics = doc.get("metrics") if isinstance(doc.get("metrics"), list) else []
    _check_metrics(metrics, errors)
    if isinstance(doc.get("overview"), dict):
        _check_overview(doc.get("overview"), errors)
    node_total = 0
    if isinstance(doc.get("relationGraph"), dict):
        node_total = _check_graph(doc.get("relationGraph"), errors)
    alerts = doc.get("alerts") if isinstance(doc.get("alerts"), list) else []
    _check_alerts(alerts, errors)

    paragraphs = (doc.get("overview") or {}).get("paragraphs") if isinstance(doc.get("overview"), dict) else []
    info.append("指标 %s 个；段落 %s 段；关系图节点 %s 个；预警 %s 条" % (
        len(metrics), len(paragraphs or []), node_total, len(alerts)))
    return errors, info
