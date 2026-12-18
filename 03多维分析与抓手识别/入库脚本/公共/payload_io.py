# -*- coding: utf-8 -*-
"""入库载荷读取：只认 --payload 文件或 --payload-stdin，不再依赖输出目录入库.json。"""

from __future__ import print_function

import json
import os
import sys


def load_json_text(text, source_name):
    text = (text or "").strip()
    if not text:
        raise RuntimeError("入库载荷为空：%s" % source_name)
    try:
        payload = json.loads(text)
    except Exception as exc:
        raise RuntimeError("入库载荷无法解析（%s）：%s" % (source_name, exc))
    if not isinstance(payload, dict):
        raise RuntimeError("入库载荷必须是 JSON 对象：%s" % source_name)
    return payload


def load_ingest_payload(payload_path=None, from_stdin=False):
    """
    读取本轮入库载荷。
    - from_stdin=True：从标准输入读 JSON
    - payload_path：从指定文件读 JSON
    二者必须且只能选一种；不再回落到 输出/{event}/入库.json。
    """
    payload_path = (payload_path or "").strip()
    if from_stdin and payload_path:
        raise RuntimeError("不能同时指定 --payload 与 --payload-stdin")
    if from_stdin:
        if hasattr(sys.stdin, "buffer"):
            raw = sys.stdin.buffer.read().decode("utf-8")
        else:
            raw = sys.stdin.read()
        return load_json_text(raw, "stdin")
    if not payload_path:
        raise RuntimeError(
            "ingest 需要 --payload <json文件> 或 --payload-stdin；"
            "正式产出只认 ES，不要再写 输出目录/入库.json"
        )
    if not os.path.isfile(payload_path):
        raise RuntimeError("找不到入库载荷文件：%s" % payload_path)
    with open(payload_path, "r", encoding="utf-8") as f:
        raw = f.read()
    return load_json_text(raw, payload_path)


def add_payload_arguments(parser):
    """给 argparse 增加统一的载荷参数。"""
    parser.add_argument(
        "--payload",
        default="",
        help="本轮入库载荷 JSON 文件路径（临时文件即可，勿写输出目录正式稿）",
    )
    parser.add_argument(
        "--payload-stdin",
        action="store_true",
        help="从标准输入读取本轮入库载荷 JSON",
    )


def payload_from_args(args):
    """从已解析的 argparse Namespace 读取载荷。"""
    return load_ingest_payload(
        payload_path=getattr(args, "payload", "") or "",
        from_stdin=bool(getattr(args, "payload_stdin", False)),
    )
