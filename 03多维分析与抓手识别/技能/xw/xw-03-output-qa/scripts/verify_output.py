#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""03 多维分析与抓手识别 产出自检。用法：python verify_output.py <输出事件目录> <素材事件目录>"""
import json, os, re, sys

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

    mats = json.load(open(os.path.join(mat_dir, "素材.json"), encoding="utf-8"))["素材列表"]
    mids = {m["素材ID"] for m in mats}
    by_stage, by_dir = {}, {}
    for m in mats:
        by_stage[m.get("阶段", "?")] = by_stage.get(m.get("阶段", "?"), 0) + 1
        by_dir[m.get("方向编号", "?")] = by_dir.get(m.get("方向编号", "?"), 0) + 1
    info.append("素材总数 %d；按阶段 %s；按方向 %s" % (len(mats), by_stage, by_dir))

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
            if search_count > 12:
                errors.append("扩搜次数超过整轮上限12: %d" % search_count)
            used_m = re.search(r"已用次数\s*[:：]\s*(\d+)", rec)
            if used_m and int(used_m.group(1)) != search_count:
                errors.append("扩搜记录已用次数与表格行数不一致: %s / %d" % (used_m.group(1), search_count))
    else:
        info.append("扩搜关闭或旧稿未开扩搜")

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
        info.append("报告引用条目 %d 条" % len(refs))

    mref = re.compile(r"\[(M\d{3})\]|R?M(M\d{3})")
    sref = re.compile(r"\[(S\d{3})\]")
    for root, _, fs in os.walk(out_dir):
        for f in fs:
            if not f.endswith(".md") or f == "交接04.md":
                continue
            p = os.path.join(root, f)
            t = read(p)
            used = set()
            for a, b in mref.findall(t):
                used.add(a or ("M" + (b or "")))
            bad = sorted(x for x in used if x and x not in mids)
            if bad:
                errors.append("%s 引用了素材目录不存在的编号: %s" % (os.path.relpath(p, out_dir), bad))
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
        e = read(ex); v = read(vf)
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
