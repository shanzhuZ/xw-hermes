# 一键停止本套 Hermes 网关，以及 03 HTTP 接口。
# 用法：
#   powershell -NoProfile -ExecutionPolicy Bypass -File D:\AiProject\xw-hemres\03多维分析与抓手识别\接口\stop.ps1

$ErrorActionPreference = "Continue"

$here = $PSScriptRoot
$stage03 = Split-Path -Parent $here
$root = Split-Path -Parent $stage03
$env:HERMES_HOME = Join-Path $root "hermes-home"
$hermesCmd = Join-Path $env:HERMES_HOME "bin\hermes.exe"
$serverPy = Join-Path $here "server.py"
$gatewayHealth = "http://127.0.0.1:8642/health"
$apiHealth = "http://127.0.0.1:18003/health"
$apiPort = 18003

function Test-HttpOk([string]$url) {
    try {
        $resp = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 3
        return ($resp.StatusCode -eq 200)
    } catch {
        return $false
    }
}

function Stop-Pids([int[]]$pids, [string]$label) {
    $uniq = $pids | Where-Object { $_ -gt 0 } | Select-Object -Unique
    if (-not $uniq) {
        Write-Host "$label : 未找到进程"
        return
    }
    foreach ($procId in $uniq) {
        try {
            $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
            if (-not $proc) { continue }
            Write-Host "$label : 停止 PID=$procId ($($proc.ProcessName))"
            Stop-Process -Id $procId -Force -ErrorAction Stop
        } catch {
            Write-Host "$label : 停止 PID=$procId 失败：$($_.Exception.Message)"
        }
    }
}

function Get-ListenPids([int]$port) {
    $rows = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if (-not $rows) { return @() }
    return @($rows | Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -gt 0 })
}

function Get-ServerPyPids {
    $target = $serverPy.ToLowerInvariant()
    $found = @()
    Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
        Where-Object {
            $_.Name -match '^python(\.exe)?$' -and
            $_.CommandLine -and
            $_.CommandLine.ToLowerInvariant().Contains($target)
        } |
        ForEach-Object { $found += [int]$_.ProcessId }
    return $found
}

Write-Host "正在停止 03 HTTP 接口..."
$apiPids = @()
$apiPids += Get-ListenPids $apiPort
$apiPids += Get-ServerPyPids
Stop-Pids $apiPids "03接口"

Start-Sleep -Seconds 1
if (Test-HttpOk $apiHealth) {
    Write-Host "警告: 03 接口仍可访问 $apiHealth ，请手动检查占用 $apiPort 的进程"
} else {
    Write-Host "03 HTTP 接口已停止"
}

Write-Host "正在停止 Hermes 网关..."
if (Test-Path -LiteralPath $hermesCmd) {
    try {
        & $hermesCmd gateway stop --yes | Out-Null
    } catch {
        Write-Host "gateway stop 调用失败：$($_.Exception.Message)"
    }
} else {
    Write-Host "未找到 Hermes 启动器: $hermesCmd ，改为按端口清理"
}

# 若 gateway stop 后仍在听，再按 8642 强杀
Start-Sleep -Seconds 1
if (Test-HttpOk $gatewayHealth) {
    $gwPids = Get-ListenPids 8642
    Stop-Pids $gwPids "网关"
    Start-Sleep -Seconds 1
}

if (Test-HttpOk $gatewayHealth) {
    Write-Host "警告: 网关仍可访问 $gatewayHealth"
} else {
    Write-Host "Hermes 网关已停止"
}

Write-Host "停止完成。需要再启动时执行 start.ps1"
