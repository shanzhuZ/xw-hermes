# -*- coding: utf-8 -*-
"""任务下发：校验入参、落素材、先写任务头、再调 Hermes。"""

from __future__ import print_function

import os
import threading
import time
import uuid

from 公共 import (
    EVENT_NAME_RE,
    INGEST_ROOT,
    PYTHON_CMD,
    REQUIRED_02_KEYS,
    TMP_DIR,
    get_logger,
    material_dir,
    now_text,
    output_dir,
    read_json_file,
    write_json_file,
)
from 任务头入库 import bind_gateway_run, extract_task_fields, save_task_header
from 任务调度状态 import mark_dispatch_failed, mark_dispatch_in_progress
from 状态查询 import (
    finish_active,
    gateway_health,
    mark_job,
    save_job,
    start_gateway_run,
    try_occupy_active,
    watch_job,
)


def event_name_of(body):
    """从请求体取事件简称。"""
    for key in ("事件简称", "event_short_name", "event_id", "event"):
        value = body.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def delivery_of(body):
    """
    取出 02 交付对象。
    优先 body['02交付']；也可扁平传五个主字段。
    """
    if isinstance(body.get("02交付"), dict):
        return body.get("02交付")
    if isinstance(body.get("payload"), dict):
        return body.get("payload")
    if isinstance(body.get("delivery"), dict):
        return body.get("delivery")
    if all(key in body for key in REQUIRED_02_KEYS):
        delivery = {}
        for key in REQUIRED_02_KEYS:
            delivery[key] = body.get(key)
        # 扁平传参时，任务头字段也可能在同层
        for key in ("task_id", "title", "keyword_list", "entity_disambiguation"):
            if key in body and key not in delivery:
                delivery[key] = body.get(key)
        return delivery
    return None


def search_enabled_of(body):
    """是否开启网上扩搜。"""
    if body.get("扩搜") is True or body.get("开启网上扩搜") is True:
        return True
    text = str(body.get("扩搜开关") or body.get("search") or "").strip()
    return text in ("开启", "true", "True", "1", "on")


def validate_event_name(name):
    if not name:
        return "缺少事件简称"
    if not EVENT_NAME_RE.match(name):
        return "事件简称只能包含中文、字母、数字、下划线和短横线"
    if name in (".", ".."):
        return "事件简称不合法"
    return ""


def validate_delivery(delivery):
    """校验 02 业务主字段 + 任务头 task_id。"""
    if not isinstance(delivery, dict):
        return "缺少 02 交付 JSON"
    missing = [key for key in REQUIRED_02_KEYS if key not in delivery]
    if missing:
        return "02 交付缺少字段: " + "、".join(missing)
    materials = delivery.get("aggregated_materials")
    if not isinstance(materials, list) or not materials:
        return "02 交付的 aggregated_materials 不能为空"
    try:
        extract_task_fields(delivery)
    except Exception as exc:
        return str(exc)
    return ""


def save_delivery(event_name, delivery):
    """把本轮 02 交付落到素材目录（含任务头 4 字段原样保留）。"""
    folder = material_dir(event_name)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    target = os.path.join(folder, "02交付.json")
    if os.path.isfile(target):
        backup = os.path.join(folder, "02交付.上一轮.json")
        write_json_file(backup, read_json_file(target))
    write_json_file(target, delivery)
    return target


def build_prompt(event_name, task_id, search_on):
    """
    发给 Hermes 的指令。
    网关没有业务 metadata，因此把 task_id 写进 input，
    后续入库命令必须带同一 task_id 去查任务头盖章。
    """
    if search_on:
        search_text = "本轮开启网上扩搜，按扩搜规则补搜。"
    else:
        search_text = "禁止联网搜索。02 没有的内容写无法确认。"
    # 入库脚本和临时 JSON 都用本机绝对路径，Windows/Linux 通用（不再写 %TEMP%\ 与反斜杠相对路径）
    tables = (
        ("xw_event_list", "payload"),
        ("xw_event_graph", "graph"),
        ("xw_event_direction", "directions"),
        ("xw_event_relation", "relation"),
        ("xw_entity_list", "entities"),
        ("xw_summary_info", "summary"),
    )
    commands = []
    for table, suffix in tables:
        script = os.path.join(INGEST_ROOT, table, table + ".py")
        payload = os.path.join(TMP_DIR, "xw03_%s_%s.json" % (event_name, suffix))
        commands.append('%s "%s" ingest %s --task-id %s --payload "%s"' % (
            PYTHON_CMD, script, event_name, task_id, payload))
    return (
        "请使用技能「多维分析与抓手识别」，根据素材目录 {event} 中的 02交付.json "
        "完成整轮 03。{search}事件简称用 {event}。本轮 task_id={task_id}。"
        "正式产出只认 Elasticsearch 六个索引：xw_event_list（按《字段说明.docx》的事件列表 JSON）、"
        "xw_event_graph（按《数据示例全景图.docx》的全景图 JSON）、"
        "xw_event_direction（按《xw业务方向聚合.docx》的业务方向聚合 JSON）、"
        "xw_event_relation（按《关系图字段.docx》的关系图 JSON）、"
        "xw_entity_list（按《清单.docx》的实体清单 JSON）、"
        "xw_summary_info（按《xw概要页.docx》的概要页 JSON），六者都入库才算完成。"
        "禁止写输出目录 md、禁止写入库.json、禁止写交接04，也不再写其他业务表。"
        "六份临时 JSON 一起质检 PASS 后分别入库，入库命令必须带 "
        "--task-id {task_id} 与 --payload <临时 JSON>，临时 JSON 放在 {tmp}，按下面路径写并入库：{commands}。"
        "不要编造 task_id，不要省略。"
        "入库失败时只按报错修改 JSON 后重试 ingest。"
        "禁止执行 create、create --recreate、删除索引或清空表。"
        "mapping 类型冲突时停止入库，把报错留给运维，不得自行重建。"
    ).format(event=event_name, search=search_text, task_id=task_id,
             tmp=TMP_DIR, commands="；".join(commands))


