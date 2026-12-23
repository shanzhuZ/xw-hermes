# -*- coding: utf-8 -*-
"""状态查询：内存中的运行态、网关轮询；正式状态以 ES xw_03_task 为准。"""

from __future__ import print_function

import os
import threading
import time

from 公共 import (
    GATEWAY_BASE,
    OUTPUT_MARKERS,
    POLL_SECONDS,
    get_logger,
    json_bytes,
    now_text,
    output_dir,
)
from 任务头入库 import get_task_header, update_task_status
from 任务调度状态 import mark_dispatch_ending, mark_dispatch_failed
from 完成校验 import wait_business_complete

# 单次查询网关任务状态的超时秒数
GATEWAY_POLL_TIMEOUT = int(os.environ.get("XW03_GATEWAY_POLL_TIMEOUT", "60"))
# 允许连续查询网关失败的次数，超过才判任务失败（默认 20 次，按 15 秒轮询约 5 分钟）
GATEWAY_POLL_MAX_ERRORS = int(os.environ.get("XW03_GATEWAY_POLL_MAX_ERRORS", "20"))

try:
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError, URLError
except ImportError:
    from urllib2 import Request, urlopen, HTTPError, URLError

# 运行中任务：仅内存，不落 job JSON。每任务独立 session（xw03-{job_id}）
_jobs_lock = threading.Lock()
_run_lock = threading.Lock()
_jobs = {}  # job_id -> dict
_active_job_ids = set()


def save_job(job):
    """写入/覆盖内存中的运行态。"""
    job = dict(job)
    job["updated_at"] = now_text()
    job_id = job.get("job_id")
    if not job_id:
        raise RuntimeError("job 缺少 job_id")
    with _jobs_lock:
        _jobs[job_id] = job
    return job


def load_job(job_id):
    with _jobs_lock:
        job = _jobs.get(job_id)
        return dict(job) if job else None


def list_jobs():
    """当前进程内存中的任务（含已结束、尚未被覆盖的）。"""
    with _jobs_lock:
        items = [dict(job) for job in _jobs.values()]
    items.sort(key=lambda item: item.get("created_at") or "", reverse=True)
    return items


def public_job(job):
    """对外返回时去掉过长 prompt。"""
    if not job:
        return None
    data = dict(job)
    data.pop("prompt", None)
    return data


def mark_job(job_id, **fields):
    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            return None
        job.update(fields)
        job["updated_at"] = now_text()
        _jobs[job_id] = job
        return dict(job)


def finish_active(job_id):
    with _run_lock:
        _active_job_ids.discard(job_id)


def get_active_job_id():
    """兼容旧调用：返回任意一个进行中的 job_id，没有则 None。"""
    with _run_lock:
        for job_id in _active_job_ids:
            return job_id
    return None


def list_active_job_ids():
    with _run_lock:
        return list(_active_job_ids)


def try_occupy_active(job_id):
    """登记进行中任务。每任务独立 session（xw03-{job_id}），允许多任务并行。"""
    with _run_lock:
        _active_job_ids.add(job_id)
        return True, None


def output_status(event_name):
    """兼容扫描；正式完成条件已改为 ES xw_event_list、xw_event_graph、xw_event_direction、xw_event_relation、xw_entity_list、xw_summary_info 都已入库本任务文档。"""
    folder = output_dir(event_name)
    files = {}
    for name in OUTPUT_MARKERS:
        files[name] = os.path.isfile(os.path.join(folder, name))
    return {
        "输出目录": folder,
        "文件": files,
        "产出齐全": None,
        "说明": "正式产出只认 ES xw_event_list 事件列表、xw_event_graph 全景图、xw_event_direction 方向聚合、xw_event_relation 关系图、xw_entity_list 实体清单与 xw_summary_info 概要页，不再要求 md / 入库.json / 交接04",
    }


