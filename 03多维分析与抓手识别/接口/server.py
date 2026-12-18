# -*- coding: utf-8 -*-
"""03 HTTP 服务入口。

只负责监听端口和路由分发，业务逻辑拆到：
- 任务下发.py：校验、落素材、任务头入库、调 Hermes
- 任务头入库.py：xw_03_task 写入/更新
- 状态查询.py：本地 job、网关轮询、产出扫描
- 公共.py：路径与工具函数

用法：
  python server.py
"""
from __future__ import print_function

import os
import sys
import traceback

# 保证从任意工作目录启动都能 import 同目录中文模块
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from 公共 import GATEWAY_BASE, HOST, PORT, ensure_jobs_dir, json_bytes, now_text
from 任务下发 import submit_job
from 状态查询 import build_job_view, gateway_health, list_jobs, load_job, public_job

try:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
except ImportError:
    from BaseHTTPServer import BaseHTTPRequestHandler, HTTPServer
    from SocketServer import ThreadingMixIn

    class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
        daemon_threads = True


class Handler(BaseHTTPRequestHandler):
    """HTTP 处理器：健康检查、任务下发、任务查询。"""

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
        import json
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        path = self.path.split("?", 1)[0]

        # 健康检查：本服务 + 网关
        if path in ("/health", "/api/03/health"):
            healthy, health = gateway_health()
            self._send(200 if healthy else 503, {
                "ok": healthy,
                "service": "xw-03-api",
                "gateway": GATEWAY_BASE,
                "gateway_health": health,
            })
            return

        # 任务列表
        if path == "/api/03/jobs":
            self._send(200, {"ok": True, "jobs": [public_job(item) for item in list_jobs()]})
            return

        # 单任务状态
        if path.startswith("/api/03/jobs/"):
            job_id = path[len("/api/03/jobs/"):].strip("/")
            job = load_job(job_id)
            if not job:
                self._send(404, {"ok": False, "error": "任务不存在"})
                return
            self._send(200, {"ok": True, "job": build_job_view(job)})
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
        # 真正下发逻辑在 任务下发.submit_job
        code, payload = submit_job(body)
        self._send(code, payload)


def main():
    ensure_jobs_dir()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print("03 接口已启动: http://%s:%s" % (HOST, PORT))
    print("网关地址: %s" % GATEWAY_BASE)
    print("POST /api/03/run           接收 02 参数：先写任务头，再下发 Hermes")
    print("GET  /api/03/jobs/{job_id} 查询任务状态")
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