def submit_job(body):
    """
    接收 /api/03/run 请求体，完成：
    1. 校验
    2. 落 02 素材
    3. 任务头入库（xw_03_task）
    4. 调 Hermes
    5. 内存登记运行态 + 后台轮询（不落 job JSON；状态写 xw_03_task）
    """
    log = get_logger()
    event_name = event_name_of(body)
    err = validate_event_name(event_name)
    if err:
        log.warning("任务下发拒绝 事件简称=%s 原因=%s", event_name, err)
        return 400, {"ok": False, "error": err}

    delivery = delivery_of(body)
    material_file = os.path.join(material_dir(event_name), "02交付.json")
    if delivery is None:
        if os.path.isfile(material_file):
            delivery = read_json_file(material_file)
        else:
            log.warning("任务下发拒绝 事件简称=%s 原因=缺少 02 交付 JSON", event_name)
            return 400, {"ok": False, "error": "缺少 02 交付 JSON，且素材目录里也没有 02交付.json"}
    raw_task_id = delivery.get("task_id") if isinstance(delivery, dict) else ""
    raw_title = delivery.get("title") if isinstance(delivery, dict) else ""
    err = validate_delivery(delivery)
    if err:
        log.warning("任务下发拒绝 task_id=%s title=%s 事件简称=%s 原因=%s",
                    raw_task_id, raw_title, event_name, err)
        return 400, {"ok": False, "error": err}

    healthy, health = gateway_health()
    if not healthy:
        log.warning("任务下发拒绝 task_id=%s title=%s 事件简称=%s 原因=Hermes 网关未就绪 %s",
                    raw_task_id, raw_title, event_name, health)
        return 503, {"ok": False, "error": "Hermes 网关未就绪", "gateway": health}

    job_id = "job_" + uuid.uuid4().hex[:16]
    # 每任务独立 session（xw03-{job_id}），允许并行；登记进行中集合，不再互斥拦截
    try_occupy_active(job_id)

    task_fields = extract_task_fields(delivery)
    task_id = task_fields["task_id"]
    title = task_fields["title"]
    search_on = search_enabled_of(body)
    log.info(
        "收到任务 task_id=%s title=%s 事件简称=%s keyword_list=%s 扩搜=%s job_id=%s 素材条数=%s",
        task_id,
        title,
        event_name,
        ",".join([str(item) for item in task_fields["keyword_list"]]),
        "开启" if search_on else "关闭",
        job_id,
        len(delivery.get("aggregated_materials") or []),
    )

    try:
        # 1) 素材落盘（过渡期仍保留文件；任务头以 ES 为准）
        saved = save_delivery(event_name, delivery)

        # 2) 先写任务头，再下发 Hermes
        task_doc = save_task_header(
            event_id=event_name,
            delivery=delivery,
            job_id=job_id,
            search_enabled=search_on,
            status="accepted",
        )

        # 3) 调网关
        prompt = build_prompt(event_name, task_id, search_on)
        run_id, gateway_payload = start_gateway_run(prompt, job_id)
        bind_gateway_run(task_id, run_id, status="queued")

        # 4) 上游调度表：下发成功后 state_status = in progress
        mark_dispatch_in_progress(task_id)

        # 5) 内存运行态（仅供本进程轮询；正式状态在 xw_03_task）
        job = {
            "job_id": job_id,
            "task_id": task_id,
            "title": task_doc.get("title") or "",
            "status": "queued",
            "事件简称": event_name,
            "扩搜开关": "开启" if search_on else "关闭",
            "素材文件": saved,
            "输出目录": output_dir(event_name),
            "run_id": run_id,
            "prompt": prompt,
            "created_at": now_text(),
            "updated_at": now_text(),
            "started_ts": time.time(),
            "gateway": {"status": gateway_payload.get("status") or "queued"},
        }
        save_job(job)

        worker = threading.Thread(target=watch_job, args=(job_id,))
        worker.daemon = True
        worker.start()

        log.info("任务已下发 task_id=%s title=%s 事件简称=%s job_id=%s run_id=%s session=xw03-%s",
                 task_id, title, event_name, job_id, run_id, job_id)
        return 202, {
            "ok": True,
            "job_id": job_id,
            "task_id": task_id,
            "run_id": run_id,
            "status": "queued",
            "事件简称": event_name,
            "素材文件": saved,
            "查询": "/api/03/tasks/" + task_id,
        }
    except Exception as exc:
        log.exception("任务下发失败 task_id=%s title=%s 事件简称=%s job_id=%s 错误=%s",
                      task_id, title, event_name, job_id, exc)
        finish_active(job_id)
        try:
            from 任务头入库 import update_task_status
            update_task_status(task_id, "failed")
        except Exception:
            pass
        # 若已写入 in progress 或调度表已有该任务，一并标 failed
        try:
            mark_dispatch_failed(task_id)
        except Exception:
            pass
        return 500, {"ok": False, "error": str(exc), "task_id": task_id, "job_id": job_id}
