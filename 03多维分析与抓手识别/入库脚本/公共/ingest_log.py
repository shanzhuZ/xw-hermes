# -*- coding: utf-8 -*-
"""业务表入库日志：每次 ingest 成功 / 失败 / 被拒都写一行，便于按 task_id 排查。

入库脚本由 Hermes 里的模型在终端执行，报错只进会话记录，接口日志看不到，所以单独落文件。
- 目录：环境变量 XW03_LOG_DIR，默认与接口日志同目录 `接口\\logs`
- 文件：每天一个 `xw03_ingest.YYYY-MM-DD.log`，多个入库进程追加写，不做重命名切分
- 保留：环境变量 XW03_LOG_KEEP_DAYS，默认 7 天；每次写日志时顺带删除过期文件
"""

from __future__ import print_function

import io
import os
import re
import sys
import time
from datetime import datetime

_HERE = os.path.dirname(os.path.abspath(__file__))
_STAGE03 = os.path.abspath(os.path.join(_HERE, "..", ".."))
LOG_DIR = os.environ.get("XW03_LOG_DIR") or os.path.join(_STAGE03, "接口", "logs")
LOG_KEEP_DAYS = int(os.environ.get("XW03_LOG_KEEP_DAYS", "7"))
LOG_PREFIX = "xw03_ingest."
LOG_SUFFIX = ".log"

# 归属保护拦下的报错，单独记成“被拒”
REJECT_MARKS = ("拒绝写入", "还没有业务批次号", "不是本任务", "找不到本任务批次")
RUN_ID_RE = re.compile(r"(?:^|\s)run_id=(\S+)|(?:^|\s)_id=(\S+)")


def clean_old_logs(keep_days=None):
    """删除超过保留天数的入库日志，返回删除个数。"""
    keep_days = LOG_KEEP_DAYS if keep_days is None else int(keep_days)
    if keep_days <= 0 or not os.path.isdir(LOG_DIR):
        return 0
    deadline = time.time() - keep_days * 86400
    removed = 0
    today_name = LOG_PREFIX + datetime.now().strftime("%Y-%m-%d") + LOG_SUFFIX
    for name in os.listdir(LOG_DIR):
        if not (name.startswith(LOG_PREFIX) and name.endswith(LOG_SUFFIX)) or name == today_name:
            continue
        path = os.path.join(LOG_DIR, name)
        try:
            if os.path.getmtime(path) < deadline:
                os.remove(path)
                removed += 1
        except OSError:
            pass
    return removed


def write(table, event_id, task_id, result, message, run_id=""):
    """写一行入库日志；日志本身失败不影响入库结果。"""
    try:
        if not os.path.isdir(LOG_DIR):
            os.makedirs(LOG_DIR)
        now = datetime.now()
        level = "INFO" if result == "成功" else ("WARNING" if result == "被拒" else "ERROR")
        text = " ".join(str(message or "").split())
        if len(text) > 2000:
            text = text[:2000] + "...(已截断)"
        line = "%s %s 入库 表=%s task_id=%s 事件=%s 批次=%s 结果=%s 信息=%s\n" % (
            now.strftime("%Y-%m-%d %H:%M:%S"),
            level,
            table,
            task_id or "-",
            event_id or "-",
            run_id or "-",
            result,
            text,
        )
        path = os.path.join(LOG_DIR, LOG_PREFIX + now.strftime("%Y-%m-%d") + LOG_SUFFIX)
        with io.open(path, "a", encoding="utf-8") as f:
            f.write(line)
        clean_old_logs()
    except Exception as exc:
        print("写入库日志失败（不影响入库）：%s" % exc)


class _Tee(object):
    """入库时同时输出到控制台并留一份，用于取“已入库”那一行。"""

    def __init__(self, stream):
        self.stream = stream
        self.lines = []

    def write(self, text):
        self.stream.write(text)
        self.lines.append(text)

    def flush(self):
        self.stream.flush()

    def text(self):
        return "".join(self.lines)


def run_logged(table, event_id, task_id, fn):
    """执行一次 ingest 并记日志：成功记“已入库”那一行，失败记完整报错后原样抛出。"""
    tee = _Tee(sys.stdout)
    old_stdout = sys.stdout
    sys.stdout = tee
    try:
        fn()
    except Exception as exc:
        sys.stdout = old_stdout
        message = str(exc)
        result = "被拒" if any(mark in message for mark in REJECT_MARKS) else "失败"
        write(table, event_id, task_id, result, message)
        raise
    finally:
        sys.stdout = old_stdout
    done = [line for line in tee.text().splitlines() if "已入库" in line]
    message = done[-1] if done else tee.text().strip()[-500:]
    run_id = ""
    match = RUN_ID_RE.search(message)
    if match:
        run_id = match.group(1) or match.group(2) or ""
        # 事件表打印的是文档 _id = {event_id}_{run_id}，去掉前缀才是批次号
        if not match.group(1) and event_id and run_id.startswith(event_id + "_" + event_id):
            run_id = run_id[len(event_id) + 1:]
    write(table, event_id, task_id, "成功", message, run_id=run_id)
