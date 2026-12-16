# 在当前项目单独安装 Hermes v1.0.4。
# 不写入用户 PATH，不安装开机服务，不影响已有的 hermes-gui / hermes-xa / Local\hermes。
# 运行前确认本机代理 127.0.0.1:7897 已开启。
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File D:\AiProject\xw-hemres\scripts\install-isolated.ps1

$ErrorActionPreference = "Stop"
$root = "D:\AiProject\xw-hemres"
$agent = Join-Path $root "hermes-agent"
$hermesData = Join-Path $root "hermes-home"
$expected = "3158e0779add50282a6fa69e16e4eb2a26a9a623"
$proxy = "http://127.0.0.1:7897"

$env:HTTP_PROXY = $proxy
$env:HTTPS_PROXY = $proxy
$env:ALL_PROXY = $proxy
$env:NO_PROXY = "localhost,127.0.0.1"
# 只作用于本次进程。自带 Git 默认走 Windows schannel，经代理握手会失败。
# 系统 Git 用的是 openssl，这里保持一致，不改全局 git config。
$env:GIT_CONFIG_COUNT = "4"
$env:GIT_CONFIG_KEY_0 = "http.sslBackend"
$env:GIT_CONFIG_VALUE_0 = "openssl"
$env:GIT_CONFIG_KEY_1 = "http.proxy"
$env:GIT_CONFIG_VALUE_1 = $proxy
$env:GIT_CONFIG_KEY_2 = "https.proxy"
$env:GIT_CONFIG_VALUE_2 = $proxy
$env:GIT_CONFIG_KEY_3 = "http.version"
$env:GIT_CONFIG_VALUE_3 = "HTTP/1.1"
# 依赖包一次只下一个，避免代理同时开太多连接后把连接掐断。
$env:UV_CONCURRENT_DOWNLOADS = "1"
$env:UV_HTTP_TIMEOUT = "180"

New-Item -ItemType Directory -Force -Path $hermesData | Out-Null

$pinnedGit = Join-Path $hermesData "tools\git-2.56.1+1-win32-x64\cmd\git.exe"
if (Test-Path -LiteralPath $pinnedGit) {
    $git = $pinnedGit
} else {
    $git = "git"
}
Write-Host "使用 Git: $git"

Get-ChildItem -LiteralPath $root -Force -Directory -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -like ".hermes-clone-*" } |
    ForEach-Object {
        Write-Host "删除临时克隆目录: $($_.FullName)"
        Remove-Item -LiteralPath $_.FullName -Recurse -Force -ErrorAction SilentlyContinue
    }

$needClone = $true
if (Test-Path -LiteralPath (Join-Path $agent ".git")) {
    $existing = (& $git -C $agent rev-parse HEAD 2>$null)
    if ($LASTEXITCODE -eq 0 -and "$existing".Trim() -eq $expected) {
        Write-Host "源码已是官方 v1.0.4，跳过克隆"
        $needClone = $false
    }
}
if ($needClone) {
    if (Test-Path -LiteralPath $agent) {
        Write-Host "删除上次未完成的源码目录: $agent"
        Remove-Item -LiteralPath $agent -Recurse -Force
    }
    Write-Host "浅克隆 v1.0.4（只拉这一个提交）..."
    & $git -c http.sslBackend=openssl -c "http.proxy=$proxy" -c "https.proxy=$proxy" -c http.version=HTTP/1.1 -c http.postBuffer=524288000 `
        clone --depth 1 --branch v1.0.4 --config core.longpaths=true `
        https://github.com/NousResearch/hermes-agent.git $agent
    if ($LASTEXITCODE) { throw "git clone 失败，退出码 $LASTEXITCODE" }
    $head = (& $git -C $agent rev-parse HEAD).Trim()
    Write-Host "HEAD=$head"
    if ($head -ne $expected) {
        throw "提交不是官方 v1.0.4。期望 $expected，实际 $head"
    }
}

$savedPath = [Environment]::GetEnvironmentVariable("Path", "User")
$installer = Join-Path $env:TEMP "hermes-install-xw.ps1"
Write-Host "下载安装器..."
Invoke-WebRequest "https://hermesagent.com/install.ps1" -OutFile $installer

$code = 1
try {
    & powershell -NoProfile -ExecutionPolicy Bypass -File $installer `
        -InstallDir $agent `
        -HermesHome $hermesData `
        -NonInteractive `
        -NoGatewayService `
        -SkipBrowser `
        -SkipComputerUse
    $code = $LASTEXITCODE
    if ($null -eq $code) { $code = 0 }
} finally {
    [Environment]::SetEnvironmentVariable("Path", $savedPath, "User")
    $now = [Environment]::GetEnvironmentVariable("Path", "User")
    if ($now -eq $savedPath) {
        Write-Host "用户 PATH 已恢复"
    } else {
        Write-Host "用户 PATH 恢复失败，请检查安装是否改写了系统环境变量"
    }
}
if ($code) { throw "安装器退出码 $code。源码已在 $agent，可重新运行本脚本继续安装依赖。" }

Write-Host "安装完成。"
Write-Host "启动请用: $root\scripts\hermes.ps1"
Write-Host "不要在新终端直接执行 hermes，那会进到已有环境。"
