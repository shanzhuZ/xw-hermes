# -*- coding: utf-8 -*-
"""03 接口公共能力：路径、时间、JSON、环境变量。"""

from __future__ import print_function

import json
import logging
import os
import re
import tempfile
import threading
import time
from datetime import datetime
from logging.handlers import TimedRotatingFileHandler

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE03 = os.path.dirname(HERE)
PROJECT_ROOT = os.path.dirname(STAGE03)
HERMES_HOME = os.path.join(PROJECT_ROOT, "hermes-home")
MATERIAL_ROOT = os.path.join(STAGE03, "素材")
OUTPUT_ROOT = os.path.join(STAGE03, "输出")
TASK_SCRIPT_DIR = os.path.join(STAGE03, "入库脚本", "xw_03_task")
INGEST_ROOT = os.path.join(STAGE03, "入库脚本")
# 六份临时 JSON 的存放目录：Windows 默认 %TEMP%，Linux 默认 /tmp，可用 XW03_TMP_DIR 指定
TMP_DIR = os.environ.get("XW03_TMP_DIR") or tempfile.gettempdir()
# 下发给 Hermes 的入库命令用哪个 python；Linux 建议指向本项目 venv 的绝对路径
PYTHON_CMD = os.environ.get("XW03_PYTHON", "python")

HOST = os.environ.get("XW03_API_HOST", "0.0.0.0")
PORT = int(os.environ.get("XW03_API_PORT", "18003"))
GATEWAY_BASE = os.environ.get("HERMES_GATEWAY_URL", "http://127.0.0.1:8642").rstrip("/")
POLL_SECONDS = 15

# 接口日志：按天切分，保留 LOG_KEEP_DAYS 天，过期自动删除
LOG_DIR = os.environ.get("XW03_LOG_DIR") or os.path.join(HERE, "logs")
LOG_KEEP_DAYS = int(os.environ.get("XW03_LOG_KEEP_DAYS", "7"))
LOG_FILE_NAME = "xw03_api.log"
_logger = None
_logger_lock = threading.Lock()

# 事件简称允许中文、字母、数字、下划线、短横线
EVENT_NAME_RE = re.compile(r"^[A-Za-z0-9_\-\u4e00-\u9fff]+$")

# 02 交付业务主字段（任务头 4 字段另检）
REQUIRED_02_KEYS = (
    "bill",
    "classification",
    "current_hotspot",
    "six_stage_dissection",
    "aggregated_materials",
)

# 正式产出已改为只认 ES；本地文件扫描仅作兼容展示，不再作为完成条件
OUTPUT_MARKERS = ()


def now_text():
    """当前时间字符串，用于日志和任务记录。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def json_bytes(payload):
    """对象转 UTF-8 JSON 字节。"""
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def read_json_file(path):
    """读 JSON 文件。"""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json_file(path, payload):
    """原子写 JSON 文件。"""
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def read_env_file(path):
    """读 KEY=VALUE 环境文件。"""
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


def material_dir(event_name):
    """素材目录：素材\{事件简称}。"""
    return os.path.join(MATERIAL_ROOT, event_name)


def output_dir(event_name):
    """输出目录：输出\{事件简称}。"""
    return os.path.join(OUTPUT_ROOT, event_name)


def clean_old_logs(keep_days=None):
    """删除超过保留天数的历史日志；当前正在写的日志不删。返回删除个数。"""
    keep_days = LOG_KEEP_DAYS if keep_days is None else int(keep_days)
    if keep_days <= 0 or not os.path.isdir(LOG_DIR):
        return 0
    deadline = time.time() - keep_days * 86400
    removed = 0
    for name in os.listdir(LOG_DIR):
        if not name.startswith(LOG_FILE_NAME) or name == LOG_FILE_NAME:
            continue
        path = os.path.join(LOG_DIR, name)
        try:
            if os.path.isfile(path) and os.path.getmtime(path) < deadline:
                os.remove(path)
                removed += 1
        except OSError:
            continue
    return removed


def get_logger():
    """
    接口日志：同时输出到控制台和 logs\\xw03_api.log。
    每天零点切分一次，旧文件名形如 xw03_api.log.2026-12-20，
    只保留 LOG_KEEP_DAYS 份，超出的由 logging 自动删除。
    """
    global _logger
    if _logger is not None:
        return _logger
    with _logger_lock:
        if _logger is not None:
            return _logger
        if not os.path.isdir(LOG_DIR):
            os.makedirs(LOG_DIR)
        logger = logging.getLogger("xw03_api")
        logger.setLevel(logging.INFO)
        logger.propagate = False
        formatter = logging.Formatter(
            "%(asctime)s %(levelname)s %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler = TimedRotatingFileHandler(
            os.path.join(LOG_DIR, LOG_FILE_NAME),
            when="midnight",
            interval=1,
            backupCount=max(LOG_KEEP_DAYS, 1),
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)
        _logger = logger
        return _logger


