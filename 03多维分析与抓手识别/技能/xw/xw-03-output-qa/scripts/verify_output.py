#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""03 多维分析与抓手识别 产出自检。用法：python verify_output.py <输出事件目录> <素材事件目录>"""
import json
import os
import re
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from load_02 import load_delivery, inventory, material_cite_no, relevance_report, list_date_of, unique_urls


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def main(out_dir, mat_dir):
    errors, info = [], []
    need = ["步骤0.md", "六阶段分析.md", "九方向分析.md", "抓手分析.md", "专题研判报告.md", "交接04.md"]
    for n in need:
        if not os.path.exists(os.path.join(out_dir, n)):
            errors.append("缺少文件: " + n)
    for sub in ["六阶段", "抓手", "调查卡"]:
        if not os.path.isdir(os.path.join(out_dir, sub)):
            errors.append("缺少目录: " + sub)

    try:
        payload_path, data = load_delivery(mat_dir)
        inv = inventory(data)
    except Exception as exc:
        errors.append("无法读取 02 交付: %s" % exc)
        for line in info:
            print("[INFO]", line)
        for e in errors:
            print("[ERR ]", e)
        print("RESULT: FAIL")
        return 1

    mids = inv["mid_set"]
    mats = inv["materials"]
    info.append("02交付 %s" % payload_path)
    info.append("素材总数 %d；按阶段 %s；按方向 %s" % (len(mats), inv["by_stage"], inv["by_dir"]))
    info.append("方向名单 %s" % "、".join(inv["directions"]))
    if inv["missing_03"]:
        info.append("02未单列阶段，03仍须补写: %s" % "、".join(inv["missing_03"]))

    # 扩搜开关：新稿看步骤0；旧稿未写开关时按关闭处理
    step0_path = os.path.join(out_dir, "步骤0.md")
    step0 = read(step0_path) if os.path.exists(step0_path) else ""
    search_on = bool(re.search(r"扩搜开关\s*[:：]\s*开启", step0))
    sids, search_count = set(), 0
    rec_path = os.path.join(out_dir, "扩搜记录.md")
    if search_on:
        if not os.path.exists(rec_path):
            errors.append("扩搜开启但缺少文件: 扩搜记录.md")
        else:
            rec = read(rec_path)
            sids = set(re.findall(r"S\d{3}", rec))
            search_count = len(re.findall(r"^\|\s*\d+\s*\|", rec, flags=re.M))
            info.append("扩搜开启；记录 %d 次；S编号 %d 个" % (search_count, len(sids)))
            if search_count > 24:
                errors.append("扩搜次数超过整轮上限24: %d" % search_count)
            used_m = re.search(r"已用次数\s*[:：]\s*(\d+)", rec)
            if used_m and int(used_m.group(1)) != search_count:
                errors.append("扩搜记录已用次数与表格行数不一致: %s / %d" % (used_m.group(1), search_count))
    else:
        info.append("扩搜关闭或旧稿未开扩搜")
        if os.path.exists(rec_path):
            errors.append("扩搜关闭时不得保留 扩搜记录.md")

    rp = os.path.join(out_dir, "专题研判报告.md")
    if os.path.exists(rp):
        rep = read(rp)
        first = rep.splitlines()[0].strip()
        if not (first.startswith("# ") and first.endswith("专题研判报告")):
            errors.append("报告首行不符合 '# {事件名称}专题研判报告': " + first)
        refs = re.findall(r"^\[(\d+)\]", rep, flags=re.M)
        if len(refs) != len(set(refs)):
            errors.append("文末引用条目编号重复")
        cites = {int(x) for x in re.findall(r"\[(\d+)\]", rep)}
        missing = sorted(cites - {int(r) for r in refs})
        if missing:
            errors.append("正文引用了但文末没有条目: %s" % missing)
        allowed = set()
        for m in mats:
            n = material_cite_no(m.get("material_id"))
            if n is not None:
                allowed.add(n)
        extra_refs = sorted(int(r) for r in refs if int(r) not in allowed)
        if extra_refs:
            errors.append("文末引用编号超出 02 素材范围: %s" % extra_refs)
        info.append("报告引用条目 %d 条" % len(refs))
        trusted, rejected, _terms = relevance_report(data)
        trusted_urls = unique_urls(trusted)
        rejected_urls = unique_urls(rejected)
        for url in rejected_urls:
            if url and url in rep:
                errors.append("报告写入了主题不符链接: %s" % url)
        if trusted_urls:
            missing_urls = [url for url in trusted_urls if url not in rep]
            # 报告至少要落入可采信链接；未打开的链接允许少部分缺失，但主链接不能整批缺席
            hit = len(trusted_urls) - len(missing_urls)
            info.append("报告写入可采信链接 %d / %d" % (hit, len(trusted_urls)))
            if hit <= 0:
                errors.append("报告未写入任何 02 可采信链接")
            cite_block = ""
            cite_pos = rep.find("## 引用资料")
            if cite_pos >= 0:
                cite_block = rep[cite_pos:]
            elif "[1]" in rep:
                cite_block = rep[rep.find("[1]"):]
            if trusted_urls and "http" not in cite_block:
                errors.append("文末引用资料没有原文链接")
            bare = []
            for m in re.finditer(r"^\[(\d+)\](.*?)(?=^\[\d+\]|\Z)", cite_block, flags=re.M | re.S):
                body = m.group(2)
                if "http" not in body and "原文无法确认" in body:
                    bare.append(m.group(1))
            if bare and trusted_urls:
                errors.append("引用条目仍只写原文无法确认，未改挂可采信链接: %s" % bare)

    # 02 素材编号 mat_001；兼容 [mat_001]、mat_001
    mref = re.compile(r"mat_\d{3}")
    old_m = re.compile(r"\bM\d{3}\b")
    sref = re.compile(r"\[(S\d{3})\]")
    for root, _, fs in os.walk(out_dir):
        for f in fs:
            if not f.endswith(".md") or f == "交接04.md":
                continue
            p = os.path.join(root, f)
            t = read(p)
            used = set(mref.findall(t))
            bad = sorted(x for x in used if x not in mids)
            if bad:
                errors.append("%s 引用了素材目录不存在的编号: %s" % (os.path.relpath(p, out_dir), bad))
            leftover = sorted(set(old_m.findall(t)))
            if leftover:
                errors.append("%s 仍在使用模拟素材编号: %s" % (os.path.relpath(p, out_dir), leftover))
            used_s = set(sref.findall(t))
            if f == "扩搜记录.md":
                continue
            if used_s and not search_on:
                errors.append("%s 在扩搜关闭时引用了S编号: %s" % (os.path.relpath(p, out_dir), sorted(used_s)))
            bad_s = sorted(x for x in used_s if x not in sids)
            if search_on and bad_s:
                errors.append("%s 引用了扩搜记录不存在的编号: %s" % (os.path.relpath(p, out_dir), bad_s))

    ex = os.path.join(out_dir, "抓手", "关系抽取.md")
    vf = os.path.join(out_dir, "抓手", "关系核验.md")
    if os.path.exists(ex) and os.path.exists(vf):
        e = read(ex)
        v = read(vf)
        r_ext = set(re.findall(r"^\| (R\d+) \|", e, flags=re.M))
        pending_hit = re.search(r"^## .*待核实", v, flags=re.M)
        verified_text = v[:pending_hit.start()] if pending_hit else v
        rest = v[pending_hit.start():] if pending_hit else ""
        # 抽取缺口和核验说明里可能复述 R 编号，待核实只取「## 二、待核实」到下一节「## 三、」之间
        if rest:
            next_sec = re.search(r"^## (?!.*待核实)", rest[1:], flags=re.M)
            if next_sec:
                rest = rest[: next_sec.start() + 1]
        r_v1 = set(re.findall(r"^\| (R\d+) \|", verified_text, flags=re.M))
        r_v2 = set(re.findall(r"^\| (R\d+) \|", rest, flags=re.M))
        info.append("关系抽取 %d 条；已核验 %d；待核实 %d" % (len(r_ext), len(r_v1), len(r_v2)))
        if r_ext != (r_v1 | r_v2):
            errors.append("关系抽取与关系核验编号不一致: 缺 %s 多 %s" % (sorted(r_ext - (r_v1 | r_v2)), sorted((r_v1 | r_v2) - r_ext)))
        if r_v1 & r_v2:
            errors.append("同一编号同时出现在已核验和待核实: %s" % sorted(r_v1 & r_v2))

    cards = os.path.join(out_dir, "调查卡")
    if os.path.isdir(cards):
        info.append("调查卡 %d 张" % len([f for f in os.listdir(cards) if f.endswith(".md")]))

    payload_path = os.path.join(out_dir, "入库.json")
    if os.path.exists(payload_path):
        try:
            with open(payload_path, encoding="utf-8") as f:
                payload = json.load(f)
        except Exception as exc:
            errors.append("入库.json 无法解析: %s" % exc)
            payload = None
        if isinstance(payload, dict):
            expect_date = list_date_of(data)
            if expect_date and payload.get("list_date") != expect_date:
                errors.append("入库.json 的 list_date 应为 %s，实际为 %s" % (expect_date, payload.get("list_date")))
            dirs = inv["directions"]
            if dirs and set(payload.get("direction_tags") or []) != set(dirs):
                errors.append("入库.json 的 direction_tags 应写入 02 方向名单")
            if dirs and set(payload.get("involved_directions") or []) != set(dirs):
                errors.append("入库.json 的 involved_directions 应写入 02 方向名单")
            for item in payload.get("stage_summaries") or []:
                for key in ("stage", "what_happened", "actors_actions", "handoff", "handles", "stage_output"):
                    if not str(item.get(key) or "").strip():
                        errors.append("stage_summaries 缺少字段: %s" % key)
                        break
            for item in payload.get("six_results") or []:
                if not str(item.get("result_type") or "").strip() or not str(item.get("summary") or "").strip():
                    errors.append("six_results 须含 result_type 和 summary")
                    break
            allowed_claim = {"事实", "推测", "无法确认"}
            for item in payload.get("stage_overviews") or []:
                if (item.get("claim_type") or "") not in allowed_claim:
                    errors.append("stage_overviews claim_type 非法: %s" % item.get("claim_type"))
                    break
            hotspot_text = []
            for item in payload.get("stage_items") or []:
                claim = item.get("claim_type") or ""
                if claim not in allowed_claim:
                    errors.append("stage_items claim_type 非法: %s" % claim)
                    break
                if item.get("stage_code") == "hotspot":
                    hotspot_text.append("%s %s" % (item.get("topic") or "", item.get("content") or ""))
            joined = " ".join(hotspot_text)
            if hotspot_text:
                if "提出" not in joined:
                    errors.append("热点弹层缺少主法案提出节点")
                if ("纳入" not in joined) and ("NDAA" not in joined) and ("宣布" not in joined):
                    errors.append("热点弹层缺少提案人宣布纳入节点")

            overview_nodes = payload.get("overview_nodes")
            if overview_nodes is not None:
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
            if alerts is not None:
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
            if element_items is not None:
                if not isinstance(element_items, list) or not element_items:
                    errors.append("element_items 不能为空")
                else:
                    allowed_stages = {"hotspot", "source", "bill", "handoff", "overseas", "domestic"}
                    allowed_types = {"政治力量", "美国主体", "涉华事项"}
                    allowed_claims = {"事实", "推测", "无法确认"}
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
                        if claim not in allowed_claims:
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

    for line in info:
        print("[INFO]", line)
    for e in errors:
        print("[ERR ]", e)
    print("RESULT:", "PASS" if not errors else "FAIL")
    return 0 if not errors else 1


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1], sys.argv[2]))
