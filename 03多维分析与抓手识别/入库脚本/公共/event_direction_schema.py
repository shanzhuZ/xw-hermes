# -*- coding: utf-8 -*-
"""业务方向聚合 JSON 校验：严格按《xw业务方向聚合.docx》，只允许文档列出的字段。

质检脚本和 xw_event_direction 入库脚本共用这一份规则。
结构：directions 方向对象 → rows 要素行 → 原文。
"""

from __future__ import print_function

import re

from event_list_schema import ELEMENT_TYPES, TASK_FIELDS, _check_fields, _is_day, _is_month

DIRECTION_FIELDS = (
    ("direction_id", "int", True),
    ("direction_name", "str", True),
    ("direction_star", "int", True),
    ("brief", "str", True),
    ("rows", "obj_list", True),
)
ROW_FIELDS = (
    ("要素", "str", True),
    ("名称", "str", True),
    ("类型", "str", True),
    ("关键词", "str", True),
    ("动作/内容", "str", True),
    ("时间", "str", True),
    ("星级", "int", True),
    ("抓手情况", "str", True),
    ("原文", "obj", True),
)
DOC_FIELDS = (
    ("directions", "obj_list", True),
)

# 脚注号：原文[1]、原文[1][5]、原文[16-17]
FOOTNOTE_RE = re.compile(r"^原文(\[\d+(?:-\d+)?\])+$")
# brief 体例要求出现的固定用语
BRIEF_MARKS = ("共识别", "总体呈", "存在问题", "一是", "抓手", "链条阶段", "方向星级")


def _check_star(value, where, errors):
    if isinstance(value, int) and not isinstance(value, bool) and not (1 <= value <= 5):
        errors.append("%s 取值 1–5，实际为 %s" % (where, value))


def _check_time(value, where, errors):
    # 一行只写一个日期或年月
    if not isinstance(value, str):
        return
    text = value.strip()
    if not text:
        errors.append("%s.时间 不能为空" % where)
        return
    if "；" in text or ";" in text:
        errors.append("%s.时间 只写一个日期，应为 YYYY-MM-DD 或 YYYY-MM: %s" % (where, text))
        return
    if not (_is_day(text) or _is_month(text)):
        errors.append("%s.时间 应为 YYYY-MM-DD 或 YYYY-MM: %s" % (where, text))


def _norm_url(value):
    text = (value or "").strip()
    if text.endswith("/"):
        text = text[:-1]
    return text


def collect_02_urls(data):
    """收集 02 交付里出现的 URL，供 source_id 对账。"""
    urls = set()

    def walk(obj):
        if isinstance(obj, dict):
            for item in obj.values():
                walk(item)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)
        elif isinstance(obj, str):
            text = obj.strip()
            if text.startswith("http://") or text.startswith("https://"):
                urls.add(_norm_url(text))

    walk(data)
    return urls


def _check_brief(brief, name, star, where, errors):
    if not isinstance(brief, str) or not brief.strip():
        return
    text = brief.strip()
    if isinstance(name, str) and name.strip() and not text.startswith(name.strip()):
        errors.append("%s.brief 应以方向名开头: %s" % (where, name))
    for mark in BRIEF_MARKS:
        if mark not in text:
            errors.append("%s.brief 缺少体例用语: %s" % (where, mark))
    if isinstance(star, int) and not isinstance(star, bool):
        expect = "方向星级%s星" % star
        if expect not in text:
            errors.append("%s.brief 应写明 %s" % (where, expect))


def _source_id_ok(value, allowed_urls):
    if not isinstance(value, str):
        return False, "必须是脚注号或 URL"
    text = value.strip()
    if not text:
        return False, "不能为空"
    if FOOTNOTE_RE.match(text):
        return True, ""
    if text.startswith("http://") or text.startswith("https://"):
        if allowed_urls is not None and _norm_url(text) not in allowed_urls:
            return False, "URL 不在本轮 02 交付中: %s" % text
        return True, ""
    return False, "只能是脚注号或 URL，实际为 %s" % text


def _check_source(obj, where, errors, allowed_urls=None):
    if not isinstance(obj, dict):
        return
    extra = sorted([key for key in obj.keys() if key not in ("text", "source_id")])
    if extra:
        errors.append("%s 含文档之外的字段: %s" % (where, "、".join(extra)))
    text = obj.get("text")
    if not isinstance(text, str) or not text.strip():
        errors.append("%s.text 必须是非空字符串" % where)
    source_id = obj.get("source_id")
    if isinstance(source_id, str):
        ok, reason = _source_id_ok(source_id, allowed_urls)
        if not ok:
            errors.append("%s.source_id %s" % (where, reason))
    elif isinstance(source_id, list):
        if not source_id:
            errors.append("%s.source_id 必须是非空字符串或非空字符串数组" % where)
        for item in source_id:
            ok, reason = _source_id_ok(item, allowed_urls)
            if not ok:
                errors.append("%s.source_id %s" % (where, reason))
    else:
        errors.append("%s.source_id 必须是字符串或字符串数组" % where)


