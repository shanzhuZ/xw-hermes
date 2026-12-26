# -*- coding: utf-8 -*-
"""实体清单 JSON 校验：严格按《清单.docx》，只允许文档列出的字段。

质检脚本和 xw_entity_list 入库脚本共用这一份规则。
结构：stages（6 个阶段，顺序固定）→ elements（要素条目）。
"""

from __future__ import print_function

import re

from event_list_schema import ELEMENT_TYPES, TASK_FIELDS, _check_fields, _is_day, _is_month, direction_allowed

DOC_FIELDS = (
    ("stages", "obj_list", True),
)
STAGE_FIELDS = (
    ("key", "str", True),
    ("name", "str", True),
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
    ("star", "int", True),
    ("url", "str", True),
)

# 文档阶段顺序：源头 → 热点 → 法案 → 承接 → 境外影响 → 国内影响
STAGE_KEYS = ("source", "hotspot", "bill", "carry", "overseas", "domestic")
STAGE_NAMES = ("源头", "热点", "法案", "承接", "境外影响", "国内影响")

YEAR_RE = re.compile(r"^\d{4}$")


def _check_time(value, where, errors):
    if not isinstance(value, str) or not value.strip():
        return
    text = value.strip()
    if _is_day(text) or _is_month(text) or YEAR_RE.match(text):
        return
    errors.append("%s.time 应为 YYYY-MM-DD、YYYY-MM 或 YYYY: %s" % (where, text))


def validate_entity_doc(doc, allowed_directions=None, stored=False):
    """
    校验一份实体清单 JSON。
    allowed_directions：02 方向名单；为空时不对账 dir。
    stored：校验已入库文档时为 True，允许任务头盖章的 TASK_FIELDS。
    返回 (errors, info)。
    """
    errors, info = [], []
    extra_allowed = TASK_FIELDS if stored else ()
    if not _check_fields(doc, DOC_FIELDS, "实体清单", errors, extra_allowed):
        return errors, info
    if stored and not doc.get("task_id"):
        errors.append("实体清单 缺少任务头盖章字段 task_id")

    stages = doc.get("stages") if isinstance(doc.get("stages"), list) else []
    keys = [s.get("key") for s in stages if isinstance(s, dict)]
    if tuple(keys) != STAGE_KEYS:
        errors.append("stages 必须依次为 %s，实际为 %s" % ("、".join(STAGE_KEYS), "、".join([str(k) for k in keys])))

    allowed = set(allowed_directions or [])
    total = 0
    for s_index, stage in enumerate(stages):
        where = "stages[%s]" % s_index
        if not _check_fields(stage, STAGE_FIELDS, where, errors):
            continue
        key = stage.get("key")
        if key in STAGE_KEYS:
            expect_name = STAGE_NAMES[STAGE_KEYS.index(key)]
            if stage.get("name") != expect_name:
                errors.append("%s.name 应为 %s，实际为 %s" % (where, expect_name, stage.get("name")))
        elements = stage.get("elements") if isinstance(stage.get("elements"), list) else []
        for e_index, element in enumerate(elements):
            e_where = "%s.elements[%s]" % (where, e_index)
            if not _check_fields(element, ELEMENT_FIELDS, e_where, errors):
                continue
            total += 1
            _check_time(element.get("time"), e_where, errors)
            e_type = element.get("type")
            if isinstance(e_type, str) and e_type.strip() and e_type not in ELEMENT_TYPES:
                errors.append("%s.type 只能是 %s: %s" % (e_where, "、".join(ELEMENT_TYPES), e_type))
            e_dir = element.get("dir")
            if allowed and isinstance(e_dir, str) and e_dir.strip() and not direction_allowed(e_dir, allowed):
                errors.append("%s.dir 不在 02 方向名单 %s 中: %s" % (e_where, "、".join(sorted(allowed)), e_dir))
            star = element.get("star")
            if isinstance(star, int) and not isinstance(star, bool) and not (1 <= star <= 5):
                errors.append("%s.star 取值 1–5，实际为 %s" % (e_where, star))

    info.append("阶段 %s 个；要素 %s 条" % (len(stages), total))
    return errors, info
