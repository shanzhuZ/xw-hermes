#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""03 HTTP 接口。

接收 02 传来的事件参数和 02 交付，先落到素材目录，再通过本套 Hermes 网关
的 /v1/runs 启动技能「多维分析与抓手识别」。

用法：
  python server.py
"""
from __future__ import print_function

import json
import os
import re
import threading
import time
import traceback
import uuid
from datetime import datetime

try:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
except ImportError:
    from BaseHTTPServer import BaseHTTPRequestHandler, HTTPServer
    from SocketServer import ThreadingMixIn

    class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
        daemon_threads = True

try:
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError, URLError
except ImportError:
    from urllib2 import Request, urlopen, HTTPError, URLError


HERE = os.path.dirname(os.path.abspath(__file__))
STAGE03 = os.path.dirname(HERE)
PROJECT_ROOT = os.path.dirname(STAGE03)
HERMES_HOME = os.path.join(PROJECT_ROOT, "hermes-home")
JOBS_DIR = os.path.join(HERE, "jobs")
MATERIAL_ROOT = os.path.join(STAGE03, "素材")
OUTPUT_ROOT = os.path.join(STAGE03, "输出")

HOST = os.environ.get("XW03_API_HOST", "0.0.0.0")
PORT = int(os.environ.get("XW03_API_PORT", "18003"))
GATEWAY_BASE = os.environ.get("HERMES_GATEWAY_URL", "http://127.0.0.1:8642").rstrip("/")
POLL_SECONDS = 15
EVENT_NAME_RE = re.compile(r"^[A-Za-z0-9_\-\u4e00-\u9fff]+$")
REQUIRED_02_KEYS = (
    "bill",
    "classification",
    "current_hotspot",
    "six_stage_dissection",
    "aggregated_materials",
)
OUTPUT_MARKERS = (
    "步骤0.md",
    "六阶段分析.md",
    "九方向分析.md",
    "抓手分析.md",
    "专题研判报告.md",
    "交接04.md",
    "入库.json",
)

_jobs_lock = threading.Lock()
_run_lock = threading.Lock()
_active_job_id = None


def now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def read_env_file(path):
    values = {}
    if not os.path.isfile(path):
        return values
    with open(path, "r", encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            values[name.strip()] = value.strip()
    return values


def gateway_key():
    env_key = os.environ.get("API_SERVER_KEY", "").strip()
    if env_key:
        return env_key
    return read_env_file(os.path.join(HERMES_HOME, ".env")).get("API_SERVER_KEY", "").strip()


def json_bytes(payload):
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def read_json_file(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json_file(path, payload):
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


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


def http_json(method, url, payload=None, headers=None, timeout=30):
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
        parsed = json.loads(text) if text else {}
        return resp.getcode(), parsed
    except HTTPError as exc:
        body = exc.read()
        text = body.decode("utf-8", "replace") if body else ""
        try:
            parsed = json.loads(text) if text else {}
        except Exception:
            parsed = {"error": text or str(exc)}
        return exc.code, parsed
    except URLError as exc:
        raise RuntimeError("无法连接 %s: %s" % (url, exc.reason))


def gateway_headers():
    key = gateway_key()
    if not key:
        raise RuntimeError("未找到 API_SERVER_KEY，请先执行项目配置脚本并启动网关")
    return {"Authorization": "Bearer " + key}


def gateway_health():
    try:
        code, payload = http_json("GET", GATEWAY_BASE + "/health", timeout=5)
        return code == 200, payload
    except Exception as exc:
        return False, {"error": str(exc)}


def event_name_of(body):
    for key in ("事件简称", "event_short_name", "event_id", "event"):
        value = body.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def delivery_of(body):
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
        return delivery
    return None


def search_enabled_of(body):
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
    if not isinstance(delivery, dict):
        return "缺少 02 交付 JSON"
    missing = [key for key in REQUIRED_02_KEYS if key not in delivery]
    if missing:
        return "02 交付缺少字段: " + "、".join(missing)
    materials = delivery.get("aggregated_materials")
    if not isinstance(materials, list) or not materials:
        return "02 交付的 aggregated_materials 不能为空"
    return ""


def material_dir(event_name):
    return os.path.join(MATERIAL_ROOT, event_name)


def output_dir(event_name):
    return os.path.join(OUTPUT_ROOT, event_name)


def save_delivery(event_name, delivery):
    folder = material_dir(event_name)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    target = os.path.join(folder, "02交付.json")
    if os.path.isfile(target):
        backup = os.path.join(folder, "02交付.上一轮.json")
        write_json_file(backup, read_json_file(target))
    write_json_file(target, delivery)
    return target


def build_prompt(event_name, search_on):
    if search_on:
        search_text = "本轮开启网上扩搜，按扩搜规则补搜。"
    else:
        search_text = "禁止联网搜索。02 没有的内容写无法确认。"
    return (
        "请使用技能「多维分析与抓手识别」，根据素材目录 {event} 中的 02交付.json "
        "完成整轮 03。{search}事件简称用 {event}。"
    ).format(event=event_name, search=search_text)


def output_status(event_name):
    folder = output_dir(event_name)
    files = {}
    for name in OUTPUT_MARKERS:
        files[name] = os.path.isfile(os.path.join(folder, name))
    return {
        "输出目录": folder,
        "文件": files,
        "产出齐全": all(files.values()),
    }


def start_gateway_run(prompt, job_id):
    body = {
        "input": prompt,
        "session_id": "xw03-" + job_id,
    }
    headers = gateway_headers()
    headers["Idempotency-Key"] = job_id
    code, payload = http_json(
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


def get_gateway_run(run_id):
    code, payload = http_json(
        "GET",
        GATEWAY_BASE + "/v1/runs/" + run_id,
        headers=gateway_headers(),
        timeout=30,
    )
    if code != 200:
        raise RuntimeError("查询网关任务失败: HTTP %s %s" % (code, json.dumps(payload, ensure_ascii=False)))
    return payload


def public_job(job):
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


def watch_job(job_id):
    try:
        job = load_job(job_id)
        if not job:
            return
        run_id = job.get("run_id")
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
                time.sleep(POLL_SECONDS)
                continue
            event_name = job.get("事件简称")
            out = output_status(event_name)
            fields["output"] = out
            if state == "completed":
                fields["status"] = "completed" if out.get("产出齐全") else "completed_with_gaps"
            elif state == "cancelled":
                fields["status"] = "cancelled"
            else:
                fields["status"] = "failed"
                fields["error"] = status.get("error") or ("网关任务结束: " + state)
            mark_job(job_id, **fields)
            break
    except Exception as exc:
        mark_job(job_id, status="failed", error=str(exc))
    finally:
        finish_active(job_id)


def submit_job(body):
    global _active_job_id
    event_name = event_name_of(body)
    err = validate_event_name(event_name)
    if err:
        return 400, {"ok": False, "error": err}

    delivery = delivery_of(body)
    material_file = os.path.join(material_dir(event_name), "02交付.json")
    if delivery is None:
        if os.path.isfile(material_file):
            delivery = read_json_file(material_file)
        else:
            return 400, {"ok": False, "error": "缺少 02 交付 JSON，且素材目录里也没有 02交付.json"}
    err = validate_delivery(delivery)
    if err:
        return 400, {"ok": False, "error": err}

    healthy, health = gateway_health()
    if not healthy:
        return 503, {"ok": False, "error": "Hermes 网关未就绪", "gateway": health}

    with _run_lock:
        if _active_job_id:
            current = load_job(_active_job_id) or {}
            if current.get("status") in ("queued", "running"):
                return 409, {
                    "ok": False,
                    "error": "已有 03 任务在执行",
                    "job_id": _active_job_id,
                    "事件简称": current.get("事件简称"),
                }
        job_id = "job_" + uuid.uuid4().hex[:16]
        _active_job_id = job_id

    try:
        saved = save_delivery(event_name, delivery)
        search_on = search_enabled_of(body)
        prompt = build_prompt(event_name, search_on)
        run_id, gateway_payload = start_gateway_run(prompt, job_id)
        job = {
            "job_id": job_id,
            "status": "queued",
            "事件简称": event_name,
            "扩搜开关": "开启" if search_on else "关闭",
            "素材文件": saved,
            "输出目录": output_dir(event_name),
            "run_id": run_id,
            "prompt": prompt,
            "created_at": now_text(),
            "updated_at": now_text(),
            "gateway": {"status": gateway_payload.get("status") or "queued"},
        }
        with _jobs_lock:
            save_job(job)
        worker = threading.Thread(target=watch_job, args=(job_id,))
        worker.daemon = True
        worker.start()
        return 202, {
            "ok": True,
            "job_id": job_id,
            "run_id": run_id,
            "status": "queued",
            "事件简称": event_name,
            "素材文件": saved,
            "查询": "/api/03/jobs/" + job_id,
        }
    except Exception as exc:
        finish_active(job_id)
        return 500, {"ok": False, "error": str(exc)}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("[%s] %s" % (now_text(), fmt % args))

    def _send(self, code, payload):
        body = json_bytes(payload)
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/health", "/api/03/health"):
            healthy, health = gateway_health()
            self._send(200 if healthy else 503, {
                "ok": healthy,
                "service": "xw-03-api",
                "gateway": GATEWAY_BASE,
                "gateway_health": health,
            })
            return
        if path == "/api/03/jobs":
            self._send(200, {"ok": True, "jobs": [public_job(item) for item in list_jobs()]})
            return
        if path.startswith("/api/03/jobs/"):
            job_id = path[len("/api/03/jobs/"):].strip("/")
            job = load_job(job_id)
            if not job:
                self._send(404, {"ok": False, "error": "任务不存在"})
                return
            if job.get("事件简称"):
                job = dict(job)
                job["output"] = output_status(job["事件简称"])
            self._send(200, {"ok": True, "job": public_job(job)})
            return
        self._send(404, {"ok": False, "error": "接口不存在"})

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path not in ("/api/03/run", "/api/03/start"):
            self._send(404, {"ok": False, "error": "接口不存在"})
            return
        try:
            body = self._read_json()
        except Exception:
            self._send(400, {"ok": False, "error": "请求体必须是 JSON"})
            return
        if not isinstance(body, dict):
            self._send(400, {"ok": False, "error": "请求体必须是 JSON 对象"})
            return
        code, payload = submit_job(body)
        self._send(code, payload)


def main():
    if not os.path.isdir(JOBS_DIR):
        os.makedirs(JOBS_DIR)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print("03 接口已启动: http://%s:%s" % (HOST, PORT))
    print("网关地址: %s" % GATEWAY_BASE)
    print("POST /api/03/run  接收 02 参数并启动 03")
    print("GET  /api/03/jobs/{job_id}  查询任务")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("03 接口已停止")
    finally:
        server.server_close()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        raise
