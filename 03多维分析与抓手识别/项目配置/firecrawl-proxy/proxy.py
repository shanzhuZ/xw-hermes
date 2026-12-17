# -*- coding: utf-8 -*-
"""
Firecrawl 本地反向代理：多免费 Key 轮换。

检测到上游 402 / 429（额度/限流）后，自动切换下一把 Key 并重试。
Hermes / firecrawl-mcp 只需把 FIRECRAWL_API_URL 指到本代理，无需改业务代码。

用法：
  set FIRECRAWL_API_KEYS=fc-aaa,fc-bbb,fc-ccc
  python proxy.py
  # 或：keys.txt 每行一个 key

环境变量：
  FIRECRAWL_API_KEYS     逗号分隔的 key 列表（优先）
  FIRECRAWL_KEYS_FILE    key 文件路径（默认同目录 keys.txt）
  FIRECRAWL_UPSTREAM     上游地址（默认 https://api.firecrawl.dev）
  FIRECRAWL_PROXY_HOST   监听地址（默认 127.0.0.1）
  FIRECRAWL_PROXY_PORT   监听端口（默认 3011；与 hermes-hq-test 的 3010 错开）
  FIRECRAWL_COOLDOWN_402 402 冷却秒数（默认 3600）
  FIRECRAWL_COOLDOWN_429 429 冷却秒数（默认 60）
  FIRECRAWL_MAX_RETRIES  单次请求最多换 key 次数（默认=key 数量）
"""
from __future__ import print_function

import json
import os
import sys
import threading
import time
import traceback
from datetime import datetime

try:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
except ImportError:
    from BaseHTTPServer import BaseHTTPRequestHandler
    from SocketServer import ThreadingMixIn
    from BaseHTTPServer import HTTPServer

    class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
        daemon_threads = True

try:
    import requests
except ImportError:
    print("需要 requests：pip install requests", file=sys.stderr)
    sys.exit(1)


UPSTREAM = os.environ.get("FIRECRAWL_UPSTREAM", "https://api.firecrawl.dev").rstrip("/")
HOST = os.environ.get("FIRECRAWL_PROXY_HOST", "127.0.0.1")
PORT = int(os.environ.get("FIRECRAWL_PROXY_PORT", "3011"))
COOLDOWN_402 = int(os.environ.get("FIRECRAWL_COOLDOWN_402", "3600"))
COOLDOWN_429 = int(os.environ.get("FIRECRAWL_COOLDOWN_429", "60"))
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length",
}


class KeyPool(object):
    """线程安全的 Key 池：冷却中的 key 跳过。"""

    def __init__(self, keys):
        self._keys = list(keys)
        if not self._keys:
            raise ValueError("没有可用的 Firecrawl API Key")
        self._lock = threading.Lock()
        self._index = 0
        # key -> cooldown_until epoch
        self._cooldown = {}

    def size(self):
        return len(self._keys)

    def current(self):
        with self._lock:
            return self._pick_unlocked()

    def mark_exhausted(self, key, status_code):
        seconds = COOLDOWN_402 if int(status_code) == 402 else COOLDOWN_429
        until = time.time() + seconds
        with self._lock:
            self._cooldown[key] = until
            # 立刻切到下一把
            self._index = (self._index + 1) % len(self._keys)
        log("key 进入冷却 status=%s seconds=%s key=%s..." % (
            status_code, seconds, mask(key)))

    def _pick_unlocked(self):
        now = time.time()
        n = len(self._keys)
        for i in range(n):
            idx = (self._index + i) % n
            key = self._keys[idx]
            until = self._cooldown.get(key, 0)
            if until <= now:
                self._index = idx
                return key
        # 全部冷却：选冷却最早结束的
        best = min(self._keys, key=lambda k: self._cooldown.get(k, 0))
        wait = max(0, self._cooldown.get(best, 0) - now)
        log("全部 key 冷却中，强制使用最早解禁的 key=%s... 约 %.0fs 后解禁" % (
            mask(best), wait))
        self._index = self._keys.index(best)
        return best

    def status(self):
        now = time.time()
        with self._lock:
            items = []
            for k in self._keys:
                until = self._cooldown.get(k, 0)
                items.append({
                    "key": mask(k),
                    "cooling": until > now,
                    "cooldown_remaining_sec": max(0, int(until - now)),
                })
            return {"total": len(self._keys), "keys": items}


