# 启动本项目独立的 Firecrawl Key 轮换代理（默认 127.0.0.1:3011）
# 与 D:\hermes-hq-test 的 3010 错开，互不影响。
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not $env:FIRECRAWL_PROXY_PORT) {
    $env:FIRECRAWL_PROXY_PORT = "3011"
}

# 本机直连 api.firecrawl.dev 会 SSL 失败。本项目安装脚本也走 7897。
# 已设置 HTTP_PROXY/HTTPS_PROXY 时不覆盖。
$localProxy = "http://127.0.0.1:7897"
$proxyUp = $false
try {
    $tcp = New-Object System.Net.Sockets.TcpClient
    $tcp.Connect("127.0.0.1", 7897)
    $proxyUp = $tcp.Connected
    $tcp.Close()
} catch {
    $proxyUp = $false
}
if ($proxyUp) {
    if (-not $env:HTTP_PROXY) { $env:HTTP_PROXY = $localProxy }
    if (-not $env:HTTPS_PROXY) { $env:HTTPS_PROXY = $localProxy }
    if (-not $env:NO_PROXY) { $env:NO_PROXY = "localhost,127.0.0.1" }
    Write-Host "上游走本机代理: $localProxy"
}

if (-not $env:FIRECRAWL_API_KEYS) {
    if (-not (Test-Path ".\keys.txt")) {
        Write-Host "请先设置 FIRECRAWL_API_KEYS 或复制 keys.example.txt -> keys.txt"
        exit 1
    }
}

python .\proxy.py
