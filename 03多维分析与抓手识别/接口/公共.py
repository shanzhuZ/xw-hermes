# -*- coding: utf-8 -*-
"""03 接口公共能力：路径、时间、JSON、环境变量。"""

from __future__ import print_function

import json
import os
import re
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE03 = os.path.dirname(HERE)
PROJECT_ROOT = os.path.dirname(STAGE03)
HERMES_HOME = os.path.join(PROJECT_ROOT, "hermes-home")
JOBS_DIR = os.path.join(HERE, "jobs")
MATERIAL_ROOT = os.path.join(STAGE03, "素材")
OUTPUT_ROOT = os.path.join(STAGE03, "输出")
TASK_SCRIPT_DIR = os.path.join(STAGE03, "入库脚本", "xw_03_task")

HOST = os.environ.get("XW03_API_HOST", "0.0.0.0")
PORT = int(os.environ.get("XW03_API_PORT", "18003"))
GATEWAY_BASE = os.environ.get("HERMES_GATEWAY_URL", "http://127.0.0.1:8642").rstrip("/")
POLL_SECONDS = 15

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

# 当前仍按文件齐备判断产出；后续去文件化时只改这里
OUTPUT_MARKERS = (
    "步骤0.md",
    "六阶段分析.md",
    "九方向分析.md",
    "抓手分析.md",
    "专题研判报告.md",
    "交接04.md",
    "入库.json",
)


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


def ensure_jobs_dir():
    """保证本地 jobs 目录存在。"""
    if not os.path.isdir(JOBS_DIR):
        os.makedirs(JOBS_DIR)
