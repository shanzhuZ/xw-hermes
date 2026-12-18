# -*- coding: utf-8 -*-
"""状态查询：本地 job 落盘、产出扫描、网关轮询。"""

from __future__ import print_function

import os
import threading
import time

from 公共 import (
    GATEWAY_BASE,
    JOBS_DIR,
    OUTPUT_MARKERS,
    POLL_SECONDS,
    json_bytes,
    now_text,
    output_dir,
    read_json_file,
    write_json_file,
)
from 任务头入库 import update_task_status
from 任务调度状态 import mark_dispatch_ending, mark_dispatch_failed
from 完成校验 import wait_business_complete

try:
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError, URLError
except ImportError:
    from urllib2 import Request, urlopen, HTTPError, URLError

# 本地任务文件读写锁；同一时间只允许一个 03 在跑
_jobs_lock = threading.Lock()
_run_lock = threading.Lock()
_active_job_id = None


def job_path(job_id):
    return os.path.join(JOBS_DIR, job_id + ".json")


def save_job(job):
    job["updated_at"] = now_text()
    write_json_file(job_path(job["job_id"]), job)


def load_job(job_id):
    path = job_path(job_id)
    if not os.path.isfile(path):
        return None
    return read_json_file(path)


def list_jobs():
    items = []
    if not os.path.isdir(JOBS_DIR):
        return items
    for name in os.listdir(JOBS_DIR):
        if not name.endswith(".json"):
            continue
        try:
            items.append(read_json_file(os.path.join(JOBS_DIR, name)))
        except Exception:
            continue
    items.sort(key=lambda item: item.get("created_at") or "", reverse=True)
    return items


def public_job(job):
    """对外返回时去掉过长 prompt。"""
    data = dict(job)
    data.pop("prompt", None)
    return data


def mark_job(job_id, **fields):
    with _jobs_lock:
        job = load_job(job_id)
        if not job:
            return None
        job.update(fields)
        save_job(job)
        return job


def finish_active(job_id):
    global _active_job_id
    with _run_lock:
        if _active_job_id == job_id:
            _active_job_id = None


def get_active_job_id():
    return _active_job_id


def try_occupy_active(job_id):
    """抢占当前执行槽；已被占用返回占用中的 job 信息。"""
    global _active_job_id
    with _run_lock:
        if _active_job_id:
            current = load_job(_active_job_id) or {}
            if current.get("status") in ("queued", "running"):
                return False, {
                    "job_id": _active_job_id,
                    "事件简称": current.get("事件简称"),
                    "task_id": current.get("task_id"),
                }
        _active_job_id = job_id
        return True, None


def output_status(event_name):
    """扫描输出目录文件是否齐备。"""
    folder = output_dir(event_name)
    files = {}
    for name in OUTPUT_MARKERS:
        files[name] = os.path.isfile(os.path.join(folder, name))
    return {
        "输出目录": folder,
        "文件": files,
        "产出齐全": all(files.values()),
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
        timeout=30,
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
        print("[%s] 回写 xw_task_dispatch failed 失败 task_id=%s: %s" % (
            now_text(), task_id, exc,
        ))


def watch_job(job_id):
    """后台轮询网关状态；成功 ending，失败/取消/入库不齐则 failed。"""
    try:
        job = load_job(job_id)
        if not job:
            return
        run_id = job.get("run_id")
        task_id = job.get("task_id") or ""
        while True:
            status = get_gateway_run(run_id)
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
                mark_job(job_id, **fields)
                if task_id:
                    try:
                        update_task_status(task_id, fields["status"])
                    except Exception:
                        pass
                time.sleep(POLL_SECONDS)
                continue

            event_name = job.get("事件简称")
            # 文件扫描仅供人工查看，不再作为 ending 条件
            out = output_status(event_name)
            fields["output"] = out
            dispatch_failed = False

            if state == "completed":
                # C：网关完成 + 五张业务表按 task_id 入库齐套 → ending；不齐 → failed
                if task_id and event_name:
                    mark_job(job_id, status="finalizing", gateway_status=state, output=out)
                    ok, detail = wait_business_complete(task_id, event_name)
                    fields["完成校验"] = detail
                    if ok:
                        fields["status"] = "completed"
                        # 上游调度表：state_status=ending；当前也写 status=ending（后者可能后续取消）
                        mark_dispatch_ending(task_id)
                        fields["dispatch_state_status"] = "ending"
                        fields["dispatch_status"] = "ending"
                    else:
                        fields["status"] = "failed"
                        fields["error"] = detail.get("error") or "业务表入库未齐套"
                        dispatch_failed = True
                else:
                    fields["status"] = "failed"
                    fields["error"] = "缺少 task_id 或事件简称，无法做完成校验"
                    dispatch_failed = True
            elif state == "cancelled":
                # 取消按失败处理
                fields["status"] = "failed"
                fields["error"] = status.get("error") or "网关任务已取消"
                dispatch_failed = True
            else:
                # 含 gateway status=failed 及其他非成功终态
                fields["status"] = "failed"
                fields["error"] = status.get("error") or ("网关任务结束: " + state)
                dispatch_failed = True

            if dispatch_failed:
                _safe_mark_dispatch_failed(task_id)
                fields["dispatch_state_status"] = "failed"

            mark_job(job_id, **fields)
            if task_id:
                try:
                    update_task_status(task_id, fields["status"])
                except Exception:
                    pass
            break
    except Exception as exc:
        mark_job(job_id, status="failed", error=str(exc))
        job = load_job(job_id) or {}
        task_id = job.get("task_id") or ""
        if task_id:
            try:
                update_task_status(task_id, "failed")
            except Exception:
                pass
            _safe_mark_dispatch_failed(task_id)
    finally:
        finish_active(job_id)


def build_job_view(job):
    """单任务查询时附带最新产出扫描。"""
    if not job:
        return None
    data = dict(job)
    if data.get("事件简称"):
        data["output"] = output_status(data["事件简称"])
    return public_job(data)
