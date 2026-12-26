# -*- coding: utf-8 -*-
"""事件列表 JSON 校验。

质检脚本和 xw_event_list 入库脚本共用这一份规则，避免两边口径不一致。
结构：事件对象 → stages 阶段对象 → elements 元素对象。
元素 type 记事件动作；阶段名仍固定为国内影响。
"""

from __future__ import print_function

import re
from datetime import datetime

# 文档字段：字段名 -> (类型, 是否必填)
EVENT_FIELDS = (
    ("title", "str", True),
    ("importance", "int", True),
    ("add_date", "str", True),
    ("elements_count", "int", True),
    ("element_types", "str_list", True),
    ("directions", "str_list", True),
    ("verdict", "obj", True),
    ("stages", "obj_list", True),
)
# 事件总体研判：status 一句话定性，detail 展开说明
VERDICT_FIELDS = (
    ("status", "str", True),
    ("detail", "str", True),
)
STAGE_FIELDS = (
    ("key", "str", True),
    ("name", "str", True),
    ("title", "str", True),
    ("insight", "str", True),
    ("actor_name", "str", True),
    ("actor_type", "str", True),
    ("action", "str", True),
    ("time", "str", True),
    ("importance", "int", True),
    ("tags", "str_list", False),
    ("elements_count", "int", True),
    # 某阶段素材缺失时允许无元素，字段仍须给出（空数组）
    ("element_types", "str_list0", True),
    ("directions", "str_list0", True),
    ("elements", "obj_list0", True),
)
ELEMENT_FIELDS = (
    ("time", "str", True),
    ("type", "str", True),
    ("name", "str", True),
    ("actor_type", "str", True),
    ("action", "str", True),
    ("content", "str", True),
    ("dir", "str", True),
)

# 入库脚本从任务头 xw_03_task 盖章的字段；模型 JSON 不得自带，入库后的文档才有
# 上游 title 与文档事件 title 重名，改存 task_title
TASK_FIELDS = ("task_id", "task_title", "keyword_list", "entity_disambiguation")

# 阶段按事件推进脉络固定 6 个：热点→源头→法案→承接→境外影响→国内影响
STAGE_KEYS = ("hotspot", "source", "bill", "handoff", "overseas", "domestic")
STAGE_NAMES = ("热点", "源头", "法案", "承接", "境外影响", "国内影响")
# 实体清单 type 仍用这 5 类；事件列表 type 改记事件动作，不再套这 5 类
ELEMENT_TYPES = ("美国主体", "政治/社会关联力量", "中美博弈关键词", "涉华事项", "国内影响")

DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
YEAR_RE = re.compile(r"^\d{4}$")
YEAR_CN_RE = re.compile(r"^\d{4}年$")
MONTH_DAY_RE = re.compile(r"^\d{2}-\d{2}$")
DAY_ONLY_RE = re.compile(r"^\d{1,2}$")
# 02 写「外媒」、其它表写「媒体」时两边都认
DIRECTION_ALIASES = {"外媒": "媒体", "媒体": "外媒"}


