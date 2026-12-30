# -*- coding: utf-8 -*-
"""
Linux 版「应用配置」：作用与 应用配置.ps1 相同，只改本项目这一套 hermes-home，不碰服务器上其他 Hermes。

1. 把部署副本里技能/说明中的 Windows 路径改成 Linux 路径（D:\\AiProject\\xw-hemres → 部署根目录，%TEMP%\\ → XW03_TMP_DIR）
2. 按 模型配置.yaml 写入 hermes-home/config.yaml，skills.external_dirs 指向本项目 技能 目录
3. DeepSeek 官方接口时保证 DEEPSEEK_API_KEY；OpenRouter 时保证 OPENROUTER_API_KEY（不从其他 Hermes 目录借）
4. 按 扩搜配置.yaml 写入 Firecrawl；Windows 的 7897 代理和 .cmd 启动器不带到 Linux
5. 写入本套网关 API（只监听 127.0.0.1，端口用 XW_GATEWAY_PORT，默认 8662，避开其他 Hermes 常用的 8642）
6. 把 技能 目录同步到 hermes-home/skills

用法（用部署用户执行，环境变量来自 xw03.env）：
  set -a; . /opt/xw-hemres/scripts/linux/xw03.env; set +a
  python3 /opt/xw-hemres/03多维分析与抓手识别/项目配置/应用配置_linux.py

只在 Linux 部署副本上执行。Windows 开发机继续用 应用配置.ps1。
"""
from __future__ import print_function

import io
import os
import re
import secrets
import shutil
import sys

CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
STAGE03 = os.path.dirname(CONFIG_DIR)
PROJECT_ROOT = os.path.dirname(STAGE03)
HERMES_HOME = os.path.join(PROJECT_ROOT, "hermes-home")
HERMES_CONFIG = os.path.join(HERMES_HOME, "config.yaml")
ENV_PATH = os.path.join(HERMES_HOME, ".env")
SKILL_SRC = os.path.join(STAGE03, "技能")
SKILL_DST = os.path.join(HERMES_HOME, "skills")

GATEWAY_PORT = os.environ.get("XW_GATEWAY_PORT", "8662")
TMP_DIR = os.environ.get("XW03_TMP_DIR") or os.path.join(PROJECT_ROOT, "tmp")
PYTHON_CMD = os.environ.get("XW03_PYTHON") or os.path.join(PROJECT_ROOT, "venv", "bin", "python")

# Windows 开发机上的项目根，两种写法都要换
WIN_ROOTS = ("D:\\AiProject\\xw-hemres", "D:/AiProject/xw-hemres")
# 只改这些文本文件；素材、输出是数据，不改
REWRITE_EXTS = (".md", ".yaml", ".yml", ".txt")
SKIP_DIRS = ("素材", "输出", "__pycache__", "logs", "vmr --version")
# 含这些目录名的反斜杠路径才转成正斜杠，避免误改正则（如 ^\d+星$）
PATH_HINTS = ("03多维分析与抓手识别", "入库脚本", "素材", "技能", "项目配置", "接口", "输出", "文档",
              "hermes-home", "references", "scripts", "xw03_", "xw_", "..\\", PROJECT_ROOT)
TOKEN_RE = re.compile(r"[^\s`\"'()（）<>，。；：、|*]+")


def read_lines(path):
    if not os.path.isfile(path):
        return []
    with io.open(path, "r", encoding="utf-8") as f:
        return f.read().splitlines()


def write_lines(path, lines):
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def read_simple_yaml(path):
    """和 ps1 的 Read-SimpleYaml 一致：只读 key: value 平铺项。"""
    values = {}
    for raw in read_lines(path):
        line = raw.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def get_env_value(name):
    prefix = name + "="
    for line in read_lines(ENV_PATH):
        if line.startswith(prefix):
            return line[len(prefix):].strip()
    return ""


