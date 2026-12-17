# 本项目 Firecrawl Key 轮换代理

这是 `xw-hemres` 自己的一套，不占用 `D:\hermes-hq-test` 的 3010 端口。

本地反向代理遇到 **402 / 429**（额度用尽 / 限流）时，自动换下一把 Key 重试。  
Hermes / firecrawl-mcp 不用改代码，只改本套 `hermes-home\.env`。

## 1. 准备 Key

任选其一：

```powershell
# 方式 A：环境变量（逗号分隔）
$env:FIRECRAWL_API_KEYS="fc-key1,fc-key2,fc-key3"

# 方式 B：文件
copy keys.example.txt keys.txt
# 编辑 keys.txt，每行一个 key
```

`keys.txt` 只留在本机，不要提交进 git。

## 2. 启动代理

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File D:\AiProject\xw-hemres\03多维分析与抓手识别\项目配置\firecrawl-proxy\start.ps1
```

健康检查：

```powershell
curl http://127.0.0.1:3011/health
curl http://127.0.0.1:3011/status
```

## 3. 本套 Hermes 配置

执行 `项目配置\应用配置.ps1` 后，`hermes-home\.env` 会写成：

```env
FIRECRAWL_API_URL=http://127.0.0.1:3011
FIRECRAWL_API_KEY=proxy
```

真实 Key 由本代理注入。改完后重启这一套 Hermes，并保证本代理进程常开。

## 4. 行为说明

| 上游状态 | 行为 |
|--|--|
| 402 | 当前 Key 冷却 1h（`FIRECRAWL_COOLDOWN_402`），换下一把重试 |
| 429 | 当前 Key 冷却 60s（`FIRECRAWL_COOLDOWN_429`），换下一把重试 |
| 其它 4xx/5xx | 原样返回，不轮换 |
| 全部 Key 冷却 | 用最早解禁的一把硬顶；仍失败则把最后一次上游响应返回 |

## 5. 可选环境变量

| 变量 | 默认 | 含义 |
|--|--|--|
| `FIRECRAWL_PROXY_PORT` | 3011 | 监听端口 |
| `FIRECRAWL_UPSTREAM` | `https://api.firecrawl.dev` | 官方 API |
| `FIRECRAWL_COOLDOWN_402` | 3600 | 402 冷却秒 |
| `FIRECRAWL_COOLDOWN_429` | 60 | 429 冷却秒 |
| `FIRECRAWL_KEYS_FILE` | 同目录 `keys.txt` | Key 文件 |

## 注意

- 本机直连 `api.firecrawl.dev` 会 SSL 失败。`start.ps1` 在检测到 `127.0.0.1:7897` 时，会让上游走这个本机代理。
- 已设置 `HTTP_PROXY`/`HTTPS_PROXY` 时不覆盖。
- 代理只转发 HTTP API；MCP 进程仍由 Hermes 拉起，只是 API 指到本机 3011。
- 不要把 `keys.txt` 提交进 git。