POOL = None  # type: KeyPool


def mask(key):
    if not key:
        return ""
    if len(key) <= 10:
        return key[:3] + "..."
    return key[:6] + "..." + key[-4:]


def log(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print("[%s] %s" % (ts, msg), flush=True)


def _script_dir():
    return os.path.dirname(os.path.abspath(__file__))


def _project_root():
    # 03多维分析与抓手识别/项目配置/firecrawl-proxy -> 仓库根
    return os.path.abspath(os.path.join(_script_dir(), "..", "..", ".."))


def _hermes_home():
    return os.path.join(_project_root(), "hermes-home")


_LOADED_DOTENV = set()


def _load_dotenv_file(path):
    """把 .env 里未设置的 FIRECRAWL_* 灌进 os.environ（不覆盖已有环境变量）。"""
    if not path or not os.path.isfile(path):
        return
    ap = os.path.abspath(path)
    if ap in _LOADED_DOTENV:
        return
    try:
        with open(ap, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                name, val = line.split("=", 1)
                name = name.strip()
                if not name.startswith("FIRECRAWL_"):
                    continue
                if name in os.environ and os.environ.get(name, "").strip():
                    continue
                val = val.strip().strip('"').strip("'")
                if val:
                    os.environ[name] = val
        _LOADED_DOTENV.add(ap)
        log("已加载 .env 中的 FIRECRAWL_* : %s" % ap)
    except Exception as e:
        log("读取 .env 失败 %s: %s" % (ap, e))


def _parse_key_list(raw):
    keys = []
    if not raw:
        return keys
    for part in raw.replace(";", ",").split(","):
        k = part.strip()
        if k and not k.startswith("#") and k not in keys:
            keys.append(k)
    return keys


def _read_keys_file(path):
    keys = []
    if not path or not os.path.isfile(path):
        return keys
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line not in keys:
                keys.append(line)
    return keys


def load_keys():
    # 1) 本套 Hermes 的 .env、仓库根 / 当前目录 .env（PowerShell 未 export 时也能读到）
    _load_dotenv_file(os.path.join(_hermes_home(), ".env"))
    _load_dotenv_file(os.path.join(_project_root(), ".env"))
    _load_dotenv_file(os.path.join(os.getcwd(), ".env"))

    keys = []

    # 2) 环境变量多 key
    keys.extend(_parse_key_list(os.environ.get("FIRECRAWL_API_KEYS", "").strip()))
    if keys:
        return keys

    # 3) keys.txt（优先）
    default_keys = os.path.join(_script_dir(), "keys.txt")
    path = os.environ.get("FIRECRAWL_KEYS_FILE", default_keys)
    keys.extend(_read_keys_file(path))
    if keys:
        return keys

    # 4) 兼容误把 key 写在 keys.example.txt
    example_path = os.path.join(_script_dir(), "keys.example.txt")
    keys.extend(_read_keys_file(example_path))
    if keys:
        log("提示: 正在使用 keys.example.txt；建议复制为 keys.txt 并加入更多免费 Key")
        return keys

    # 5) 单 key 环境变量 / .env 里的 FIRECRAWL_API_KEY
    single = os.environ.get("FIRECRAWL_API_KEY", "").strip()
    if single and single.lower() not in ("proxy", "dummy", "none"):
        keys.append(single)
    return keys


def should_rotate(status_code, body_text):
    """402/429，或正文里明显额度耗尽。"""
    code = int(status_code)
    if code in (402, 429):
        return True
    if code != 403:
        text = (body_text or "").lower()
        needles = (
            "payment required",
            "insufficient credits",
            "quota exceeded",
            "rate limit",
            "plan limit",
            "credit",
        )
        if code >= 400 and any(n in text for n in needles):
            return True
        return False
    text = (body_text or "").lower()
    return any(n in text for n in (
        "payment required", "insufficient credits", "quota", "credit",
    ))


class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        log("http " + (fmt % args))

    def do_GET(self):
        self._proxy()

    def do_POST(self):
        self._proxy()

    def do_PUT(self):
        self._proxy()

    def do_PATCH(self):
        self._proxy()

    def do_DELETE(self):
        self._proxy()

    def do_OPTIONS(self):
        self._proxy()

    def do_HEAD(self):
        self._proxy()

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return b""
        return self.rfile.read(length)

    def _proxy(self):
        if self.path in ("/health", "/healthz"):
            self._json(200, {"ok": True, "upstream": UPSTREAM, "pool": POOL.status()})
            return
        if self.path in ("/status", "/keys"):
            self._json(200, POOL.status())
            return

        body = self._read_body()
        path_q = self.path
        url = UPSTREAM + path_q

        headers = {}
        for k, v in self.headers.items():
            if k.lower() in HOP_BY_HOP:
                continue
            if k.lower() == "authorization":
                continue
            headers[k] = v
        if "Accept" not in headers and "accept" not in {x.lower() for x in headers}:
            headers["Accept"] = "application/json"

        max_tries = int(os.environ.get("FIRECRAWL_MAX_RETRIES", str(POOL.size())))
        max_tries = max(1, min(max_tries, POOL.size() * 2))

        last_status = 502
        last_headers = {}
        last_body = b"proxy_exhausted"
        tried = set()

        for attempt in range(max_tries):
            key = POOL.current()
            if key in tried and attempt > 0:
                # 强制推进一把，避免死循环同一把
                POOL.mark_exhausted(key, 429)
                key = POOL.current()
            tried.add(key)

            req_headers = dict(headers)
            req_headers["Authorization"] = "Bearer " + key

            try:
                resp = requests.request(
                    method=self.command,
                    url=url,
                    headers=req_headers,
                    data=body if body else None,
                    timeout=float(os.environ.get("FIRECRAWL_PROXY_TIMEOUT", "180")),
                    allow_redirects=False,
                )
            except requests.RequestException as e:
                log("上游请求失败 attempt=%s key=%s err=%s" % (
                    attempt + 1, mask(key), e))
                last_status = 502
                last_body = json.dumps({
                    "error": "upstream_request_failed",
                    "detail": str(e),
                }).encode("utf-8")
                last_headers = {"Content-Type": "application/json"}
                continue

            resp_body = resp.content or b""
            text_preview = ""
            try:
                text_preview = resp_body.decode("utf-8", errors="replace")[:800]
            except Exception:
                text_preview = ""

            if should_rotate(resp.status_code, text_preview):
                log("额度/限流 status=%s path=%s key=%s... 切换重试 (%s/%s)" % (
                    resp.status_code, path_q, mask(key), attempt + 1, max_tries))
                POOL.mark_exhausted(key, resp.status_code)
                last_status = resp.status_code
                last_body = resp_body
                last_headers = dict(resp.headers)
                continue

            # 成功或其它错误：原样返回
            self._write_response(resp.status_code, resp.headers, resp_body)
            if resp.status_code >= 400:
                log("上游返回 status=%s path=%s key=%s..." % (
                    resp.status_code, path_q, mask(key)))
            return

        log("全部 key 尝试失败 path=%s last_status=%s" % (path_q, last_status))
        self._write_response(last_status, last_headers, last_body)

    def _write_response(self, status, upstream_headers, body):
        if body is None:
            body = b""
        self.send_response(int(status))
        # 过滤 hop-by-hop；长度自己算
        sent = set()
        if upstream_headers:
            for k, v in upstream_headers.items():
                lk = k.lower()
                if lk in HOP_BY_HOP or lk == "content-encoding":
                    # requests 已自动解压，丢掉 content-encoding 避免客户端再解一次
                    continue
                self.send_header(k, v)
                sent.add(lk)
        if "content-length" not in sent:
            self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Firecrawl-Proxy", "1")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    global POOL
    try:
        keys = load_keys()
        POOL = KeyPool(keys)
    except Exception as e:
        print("启动失败: %s" % e, file=sys.stderr)
        print("请设置 FIRECRAWL_API_KEYS 或创建 keys.txt（每行一个 key）", file=sys.stderr)
        sys.exit(1)

    log("Firecrawl 代理启动 http://%s:%s -> %s  keys=%s" % (
        HOST, PORT, UPSTREAM, POOL.size()))
    for i, k in enumerate(keys):
        log("  [%s] %s" % (i + 1, mask(k)))
    log("Hermes 配置示例: FIRECRAWL_API_URL=http://%s:%s  FIRECRAWL_API_KEY=proxy" % (
        HOST, PORT))

    server = ThreadingHTTPServer((HOST, PORT), ProxyHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log("已停止")
        server.server_close()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
