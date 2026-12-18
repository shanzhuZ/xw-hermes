# 启动本套 Hermes 网关，以及 03 HTTP 接口。
# 用法：
#   powershell -NoProfile -ExecutionPolicy Bypass -File D:\AiProject\xw-hemres\03多维分析与抓手识别\接口\start.ps1

$ErrorActionPreference = "Stop"

$here = $PSScriptRoot
$stage03 = Split-Path -Parent $here
$root = Split-Path -Parent $stage03
$env:HERMES_HOME = Join-Path $root "hermes-home"
$applyConfig = Join-Path $stage03 "项目配置\应用配置.ps1"
$hermesCmd = Join-Path $env:HERMES_HOME "bin\hermes.exe"
$serverPy = Join-Path $here "server.py"
$gatewayHealth = "http://127.0.0.1:8642/health"
$apiHealth = "http://127.0.0.1:18003/health"

function Test-HttpOk([string]$url) {
    try {
        $resp = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 3
        return ($resp.StatusCode -eq 200)
    } catch {
        return $false
    }
}

function Wait-HttpOk([string]$url, [int]$seconds) {
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-HttpOk $url) { return $true }
        Start-Sleep -Seconds 2
    }
    return $false
}

if (-not (Test-Path -LiteralPath $applyConfig)) {
    throw "未找到项目配置脚本: $applyConfig"
}
& powershell -NoProfile -ExecutionPolicy Bypass -File $applyConfig
if ($LASTEXITCODE) { exit $LASTEXITCODE }

if (-not (Test-Path -LiteralPath $hermesCmd)) {
    throw "未找到 Hermes 启动器: $hermesCmd"
}

if (-not (Test-HttpOk $gatewayHealth)) {
    Write-Host "正在启动 Hermes 网关..."
    & $hermesCmd gateway stop --yes | Out-Null
    Start-Process -FilePath $hermesCmd -ArgumentList @("gateway", "run") -WorkingDirectory $root -WindowStyle Hidden
    if (-not (Wait-HttpOk $gatewayHealth 240)) {
        throw "Hermes 网关启动超时，未监听 $gatewayHealth"
    }
}
Write-Host "Hermes 网关已就绪: $gatewayHealth"

if (-not (Test-HttpOk $apiHealth)) {
    Write-Host "正在启动 03 HTTP 接口..."
    Start-Process -FilePath "python" -ArgumentList @($serverPy) -WorkingDirectory $here -WindowStyle Hidden
    if (-not (Wait-HttpOk $apiHealth 30)) {
        throw "03 HTTP 接口启动超时，未监听 $apiHealth"
    }
}
Write-Host "03 HTTP 接口已就绪: $apiHealth （监听 0.0.0.0:18003）"
