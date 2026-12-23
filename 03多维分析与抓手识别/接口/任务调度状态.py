# -*- coding: utf-8 -*-
"""上游任务调度表 xw_task_dispatch 状态回写。

下发成功后：state_status = in progress
xw_event_list 按 task_id 入库后：state_status = ending，同时 status = ending（后者后续可能取消）
失败（网关 failed/cancelled、入库不齐、本地异常等）：state_status、status = failed
"""

from __future__ import print_function

import json
import os
import sys

import requests
import urllib3
import yaml

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

from 公共 import STAGE03

NO_PROXY = {"http": None, "https": None}
# 复用 03 入库脚本同一套 ES 连接
ES_CONFIG_PATH = os.path.join(STAGE03, "入库脚本", "xw_03_task", "es_config.yaml")
DISPATCH_INDEX = "xw_task_dispatch"

# 与表里已有写法对齐：带空格
STATE_IN_PROGRESS = "in progress"
STATE_ENDING = "ending"
STATE_FAILED = "failed"


def _load_es_config():
    with open(ES_CONFIG_PATH, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    es = raw.get("es") or {}
    host = os.environ.get("ES_LOGIN_HOST") or es.get("host") or "192.168.3.226"
    port = int(os.environ.get("ES_LOGIN_PORT") or es.get("port") or 9201)
    scheme = os.environ.get("ES_LOGIN_SCHEME") or es.get("scheme") or "https"
    username = os.environ.get("ES_LOGIN_USERNAME") or es.get("username") or "elastic"
    password = os.environ.get("ES_LOGIN_PASSWORD") or es.get("password") or ""
    connect_timeout = int(es.get("connect-timeout") or 10000)
    socket_timeout = int(es.get("socket-timeout") or 60000)
    return {
        "base_url": "%s://%s:%s" % (scheme, host, port),
        "username": username,
        "password": password,
        "timeout": (connect_timeout / 1000.0, socket_timeout / 1000.0),
    }


def _es_request(cfg, method, path, body=None, expected=None):
    url = cfg["base_url"] + path
    headers = {"Content-Type": "application/json"}
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    resp = requests.request(
        method,
        url,
        data=data,
        headers=headers,
        auth=(cfg["username"], cfg["password"]),
        timeout=cfg["timeout"],
        verify=False,
        proxies=NO_PROXY,
    )
    if expected is None:
        expected = (200, 201)
    if resp.status_code not in expected:
        raise RuntimeError(
            "ES %s %s 失败，HTTP %s：%s" % (method, path, resp.status_code, resp.text)
        )
    if not resp.text:
        return {}
    try:
        return resp.json()
    except ValueError:
        return {"raw": resp.text}


def _update_by_task_id(task_id, fields):
    """按 task_id（文档 _id）局部更新。文档必须已存在。"""
    task_id = (task_id or "").strip()
    if not task_id:
        raise RuntimeError("更新 xw_task_dispatch 需要 task_id")
    if not isinstance(fields, dict) or not fields:
        raise RuntimeError("更新字段不能为空")
    cfg = _load_es_config()
    # 先确认文档在；没有则明确报错，避免静默成功
    head = requests.head(
        cfg["base_url"] + "/%s/_doc/%s" % (DISPATCH_INDEX, task_id),
        auth=(cfg["username"], cfg["password"]),
        timeout=cfg["timeout"],
        verify=False,
        proxies=NO_PROXY,
    )
    if head.status_code == 404:
        raise RuntimeError("xw_task_dispatch 中找不到 task_id=%s" % task_id)
    if head.status_code != 200:
        raise RuntimeError(
            "读取 xw_task_dispatch 失败，HTTP %s：%s" % (head.status_code, head.text)
        )
    return _es_request(
        cfg,
        "POST",
        "/%s/_update/%s?refresh=true" % (DISPATCH_INDEX, task_id),
        {"doc": fields},
        expected=(200,),
    )


def mark_dispatch_in_progress(task_id):
    """下发任务成功后：state_status -> in progress。"""
    return _update_by_task_id(task_id, {"state_status": STATE_IN_PROGRESS})


def mark_dispatch_ending(task_id):
    """业务完成：回写 ending。由完成校验通过后调用。

    当前同时写：
    - state_status = ending（主状态，保留）
    - status = ending（兼容字段；后续可能取消对 status 写 ending，只保留 state_status）
    """
    # TODO(后续可取消): 若上游不再需要 status=ending，删除下面 status 字段即可，保留 state_status
    return _update_by_task_id(
        task_id,
        {
            "state_status": STATE_ENDING,
            "status": STATE_ENDING,  # 后续可能取消：仅标 state_status=ending
        },
    )


def mark_dispatch_failed(task_id):
    """任务失败：state_status、status -> failed。"""
    return _update_by_task_id(
        task_id,
        {
            "state_status": STATE_FAILED,
            "status": STATE_FAILED,
        },
    )
