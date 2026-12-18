# 只启动当前项目这一套 Hermes。不修改用户 PATH。
# 用法：.\scripts\hermes.ps1
#       .\scripts\hermes.ps1 model
#       .\scripts\hermes.ps1 setup

$root = Split-Path -Parent $PSScriptRoot
$env:HERMES_HOME = Join-Path $root "hermes-home"

$hermesCmd = Join-Path $env:HERMES_HOME "bin\hermes.cmd"
if (-not (Test-Path -LiteralPath $hermesCmd)) {
    $hermesExe = Join-Path $env:HERMES_HOME "bin\hermes.exe"
    if (Test-Path -LiteralPath $hermesExe) {
        $hermesCmd = $hermesExe
    }
}
if (-not (Test-Path -LiteralPath $hermesCmd)) {
    Write-Error "未找到启动器: $(Join-Path $env:HERMES_HOME 'bin\hermes.cmd')。请先运行 scripts\install-isolated.ps1"
    exit 1
}

$applyConfig = Join-Path $root "03多维分析与抓手识别\项目配置\应用配置.ps1"
if (-not (Test-Path -LiteralPath $applyConfig)) {
    Write-Error "未找到项目配置脚本: $applyConfig"
    exit 1
}
& powershell -NoProfile -ExecutionPolicy Bypass -File $applyConfig
if ($LASTEXITCODE) { exit $LASTEXITCODE }

$firecrawlHealth = "http://127.0.0.1:3011/health"
try {
    $health = Invoke-WebRequest -Uri $firecrawlHealth -UseBasicParsing -TimeoutSec 2
    if ($health.StatusCode -eq 200) {
        Write-Host "Firecrawl 代理已就绪: $firecrawlHealth"
    }
} catch {
    Write-Host "Firecrawl 代理未启动。03 默认不联网搜索，不必先启动它。"
    Write-Host "只有开启网上扩搜时，才运行:"
    Write-Host "powershell -NoProfile -ExecutionPolicy Bypass -File `"$root\03多维分析与抓手识别\项目配置\firecrawl-proxy\start.ps1`""
}

Write-Host "HERMES_HOME=$($env:HERMES_HOME)"
& $hermesCmd @args
exit $LASTEXITCODE