def _check_event_order(directions, event_directions, errors):
    """按 direction_id 排出的方向顺序，必须与事件列表 directions 的顺序一致。

    方向表可少写方向；事件列表 directions 里没有的方向只能排在最后。
    """
    pairs = []
    for direction in directions:
        if not isinstance(direction, dict):
            continue
        direction_id = direction.get("direction_id")
        name = direction.get("direction_name")
        if isinstance(direction_id, int) and not isinstance(direction_id, bool) and isinstance(name, str):
            pairs.append((direction_id, name))
    actual = [name for _, name in sorted(pairs)]
    head = [name for name in event_directions if name in actual]
    tail = [name for name in actual if name not in event_directions]
    if actual[:len(head)] != head:
        expect = head + tail
        errors.append("direction_id 顺序须与事件列表 directions 顺序一致，应为 %s，实际为 %s" % (
            "、".join(["%s=%s" % (i + 1, n) for i, n in enumerate(expect)]),
            "、".join(["%s=%s" % (i + 1, n) for i, n in enumerate(actual)])))


def validate_direction_doc(doc, allowed_directions=None, stored=False, allowed_urls=None, event_directions=None):
    """
    校验一份业务方向聚合 JSON。
    allowed_directions：02 方向名单，给了就要求 direction_name 在名单里。
    allowed_urls：02 交付中的 URL 集合，给了就要求 URL 型 source_id 能对上。
    event_directions：同一任务事件列表的 directions，给了就要求 direction_id 顺序与它一致。
    stored：校验已入库文档时为 True，允许任务头盖章的 TASK_FIELDS。
    返回 (errors, info)。
    """
    errors, info = [], []
    extra_allowed = TASK_FIELDS if stored else ()
    if not _check_fields(doc, DOC_FIELDS, "方向聚合", errors, extra_allowed):
        return errors, info
    if stored and not doc.get("task_id"):
        errors.append("方向聚合 缺少任务头盖章字段 task_id")

    allowed = set(allowed_directions or [])
    url_set = None
    if allowed_urls is not None:
        url_set = set(_norm_url(item) for item in allowed_urls if isinstance(item, str) and item.strip())
    directions = doc.get("directions") if isinstance(doc.get("directions"), list) else []
    seen_ids = set()
    seen_names = set()
    row_count = 0
    for d_index, direction in enumerate(directions):
        where = "directions[%s]" % d_index
        if not _check_fields(direction, DIRECTION_FIELDS, where, errors):
            continue
        direction_id = direction.get("direction_id")
        if isinstance(direction_id, int) and not isinstance(direction_id, bool):
            if direction_id < 1:
                errors.append("%s.direction_id 必须从 1 起: %s" % (where, direction_id))
            elif direction_id in seen_ids:
                errors.append("%s.direction_id 重复: %s" % (where, direction_id))
            seen_ids.add(direction_id)
        _check_star(direction.get("direction_star"), "%s.direction_star" % where, errors)
        name = direction.get("direction_name")
        if isinstance(name, str) and name.strip():
            if name in seen_names:
                errors.append("%s.direction_name 重复: %s" % (where, name))
            seen_names.add(name)
            if allowed and name not in allowed:
                errors.append("%s.direction_name 不在 02 方向名单中: %s" % (where, name))
        _check_brief(direction.get("brief"), name, direction.get("direction_star"), where, errors)
        for r_index, row in enumerate(direction.get("rows") or []):
            r_where = "%s.rows[%s]" % (where, r_index)
            if not _check_fields(row, ROW_FIELDS, r_where, errors):
                continue
            row_count += 1
            element = row.get("要素")
            if isinstance(element, str) and element not in ELEMENT_TYPES:
                errors.append("%s.要素 只能是 %s: %s" % (r_where, " / ".join(ELEMENT_TYPES), element))
            _check_time(row.get("时间"), r_where, errors)
            _check_star(row.get("星级"), "%s.星级" % r_where, errors)
            _check_source(row.get("原文"), "%s.原文" % r_where, errors, url_set)

    if directions and seen_ids and seen_ids != set(range(1, len(directions) + 1)):
        errors.append("direction_id 应按出现顺序从 1 连续编号到 %s" % len(directions))
    if event_directions is not None:
        _check_event_order(directions, list(event_directions), errors)
    info.append("方向 %s 个；要素行 %s 个" % (len(directions), row_count))
    return errors, info