def _http_json(method, url, payload=None, headers=None, timeout=30):
    data = None
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    if payload is not None:
        data = json_bytes(payload)
        req_headers["Content-Type"] = "application/json; charset=utf-8"
    req = Request(url, data=data, headers=req_headers)
    req.get_method = lambda: method
    try:
        resp = urlopen(req, timeout=timeout)
        body = resp.read()
        text = body.decode("utf-8") if body else ""
        import json
        parsed = json.loads(text) if text else {}
        return resp.getcode(), parsed
    except HTTPError as exc:
        body = exc.read()
        text = body.decode("utf-8", "replace") if body else ""
        import json
        try:
            parsed = json.loads(text) if text else {}
        except Exception:
            parsed = {"error": text or str(exc)}
        return exc.code, parsed
    except URLError as exc:
        raise RuntimeError("无法连接 %s: %s" % (url, exc.reason))


def gateway_key():
    from 公共 import HERMES_HOME, read_env_file
    env_key = os.environ.get("API_SERVER_KEY", "").strip()
    if env_key:
        return env_key
    return read_env_file(os.path.join(HERMES_HOME, ".env")).get("API_SERVER_KEY", "").strip()


def gateway_headers():
    key = gateway_key()
    if not key:
        raise RuntimeError("未找到 API_SERVER_KEY，请先执行项目配置脚本并启动网关")
    return {"Authorization": "Bearer " + key}


def gateway_health():
    try:
        code, payload = _http_json("GET", GATEWAY_BASE + "/health", timeout=5)
        return code == 200, payload
    except Exception as exc:
        return False, {"error": str(exc)}


def get_gateway_run(run_id):
    code, payload = _http_json(
        "GET",
        GATEWAY_BASE + "/v1/runs/" + run_id,
        headers=gateway_headers(),
        # 长任务时网关响应慢，放宽单次查询超时
        timeout=GATEWAY_POLL_TIMEOUT,
    )
    if code != 200:
        import json
        raise RuntimeError("查询网关任务失败: HTTP %s %s" % (code, json.dumps(payload, ensure_ascii=False)))
    return payload


def start_gateway_run(prompt, job_id):
    """向 Hermes /v1/runs 下发，只传 input + session_id。"""
    import json
    body = {
        "input": prompt,
        "session_id": "xw03-" + job_id,
    }
    headers = gateway_headers()
    headers["Idempotency-Key"] = job_id
    code, payload = _http_json(
        "POST",
        GATEWAY_BASE + "/v1/runs",
        payload=body,
        headers=headers,
        timeout=60,
    )
    if code not in (200, 202):
        raise RuntimeError("网关拒绝启动 03: HTTP %s %s" % (code, json.dumps(payload, ensure_ascii=False)))
    run_id = payload.get("run_id") or payload.get("id")
    if not run_id:
        raise RuntimeError("网关未返回 run_id: " + json.dumps(payload, ensure_ascii=False))
    return run_id, payload


def _safe_mark_dispatch_failed(task_id):
    """回写上游 failed；失败只记日志，不打断主流程。"""
    if not task_id:
        return
    try:
        mark_dispatch_failed(task_id)
    except Exception as exc:
        get_logger().warning("回写 xw_task_dispatch failed 失败 task_id=%s 错误=%s", task_id, exc)