def set_env_value(name, value, comment=""):
    lines = read_lines(ENV_PATH)
    prefix = name + "="
    for i, line in enumerate(lines):
        if line.startswith(prefix) or line.startswith("# " + prefix):
            lines[i] = prefix + value
            break
    else:
        lines.append("")
        if comment:
            lines.append(comment)
        lines.append(prefix + value)
    write_lines(ENV_PATH, lines)
    os.chmod(ENV_PATH, 0o600)


def remove_env_value(name):
    prefix = name + "="
    lines = [line for line in read_lines(ENV_PATH) if not line.startswith(prefix)]
    write_lines(ENV_PATH, lines)


# ---------- 1. Windows 路径 → Linux 路径 ----------

def to_linux_text(text):
    for win_root in WIN_ROOTS:
        text = text.replace(win_root, PROJECT_ROOT)
    text = text.replace("%TEMP%\\", TMP_DIR + "/").replace("%TEMP%/", TMP_DIR + "/")

    def fix_token(match):
        token = match.group(0)
        if "\\" in token and any(hint in token for hint in PATH_HINTS):
            return token.replace("\\", "/")
        return token

    text = TOKEN_RE.sub(fix_token, text)
    # 技能里的 python "绝对路径" 统一用本项目 venv，避免 PATH 里先找到其他 Hermes 的 python
    text = re.sub(r'(?<![/\w])python "(?=%s)' % re.escape(PROJECT_ROOT), PYTHON_CMD + ' "', text)
    return text