def _is_day(text):
    if not isinstance(text, str) or not DAY_RE.match(text):
        return False
    try:
        datetime.strptime(text, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def _is_month(text):
    if not isinstance(text, str) or not MONTH_RE.match(text):
        return False
    try:
        datetime.strptime(text, "%Y-%m")
        return True
    except ValueError:
        return False


def _is_year(text):
    if not isinstance(text, str):
        return False
    if YEAR_CN_RE.match(text):
        text = text[:-1]
    if not YEAR_RE.match(text):
        return False
    year = int(text)
    return 1900 <= year <= 2100


def _is_time_atom(text):
    return _is_day(text) or _is_month(text) or _is_year(text)


def is_event_time(text, allow_long=True):
    """事件列表时间：一天、一月、一年、长期，或用「至」连接的区间。"""
    if not isinstance(text, str):
        return False
    value = text.strip()
    if not value:
        return False
    if allow_long and value == "长期":
        return True
    if _is_time_atom(value):
        return True
    if "至" not in value:
        return False
    left, right = [part.strip() for part in value.split("至", 1)]
    if not left or not right or not _is_time_atom(left):
        return False
    if _is_time_atom(right):
        return True
    if MONTH_DAY_RE.match(right):
        month, day = right.split("-")
        return 1 <= int(month) <= 12 and 1 <= int(day) <= 31
    if DAY_ONLY_RE.match(right):
        return 1 <= int(right) <= 31
    return False


def direction_allowed(name, allowed):
    """方向名在 02 名单内，或与名单中的外媒/媒体互认。"""
    if not allowed:
        return True
    if not isinstance(name, str) or not name.strip():
        return False
    text = name.strip()
    if text in allowed:
        return True
    alias = DIRECTION_ALIASES.get(text)
    return bool(alias and alias in allowed)


def canon_direction(name):
    """顺序对账时把媒体归一成外媒。"""
    if name == "媒体":
        return "外媒"
    return name


def today_str():
    """add_date 取入库当天日期。"""
    return datetime.now().strftime("%Y-%m-%d")


def _check_fields(obj, fields, where, errors, extra_allowed=()):
    """检查必填、类型、多余字段。"""
    if not isinstance(obj, dict):
        errors.append("%s 不是对象" % where)
        return False
    allowed = set([name for name, _, _ in fields]) | set(extra_allowed)
    extra = sorted([key for key in obj.keys() if key not in allowed])
    if extra:
        errors.append("%s 含文档之外的字段: %s" % (where, "、".join(extra)))
    for name, kind, required in fields:
        if name not in obj or obj.get(name) is None:
            if required:
                errors.append("%s 缺少必填字段: %s" % (where, name))
            continue
        value = obj.get(name)
        if kind == "str":
            if not isinstance(value, str) or (required and not value.strip()):
                errors.append("%s.%s 必须是非空字符串" % (where, name))
        elif kind == "str0":
            if not isinstance(value, str):
                errors.append("%s.%s 必须是字符串" % (where, name))
        elif kind == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                errors.append("%s.%s 必须是整数" % (where, name))
        elif kind == "bool":
            if not isinstance(value, bool):
                errors.append("%s.%s 必须是 true/false" % (where, name))
        elif kind == "boolish":
            ok = isinstance(value, bool) or (
                isinstance(value, str) and value.strip().lower() in ("true", "false")
            )
            if not ok:
                errors.append("%s.%s 必须是 true/false" % (where, name))
        elif kind == "str_list":
            if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
                errors.append("%s.%s 必须是字符串数组" % (where, name))
            elif required and not value:
                errors.append("%s.%s 不能为空数组" % (where, name))
        elif kind == "obj":
            if not isinstance(value, dict):
                errors.append("%s.%s 必须是对象" % (where, name))
        elif kind == "obj_list":
            if not isinstance(value, list) or not value:
                errors.append("%s.%s 必须是非空对象数组" % (where, name))
        elif kind == "str_list0":
            if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
                errors.append("%s.%s 必须是字符串数组" % (where, name))
        elif kind == "obj_list0":
            if not isinstance(value, list) or not all(isinstance(x, dict) for x in value):
                errors.append("%s.%s 必须是对象数组" % (where, name))
    return True


def _check_importance(value, where, errors):
    if isinstance(value, int) and not isinstance(value, bool) and not (1 <= value <= 5):
        errors.append("%s.importance 取值 1–5，实际为 %s" % (where, value))


def validate_event_doc(doc, allowed_directions=None, stored=False):
    """
    校验一份事件列表 JSON。
    add_date 为入库日期，由质检/入库脚本先填成当天再校验，模型写的值会被覆盖。
    allowed_directions：02 方向名单，给了就要求每个元素 dir 在名单里。
    stored：校验 ES 里已入库的文档时为 True，允许任务头盖章的 TASK_FIELDS。
    返回 (errors, info)。
    """
    errors, info = [], []
    extra_allowed = TASK_FIELDS if stored else ()
    if not _check_fields(doc, EVENT_FIELDS, "事件", errors, extra_allowed):
        return errors, info
    _check_importance(doc.get("importance"), "事件", errors)
    add_date = doc.get("add_date")
    if isinstance(add_date, str) and not _is_day(add_date):
        errors.append("事件.add_date 格式应为 YYYY-MM-DD: %s" % add_date)
    if stored and not doc.get("task_id"):
        errors.append("事件 缺少任务头盖章字段 task_id")
    if isinstance(doc.get("verdict"), dict):
        _check_fields(doc.get("verdict"), VERDICT_FIELDS, "事件.verdict", errors)
    for value in doc.get("element_types") or []:
        if not isinstance(value, str) or not value.strip():
            errors.append("事件.element_types 含空类型")

    stages = doc.get("stages") if isinstance(doc.get("stages"), list) else []
    if stages and len(stages) != len(STAGE_KEYS):
        errors.append("stages 必须固定 %s 个阶段，实际 %s 个" % (len(STAGE_KEYS), len(stages)))
    allowed_dirs = set(allowed_directions or [])
    total_elements = 0
    all_types = set()
    all_dirs = set()
    for s_index, stage in enumerate(stages):
        where = "stages[%s]" % s_index
        if not _check_fields(stage, STAGE_FIELDS, where, errors):
            continue
        if s_index < len(STAGE_KEYS):
            if stage.get("key") != STAGE_KEYS[s_index] or stage.get("name") != STAGE_NAMES[s_index]:
                errors.append("%s key/name 应为 %s/%s，实际为 %s/%s" % (
                    where, STAGE_KEYS[s_index], STAGE_NAMES[s_index], stage.get("key"), stage.get("name")))
        _check_importance(stage.get("importance"), where, errors)
        if isinstance(stage.get("time"), str) and not is_event_time(stage.get("time")):
            errors.append("%s.time 应为日期、年月、年份、区间或长期: %s" % (where, stage.get("time")))
        for value in stage.get("element_types") or []:
            if not isinstance(value, str) or not value.strip():
                errors.append("%s.element_types 含空类型" % where)

        elements = stage.get("elements") if isinstance(stage.get("elements"), list) else []
        stage_types = set()
        stage_dirs = set()
        for e_index, element in enumerate(elements):
            e_where = "%s.elements[%s]" % (where, e_index)
            if not _check_fields(element, ELEMENT_FIELDS, e_where, errors):
                continue
            e_time = element.get("time")
            if isinstance(e_time, str) and not is_event_time(e_time):
                errors.append("%s.time 应为日期、年月、年份、区间或长期: %s" % (e_where, e_time))
            e_type = element.get("type")
            if isinstance(e_type, str) and e_type.strip():
                stage_types.add(e_type)
            e_dir = element.get("dir")
            if isinstance(e_dir, str):
                if allowed_dirs and not direction_allowed(e_dir, allowed_dirs):
                    errors.append("%s.dir 不在 02 方向名单中: %s" % (e_where, e_dir))
                stage_dirs.add(e_dir)

        # 阶段汇总字段必须与本阶段元素一致
        if isinstance(stage.get("elements_count"), int) and stage.get("elements_count") != len(elements):
            errors.append("%s.elements_count=%s，实际元素 %s 个" % (where, stage.get("elements_count"), len(elements)))
        if isinstance(stage.get("element_types"), list) and set(stage.get("element_types")) != stage_types:
            errors.append("%s.element_types 应等于本阶段元素类型集合 %s" % (where, sorted(stage_types)))
        if isinstance(stage.get("directions"), list) and set(stage.get("directions")) != stage_dirs:
            errors.append("%s.directions 应等于本阶段元素 dir 集合 %s" % (where, sorted(stage_dirs)))
        total_elements += len(elements)
        all_types |= stage_types
        all_dirs |= stage_dirs

    # 事件汇总字段必须与全部阶段一致
    if stages:
        if isinstance(doc.get("elements_count"), int) and doc.get("elements_count") != total_elements:
            errors.append("事件.elements_count=%s，各阶段元素合计 %s 个" % (doc.get("elements_count"), total_elements))
        if isinstance(doc.get("element_types"), list) and set(doc.get("element_types")) != all_types:
            errors.append("事件.element_types 应等于全部元素类型集合 %s" % sorted(all_types))
        if isinstance(doc.get("directions"), list) and set(doc.get("directions")) != all_dirs:
            errors.append("事件.directions 应等于全部元素 dir 集合 %s" % sorted(all_dirs))
    info.append("阶段 %s 个；元素 %s 个；类型 %s；方向 %s" % (
        len(stages), total_elements, "、".join(sorted(all_types)), "、".join(sorted(all_dirs))))
    return errors, info