def _elapsed_text(job):
    """任务从下发到现在的耗时，形如 12分34秒。"""
    started = (job or {}).get("started_ts")
    if not started:
        return ""
    seconds = int(time.time() - float(started))
    return "%d分%02d秒" % (seconds // 60, seconds % 60)


def _check_summary(detail):
    """完成校验结果压成一行，便于写日志。"""
    if not isinstance(detail, dict):
        return ""
    items = detail.get("items") or []
    return "；".join([str(item.get("message") or "") for item in items if isinstance(item, dict)])


def _task_view_from_es(task_doc, memory_job=None):
    """用 ES 任务头拼对外视图；内存运行态可补 gateway / 完成校验。"""
    if not task_doc:
        return None
    view = {
        "task_id": task_doc.get("task_id"),
        "job_id": task_doc.get("job_id") or "",
        "title": task_doc.get("title") or "",
        "status": task_doc.get("status") or "",
        "事件简称": task_doc.get("event_id") or "",
        "run_id": task_doc.get("gateway_run_id") or "",
        "created_at": task_doc.get("created_at") or "",
        "updated_at": task_doc.get("updated_at") or "",
        "search_enabled": task_doc.get("search_enabled"),
        "error": task_doc.get("error"),
        "source": "xw_03_task",
    }
    if memory_job:
        view["gateway"] = memory_job.get("gateway")
        view["gateway_status"] = memory_job.get("gateway_status")
        if memory_job.get("完成校验") is not None:
            view["完成校验"] = memory_job.get("完成校验")
        if memory_job.get("error"):
            view["error"] = memory_job.get("error")
        if memory_job.get("status"):
            # 进程内轮询态优先（比 ES 更新更及时）
            view["status"] = memory_job.get("status")
        view["source"] = "memory+xw_03_task"
    return view


def build_task_view(task_id):
    """按 task_id 查状态：ES 任务头 + 可选内存运行态。"""
    task_id = (task_id or "").strip()
    if not task_id:
        return None
    task_doc = get_task_header(task_id)
    if not task_doc:
        return None
    memory_job = None
    job_id = task_doc.get("job_id") or ""
    if job_id:
        memory_job = load_job(job_id)
    return _task_view_from_es(task_doc, memory_job)


def build_job_view(job_id):
    """按 job_id 查状态：先内存，再按 ES job_id 反查任务头。"""
    job_id = (job_id or "").strip()
    if not job_id:
        return None
    memory_job = load_job(job_id)
    if memory_job and memory_job.get("task_id"):
        task_doc = get_task_header(memory_job.get("task_id"))
        if task_doc:
            return _task_view_from_es(task_doc, memory_job)
        return public_job(memory_job)
    # 进程重启后内存没有，从 ES 按 job_id 搜
    from 任务头入库 import find_task_by_job_id
    task_doc = find_task_by_job_id(job_id)
    if not task_doc:
        return None
    return _task_view_from_es(task_doc, None)


def watch_job(job_id):
    """后台轮询网关状态；成功 ending，失败/取消/入库不齐则 failed。状态写 ES，不落盘。"""
    log = get_logger()
    job = {}
    task_id = ""
    title = ""
    try:
        job = load_job(job_id)
        if not job:
            return
        run_id = job.get("run_id")
        task_id = job.get("task_id") or ""
        title = job.get("title") or ""
        last_status = job.get("status") or ""
        poll_errors = 0
        while True:
            try:
                status = get_gateway_run(run_id)
            except Exception as exc:
                # 网关偶发超时/断连不直接判失败，连续失败超过上限才交给外层按失败处理
                poll_errors += 1
                if poll_errors > GATEWAY_POLL_MAX_ERRORS:
                    raise RuntimeError("连续 %s 次查询网关失败，最后一次：%s" % (poll_errors, exc))
                log.warning("查询网关失败 task_id=%s title=%s job_id=%s 第 %s/%s 次 已耗时=%s 错误=%s",
                            task_id, title, job_id, poll_errors, GATEWAY_POLL_MAX_ERRORS,
                            _elapsed_text(job), exc)
                time.sleep(POLL_SECONDS)
                continue
            if poll_errors:
                log.info("网关查询已恢复 task_id=%s title=%s job_id=%s 此前连续失败 %s 次",
                         task_id, title, job_id, poll_errors)
                poll_errors = 0
            state = str(status.get("status") or "")
            fields = {
                "gateway_status": state,
                "gateway": {
                    "status": state,
                    "error": status.get("error"),
                    "output": status.get("output"),
                },
            }
            if state in ("queued", "running", "waiting_for_approval", "pending"):
                fields["status"] = "running" if state != "queued" else "queued"
                # 只在状态变化时记一行，避免每 15 秒刷屏
                if fields["status"] != last_status:
                    log.info("任务状态 task_id=%s title=%s job_id=%s %s -> %s 网关=%s 已耗时=%s",
                             task_id, title, job_id, last_status, fields["status"], state,
                             _elapsed_text(job))
                    last_status = fields["status"]
                mark_job(job_id, **fields)
                if task_id:
                    try:
                        update_task_status(task_id, fields["status"])
                    except Exception:
                        pass
                time.sleep(POLL_SECONDS)
                continue

            event_name = job.get("事件简称")
            out = output_status(event_name)
            fields["output"] = out
            dispatch_failed = False
            error_text = ""

            if state == "completed":
                if task_id and event_name:
                    log.info("任务状态 task_id=%s title=%s job_id=%s 网关已完成，开始校验事件列表、全景图、方向聚合、关系图、实体清单与概要页入库 已耗时=%s",
                             task_id, title, job_id, _elapsed_text(job))
                    mark_job(job_id, status="finalizing", gateway_status=state, output=out)
                    if task_id:
                        try:
                            update_task_status(task_id, "finalizing")
                        except Exception:
                            pass
                    ok, detail = wait_business_complete(task_id, event_name)
                    fields["完成校验"] = detail
                    if ok:
                        fields["status"] = "completed"
                        mark_dispatch_ending(task_id)
                        fields["dispatch_state_status"] = "ending"
                        fields["dispatch_status"] = "ending"
                    else:
                        fields["status"] = "failed"
                        error_text = detail.get("error") or "事件列表、全景图、方向聚合、关系图、实体清单或概要页未入库"
                        fields["error"] = error_text
                        dispatch_failed = True
                else:
                    fields["status"] = "failed"
                    error_text = "缺少 task_id 或事件简称，无法做完成校验"
                    fields["error"] = error_text
                    dispatch_failed = True
            elif state == "cancelled":
                fields["status"] = "failed"
                error_text = status.get("error") or "网关任务已取消"
                fields["error"] = error_text
                dispatch_failed = True
            else:
                fields["status"] = "failed"
                error_text = status.get("error") or ("网关任务结束: " + state)
                fields["error"] = error_text
                dispatch_failed = True

            if dispatch_failed:
                _safe_mark_dispatch_failed(task_id)
                fields["dispatch_state_status"] = "failed"

            mark_job(job_id, **fields)
            if task_id:
                try:
                    extra = {}
                    if error_text:
                        extra["error"] = error_text
                    update_task_status(task_id, fields["status"], **extra)
                except Exception:
                    pass
            if fields["status"] == "completed":
                log.info("任务结束 task_id=%s title=%s 事件简称=%s job_id=%s run_id=%s 结果=completed 耗时=%s 校验=%s",
                         task_id, title, event_name, job_id, run_id, _elapsed_text(job),
                         _check_summary(fields.get("完成校验")))
            else:
                log.warning("任务结束 task_id=%s title=%s 事件简称=%s job_id=%s run_id=%s 结果=failed 网关=%s 耗时=%s 原因=%s 校验=%s",
                            task_id, title, event_name, job_id, run_id, state, _elapsed_text(job),
                            error_text, _check_summary(fields.get("完成校验")))
            break
    except Exception as exc:
        log.exception("任务轮询异常 task_id=%s title=%s job_id=%s 耗时=%s 错误=%s",
                      task_id, title, job_id, _elapsed_text(job), exc)
        mark_job(job_id, status="failed", error=str(exc))
        job = load_job(job_id) or {}
        task_id = job.get("task_id") or ""
        if task_id:
            try:
                update_task_status(task_id, "failed", error=str(exc))
            except Exception:
                pass
            _safe_mark_dispatch_failed(task_id)
    finally:
        finish_active(job_id)