def rewrite_tree():
    changed = 0
    for folder, dirs, files in os.walk(STAGE03):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if not name.lower().endswith(REWRITE_EXTS):
                continue
            path = os.path.join(folder, name)
            with io.open(path, "r", encoding="utf-8") as f:
                old = f.read()
            new = to_linux_text(old)
            if new != old:
                with io.open(path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(new)
                changed += 1
    print("已改写 Windows 路径的文件数: %s" % changed)


def report_leftover():
    """改写后再扫一遍技能，列出仍带 Windows 写法的行，人工确认。"""
    bad = re.compile(r"[A-Za-z]:\\|%TEMP%")
    count = 0
    for folder, dirs, files in os.walk(SKILL_SRC):
        for name in files:
            if not name.lower().endswith(REWRITE_EXTS):
                continue
            path = os.path.join(folder, name)
            for no, line in enumerate(read_lines(path), 1):
                if bad.search(line):
                    count += 1
                    if count <= 20:
                        print("  残留: %s:%s %s" % (path, no, line.strip()[:120]))
    print("技能中残留 Windows 路径行数: %s" % count)


# ---------- 2. 模型与技能目录 ----------

def set_model_config(lines, model):
    wanted = {
        "default": model.get("model", ""),
        "provider": model.get("provider", ""),
        "api_key": model.get("api_key", ""),
        "base_url": model.get("base_url", ""),
        "api_mode": model.get("api_mode", ""),
    }
    start = -1
    for i, line in enumerate(lines):
        if re.match(r"^model:\s*$", line):
            start = i
            break
    if start < 0:
        lines = lines + ["", "model:"]
        start = len(lines) - 1
    done = set()
    i = start + 1
    while i < len(lines) and not re.match(r"^[^\s#]", lines[i]):
        for key in wanted:
            if key not in done and re.match(r"^\s+%s\s*:" % re.escape(key), lines[i]):
                indent = re.match(r"^(\s+)", lines[i]).group(1)
                lines[i] = '%s%s: "%s"' % (indent, key, wanted[key])
                done.add(key)
                break
        i += 1
    # 新装的 config.yaml 缺哪项就补在 model: 下面
    missing = ['  %s: "%s"' % (key, wanted[key]) for key in wanted if key not in done]
    return lines[:start + 1] + missing + lines[start + 1:]


def set_external_skill_dir(lines, skill_dir):
    start = -1
    for i, line in enumerate(lines):
        if re.match(r"^\s*external_dirs:", line):
            start = i
            break
    block = ["  external_dirs:", "    - " + skill_dir]
    if start < 0:
        for i, line in enumerate(lines):
            if re.match(r"^skills:\s*$", line):
                return lines[:i + 1] + block + lines[i + 1:]
        return lines + ["", "skills:"] + block
    end = start
    for i in range(start + 1, len(lines)):
        if re.match(r"^\s+- ", lines[i]):
            end = i
        else:
            break
    return lines[:start] + block + lines[end + 1:]


def set_yaml_block(lines, header, block):
    start = -1
    for i, line in enumerate(lines):
        if re.match("^" + re.escape(header) + r"\s*$", line):
            start = i
            break
    if start < 0:
        out = list(lines)
        if out and out[-1] != "":
            out.append("")
        return out + block
    end = start
    for i in range(start + 1, len(lines)):
        if re.match(r"^[^\s#]", lines[i]) and lines[i].strip():
            break
        end = i
    return lines[:start] + block + lines[end + 1:]


def remove_yaml_block(lines, header):
    start = -1
    for i, line in enumerate(lines):
        if re.match("^" + re.escape(header) + r"\s*$", line):
            start = i
            break
    if start < 0:
        return lines
    end = start
    for i in range(start + 1, len(lines)):
        if re.match(r"^[^\s#]", lines[i]) and lines[i].strip():
            break
        end = i
    return lines[:start] + lines[end + 1:]


# ---------- 3/4/5. .env ----------

def ensure_deepseek_key(model):
    if model.get("provider") != "deepseek":
        return
    if get_env_value("DEEPSEEK_API_KEY"):
        return
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key:
        raise SystemExit("未找到 DEEPSEEK_API_KEY。请写入 %s，或执行前 export DEEPSEEK_API_KEY=..." % ENV_PATH)
    set_env_value("DEEPSEEK_API_KEY", key, "# DeepSeek 官方 API，仅供当前这一套 Hermes 使用。")
    print("已写入当前环境的 DEEPSEEK_API_KEY")


def ensure_openrouter_key(model):
    if model.get("provider") != "openrouter":
        return
    if get_env_value("OPENROUTER_API_KEY"):
        return
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        raise SystemExit("未找到 OPENROUTER_API_KEY。请写入 %s，或执行前 export OPENROUTER_API_KEY=..." % ENV_PATH)
    set_env_value("OPENROUTER_API_KEY", key, "# OpenRouter DeepSeek，仅供当前这一套 Hermes 使用。")
    print("已写入当前环境的 OPENROUTER_API_KEY")


def ensure_firecrawl(lines, search):
    api_url = search.get("api_url")
    api_key = search.get("api_key")
    backend = search.get("backend") or "firecrawl"
    if not api_url or not api_key:
        raise SystemExit("扩搜配置.yaml 缺少 api_url 或 api_key")
    set_env_value("FIRECRAWL_API_URL", api_url, "# 本项目独立 Firecrawl 代理，仅供当前这一套 Hermes 使用。")
    set_env_value("FIRECRAWL_API_KEY", api_key)
    # 扩搜配置.yaml 里的 127.0.0.1:7897 是 Windows 开发机的代理，Linux 只认 XW_HTTP_PROXY/XW_HTTPS_PROXY
    http_proxy = os.environ.get("XW_HTTP_PROXY", "").strip()
    https_proxy = os.environ.get("XW_HTTPS_PROXY", "").strip() or http_proxy
    if http_proxy:
        set_env_value("HTTP_PROXY", http_proxy, "# 服务器外网代理。内网地址见 NO_PROXY。")
        set_env_value("HTTPS_PROXY", https_proxy)
    else:
        remove_env_value("HTTP_PROXY")
        remove_env_value("HTTPS_PROXY")
    if search.get("no_proxy"):
        set_env_value("NO_PROXY", search["no_proxy"])

    lines = set_yaml_block(lines, "web:", [
        "web:",
        "  backend: " + backend,
        "  search_backend: " + backend,
        "  extract_backend: " + backend,
    ])
    # Windows 的 D:/.../firecrawl-mcp.cmd 在 Linux 不可用；需要扩搜时用 XW_FIRECRAWL_MCP 指定 Linux 启动器
    mcp_cmd = os.environ.get("XW_FIRECRAWL_MCP", "").strip()
    if mcp_cmd and os.path.exists(mcp_cmd):
        lines = set_yaml_block(lines, "mcp_servers:", [
            "mcp_servers:",
            "  firecrawl:",
            "    enabled: true",
            "    command: " + mcp_cmd,
            "    args: []",
            "    env:",
            "      FIRECRAWL_API_URL: ${FIRECRAWL_API_URL}",
            "      FIRECRAWL_API_KEY: ${FIRECRAWL_API_KEY}",
            "    supports_parallel_tool_calls: true",
            "    timeout: 180",
            "    connect_timeout: 60",
        ])
        print("已写入 Firecrawl MCP: %s" % mcp_cmd)
    else:
        lines = remove_yaml_block(lines, "mcp_servers:")
        print("未配置 Linux 版 Firecrawl MCP（XW_FIRECRAWL_MCP），03 默认不扩搜，不影响运行")
    return lines


def ensure_api_server():
    key = get_env_value("API_SERVER_KEY")
    if len(key) < 16:
        set_env_value("API_SERVER_KEY", secrets.token_hex(32),
                      "# 本套 Hermes 网关 API 密钥，供 03 接口调用。不要对外展示。")
    set_env_value("API_SERVER_HOST", "127.0.0.1", "# 本套 Hermes 网关只监听本机。")
    set_env_value("API_SERVER_PORT", GATEWAY_PORT)
    print("已写入网关 API: http://127.0.0.1:%s" % GATEWAY_PORT)


# ---------- 6. 技能同步 ----------

def sync_skills():
    """和 ps1 一致：含 SKILL.md 的目录按技能包整包覆盖；不含的（如 xw）继续向下找。"""
    packages = []

    def walk(root, dest_root):
        for name in sorted(os.listdir(root)):
            src = os.path.join(root, name)
            if not os.path.isdir(src):
                continue
            if os.path.isfile(os.path.join(src, "SKILL.md")):
                packages.append((src, os.path.join(dest_root, name)))
            else:
                walk(src, os.path.join(dest_root, name))

    walk(SKILL_SRC, SKILL_DST)
    for src, dst in packages:
        if os.path.isdir(dst):
            shutil.rmtree(dst)
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        print("已同步技能: %s" % os.path.relpath(dst, SKILL_DST))


def main():
    if os.name == "nt":
        raise SystemExit("本脚本只在 Linux 部署副本上执行；Windows 请用 应用配置.ps1")
    if not os.path.isfile(HERMES_CONFIG):
        raise SystemExit("未找到 Hermes 配置: %s（请先安装本套 Hermes）" % HERMES_CONFIG)
    if not os.path.isdir(TMP_DIR):
        os.makedirs(TMP_DIR)

    rewrite_tree()

    model = read_simple_yaml(os.path.join(CONFIG_DIR, "模型配置.yaml"))
    ensure_deepseek_key(model)
    ensure_openrouter_key(model)
    lines = read_lines(HERMES_CONFIG)
    lines = set_model_config(lines, model)
    lines = set_external_skill_dir(lines, SKILL_SRC)
    lines = ensure_firecrawl(lines, read_simple_yaml(os.path.join(CONFIG_DIR, "扩搜配置.yaml")))
    write_lines(HERMES_CONFIG, lines)
    ensure_api_server()

    sync_skills()
    report_leftover()
    print("已写入模型: %s" % model.get("model"))
    print("接口地址: %s" % model.get("base_url"))
    print("HERMES_HOME: %s" % HERMES_HOME)
    print("临时 JSON 目录: %s" % TMP_DIR)


if __name__ == "__main__":
    sys.exit(main())
