#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""读取 02 交付 JSON，打印步骤0对账用的素材/阶段/方向计数。

用法：python load_02.py <素材事件目录>
"""
from __future__ import print_function

import json
import os
import re
import sys

PAYLOAD_NAME = "02交付.json"

# 02 阶段名映射到 03 六阶段。02 样例没有单独的「境外影响」。
STAGE_MAP = {
    "热点发现": "热点",
    "热点": "热点",
    "源头溯源": "源头",
    "源头": "源头",
    "法案/程序分析": "法案",
    "法案": "法案",
    "承接分析": "承接",
    "承接": "承接",
    "境外影响分析": "境外影响",
    "境外影响": "境外影响",
    "国内影响分析": "国内影响",
    "国内影响": "国内影响",
}

# 02 里泛词命中多，不能单独证明文档属于本事件。
WEAK_TERMS = {
    "听证", "证词", "委员会", "修正案", "法案审议", "美国国会",
    "班克斯", "马斯特", "卡斯", "ITI", "ai", "AI",
}


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def find_payload(mat_dir):
    path = os.path.join(mat_dir, PAYLOAD_NAME)
    if os.path.isfile(path):
        return path
    # 目录里只有一份带 02 顶层字段的 JSON 时，也当作交付文件。
    cands = []
    if os.path.isdir(mat_dir):
        for name in os.listdir(mat_dir):
            if not name.lower().endswith(".json"):
                continue
            fp = os.path.join(mat_dir, name)
            try:
                data = load_json(fp)
            except Exception:
                continue
            if isinstance(data, dict) and "six_stage_dissection" in data and "aggregated_materials" in data:
                cands.append(fp)
    if len(cands) == 1:
        return cands[0]
    return None


def map_stage(name):
    return STAGE_MAP.get(name or "", name or "?")


def collect_strong_terms(data):
    terms = []
    bill = data.get("bill") or {}
    hotspot = data.get("current_hotspot") or {}
    cls = data.get("classification") or {}
    for item in (
        [bill.get("name"), hotspot.get("topic")]
        + list(cls.get("keywords_ranked") or [])
        + list(hotspot.get("keywords") or [])
    ):
        if item:
            terms.append(str(item))
    for stage in data.get("six_stage_dissection") or []:
        for kw in stage.get("keywords") or []:
            terms.append(str(kw))
        ents = stage.get("entities") or {}
        for key in ("organization", "person"):
            for name in ents.get(key) or []:
                terms.append(str(name))
    ents = hotspot.get("entities") or {}
    for key in ("organization", "person"):
        for name in ents.get(key) or []:
            terms.append(str(name))
    strong = []
    seen = set()
    for term in terms:
        t = term.strip()
        if len(t) < 2 or t in WEAK_TERMS:
            continue
        key = t.lower()
        if key in seen:
            continue
        seen.add(key)
        strong.append(t)
    return strong


def text_hits(text, terms):
    blob = (text or "").lower()
    hits = []
    for term in terms:
        if term.lower() in blob:
            hits.append(term)
    return hits


def material_cite_no(material_id):
    m = re.search(r"(\d+)$", material_id or "")
    return int(m.group(1)) if m else None


def inventory(data):
    mats = data.get("aggregated_materials") or []
    by_stage, by_dir = {}, {}
    mids = []
    def norm_dirs(value):
        if isinstance(value, (list, tuple)):
            return [str(v) for v in value if v]
        if value:
            return [str(value)]
        return []

    for m in mats:
        mid = m.get("material_id") or ""
        if mid:
            mids.append(mid)
        stage = map_stage(m.get("stage"))
        dirs = norm_dirs(m.get("direction"))
        by_stage[stage] = by_stage.get(stage, 0) + 1
        for direction in dirs or ["?"]:
            by_dir[direction] = by_dir.get(direction, 0) + 1

    directions = []
    seen_dir = set()
    for m in mats:
        for d in norm_dirs(m.get("direction")):
            if d not in seen_dir:
                seen_dir.add(d)
                directions.append(d)
    for stage in data.get("six_stage_dissection") or []:
        for match in stage.get("nine_direction_matches") or []:
            for d in norm_dirs(match.get("direction")):
                if d and d not in seen_dir:
                    seen_dir.add(d)
                    directions.append(d)
        for belong in stage.get("belonging_data") or []:
            for d in belong.get("event_direction") or []:
                if d and d not in seen_dir:
                    seen_dir.add(d)
                    directions.append(d)

    stages_02 = [s.get("stage") for s in (data.get("six_stage_dissection") or [])]
    mapped = [map_stage(s) for s in stages_02]
    missing_03 = [x for x in ["热点", "源头", "法案", "承接", "境外影响", "国内影响"] if x not in mapped]
    return {
        "materials": mats,
        "mids": mids,
        "mid_set": set(mids),
        "by_stage": by_stage,
        "by_dir": by_dir,
        "directions": directions,
        "stages_02": stages_02,
        "missing_03": missing_03,
    }


def relevance_report(data):
    terms = collect_strong_terms(data)
    rejected = []
    trusted_links = []
    hotspot = data.get("current_hotspot") or {}
    for url in hotspot.get("links") or []:
        trusted_links.append(("current_hotspot.links", url))
    for stage in data.get("six_stage_dissection") or []:
        sname = stage.get("stage") or "?"
        for url in stage.get("links") or []:
            trusted_links.append(("%s.links" % sname, url))
        for doc in stage.get("matched_docs") or []:
            blob = " ".join([
                str(doc.get("title") or ""),
                str(doc.get("content") or ""),
                str(doc.get("url") or ""),
            ])
            hits = text_hits(blob, terms)
            if not hits:
                rejected.append({
                    "where": "%s.matched_docs" % sname,
                    "title": doc.get("title") or "",
                    "url": doc.get("url") or "",
                    "doc_id": doc.get("doc_id") or "",
                })
        for belong in stage.get("belonging_data") or []:
            for url in belong.get("evidence_urls") or []:
                hits = text_hits(url, terms)
                # URL 本身常常看不出主题，再用同阶段 matched_docs 标题交叉判断。
                related_off = False
                for doc in stage.get("matched_docs") or []:
                    if (doc.get("url") or "") == url:
                        blob = " ".join([
                            str(doc.get("title") or ""),
                            str(doc.get("content") or ""),
                            url,
                        ])
                        if not text_hits(blob, terms):
                            related_off = True
                if related_off or (not hits and "warner.senate.gov" in url):
                    rejected.append({
                        "where": "%s.belonging_data.evidence_urls" % sname,
                        "title": "",
                        "url": url,
                        "doc_id": "",
                    })
    for m in data.get("aggregated_materials") or []:
        mid = m.get("material_id") or "?"
        for url in m.get("evidence_urls") or []:
            related_off = False
            for stage in data.get("six_stage_dissection") or []:
                for doc in stage.get("matched_docs") or []:
                    if (doc.get("url") or "") == url:
                        blob = " ".join([
                            str(doc.get("title") or ""),
                            str(doc.get("content") or ""),
                            url,
                        ])
                        if not text_hits(blob, terms):
                            related_off = True
            if related_off or ("warner.senate.gov" in url and not text_hits(url, terms)):
                rejected.append({
                    "where": "%s.evidence_urls" % mid,
                    "title": m.get("title") or "",
                    "url": url,
                    "doc_id": "",
                })
    return trusted_links, rejected, terms


def load_delivery(mat_dir):
    path = find_payload(mat_dir)
    if not path:
        raise RuntimeError("找不到 02 交付文件：%s" % os.path.join(mat_dir, PAYLOAD_NAME))
    data = load_json(path)
    if not isinstance(data, dict):
        raise RuntimeError("02 交付文件不是 JSON 对象：%s" % path)
    for key in ("bill", "classification", "current_hotspot", "six_stage_dissection", "aggregated_materials"):
        if key not in data:
            raise RuntimeError("02 交付缺少字段：%s" % key)
    return path, data


def list_date_of(data):
    hotspot = data.get("current_hotspot") or {}
    post = str(hotspot.get("post_date") or "")
    m = re.match(r"(\d{4}-\d{2}-\d{2})", post)
    return m.group(1) if m else ""


def unique_urls(pairs):
    urls = []
    seen = set()
    for item in pairs:
        url = item[1] if isinstance(item, tuple) else (item.get("url") or "")
        if not url or url in seen:
            continue
        seen.add(url)
        urls.append(url)
    return urls


def material_source_status(data, rejected):
    rejected_urls = set()
    for item in rejected:
        url = item.get("url") or ""
        if url:
            rejected_urls.add(url)
    rows = []
    for m in data.get("aggregated_materials") or []:
        mid = m.get("material_id") or "?"
        urls = [u for u in (m.get("evidence_urls") or []) if u]
        bad = [u for u in urls if u in rejected_urls]
        if not urls:
            status = "无归集链接，事实改用阶段摘要和可采信链接"
        elif len(bad) == len(urls):
            status = "归集链接不可用，事实改用阶段摘要和可采信链接"
        elif bad:
            status = "部分归集链接不可用，可用链接仍须核对主题"
        else:
            status = "归集链接待主题核对"
        rows.append((mid, status, urls))
    return rows


def print_inventory(mat_dir):
    path, data = load_delivery(mat_dir)
    inv = inventory(data)
    trusted, rejected, terms = relevance_report(data)
    bill = data.get("bill") or {}
    hotspot = data.get("current_hotspot") or {}
    print("交付文件: %s" % path)
    print("事件名称: %s" % (bill.get("name") or hotspot.get("topic") or ""))
    print("热点主题: %s" % (hotspot.get("topic") or ""))
    print("提出日期: %s" % (bill.get("introduced_date") or ""))
    print("提案人: %s" % (bill.get("sponsor") or ""))
    print("列表日期: %s" % (list_date_of(data) or "无法确认"))
    print("02阶段: %s" % "、".join(inv["stages_02"]))
    print("映射到03后缺少的阶段: %s" % ("、".join(inv["missing_03"]) if inv["missing_03"] else "无"))
    print("方向名单: %s" % "、".join(inv["directions"]))
    print("素材总数 %d" % len(inv["materials"]))
    print("按阶段 %s" % inv["by_stage"])
    print("按方向 %s" % inv["by_dir"])
    print("素材编号与报告引用映射:")
    for m in inv["materials"]:
        mid = m.get("material_id") or ""
        n = material_cite_no(mid)
        print("  %s -> [%s] 阶段=%s 方向=%s 标题=%s" % (
            mid, n if n is not None else "?", map_stage(m.get("stage")), m.get("direction") or "", m.get("title") or ""
        ))
    trusted_urls = unique_urls(trusted)
    print("可优先采信的阶段链接 %d 条" % len(trusted_urls))
    seen_trusted = set()
    for where, url in trusted:
        if not url or url in seen_trusted:
            continue
        seen_trusted.add(url)
        print("  采信 %s | %s" % (where, url))
    print("主题不符、不得当作本事件证据的链接 %d 条" % len(rejected))
    seen = set()
    for item in rejected:
        key = item.get("url") or item.get("doc_id")
        if key in seen:
            continue
        seen.add(key)
        print("  剔除 %s | %s | %s" % (item.get("where"), item.get("title"), item.get("url")))
    print("归集原文状态:")
    for mid, status, urls in material_source_status(data, rejected):
        print("  %s %s" % (mid, status))
    print("强相关词条数 %d" % len(terms))
    print("读取口径: aggregated_materials 只作编号和对账；事实优先用 bill、current_hotspot、阶段 summary/evidence/links 和可采信链接。")
    return inv


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    try:
        print_inventory(argv[1])
    except Exception as exc:
        print("ERROR:", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
