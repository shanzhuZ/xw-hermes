# 把项目配置应用到当前这一套 Hermes。
# 1. 按 模型配置.yaml 写入 hermes-home\config.yaml
# 2. 官方 DeepSeek 接口时保证 DEEPSEEK_API_KEY；OpenRouter 时保证 OPENROUTER_API_KEY
# 3. 按 扩搜配置.yaml 把本项目独立 Firecrawl 写入这一套 Hermes
# 4. 保证本套 Hermes 网关 API 可用，供 03 接口调用
# 5. 按 技能同步.yaml 把项目技能同步到 hermes-home\skills
# 用法：
#   powershell -NoProfile -ExecutionPolicy Bypass -File D:\AiProject\xw-hemres\03多维分析与抓手识别\项目配置\应用配置.ps1

$ErrorActionPreference = "Stop"

$configDir = $PSScriptRoot
$projectRoot = Split-Path -Parent (Split-Path -Parent $configDir)
$hermesHome = Join-Path $projectRoot "hermes-home"
$hermesConfig = Join-Path $hermesHome "config.yaml"
$modelFile = Join-Path $configDir "模型配置.yaml"
$skillFile = Join-Path $configDir "技能同步.yaml"
$searchFile = Join-Path $configDir "扩搜配置.yaml"

function Read-SimpleYaml([string]$path) {
    $map = @{}
    Get-Content -LiteralPath $path -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith("#")) { return }
        $idx = $line.IndexOf(":")
        if ($idx -lt 1) { return }
        $key = $line.Substring(0, $idx).Trim()
        $value = $line.Substring($idx + 1).Trim().Trim('"').Trim("'")
        $map[$key] = $value
    }
    return $map
}

function Set-ModelConfig([string[]]$lines, [hashtable]$model) {
    $inModel = $false
    $done = @{
        default = $false
        provider = $false
        api_key = $false
        base_url = $false
        api_mode = $false
    }
    $map = @{
        default = $model["model"]
        provider = $model["provider"]
        api_key = $model["api_key"]
        base_url = $model["base_url"]
        api_mode = $model["api_mode"]
    }
    for ($i = 0; $i -lt $lines.Count; $i++) {
        $line = $lines[$i]
        if ($line -match "^model:\s*$") {
            $inModel = $true
            continue
        }
        if ($inModel -and $line -match "^[^\s#]") {
            break
        }
        if (-not $inModel) { continue }
        foreach ($key in @($done.Keys)) {
            if (-not $done[$key] -and $line -match ("^\s+" + [regex]::Escape($key) + "\s*:")) {
                $indent = ($line -replace "^(\s+).*", '$1')
                $lines[$i] = "$indent$key`: `"$($map[$key])`""
                $done[$key] = $true
                break
            }
        }
    }
    foreach ($key in $done.Keys) {
        if (-not $done[$key]) {
            throw "config.yaml 的 model 段中未找到可替换项: $key"
        }
    }
    return $lines
}

function Set-ExternalSkillDir([string[]]$lines, [string[]]$skillSrcs) {
    $start = -1
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match "^\s*external_dirs:\s*$") {
            $start = $i
            break
        }
    }
    if ($start -lt 0) {
        throw "config.yaml 中未找到 skills.external_dirs"
    }
    $end = $start
    for ($i = $start + 1; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match "^\s+- ") {
            $end = $i
        } else {
            break
        }
    }
    $before = @()
    if ($start -gt 0) { $before = $lines[0..($start - 1)] }
    $after = @()
    if ($end + 1 -lt $lines.Count) { $after = $lines[($end + 1)..($lines.Count - 1)] }
    $block = @("  external_dirs:")
    foreach ($src in $skillSrcs) {
        $block += ("    - " + ($src -replace "\\", "/"))
    }
    return @($before + $block + $after)
}

function Get-EnvValue([string]$path, [string]$name) {
    if (-not (Test-Path -LiteralPath $path)) { return "" }
    $prefix = $name + "="
    foreach ($line in [System.IO.File]::ReadAllLines($path)) {
        if ($line.StartsWith($prefix)) {
            return $line.Substring($prefix.Length).Trim()
        }
    }
    return ""
}

function Set-EnvValue([string]$path, [string]$name, [string]$value, [string]$comment = "") {
    $lines = @()
    if (Test-Path -LiteralPath $path) {
        $lines = [System.IO.File]::ReadAllLines($path)
    }
    $prefix = $name + "="
    $commented = "# " + $prefix
    $found = $false
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i].StartsWith($prefix) -or $lines[$i].StartsWith($commented)) {
            $lines[$i] = $prefix + $value
            $found = $true
            break
        }
    }
    if (-not $found) {
        $lines += ""
        if ($comment) {
            $lines += $comment
        }
        $lines += ($prefix + $value)
    }
    [System.IO.File]::WriteAllLines($path, $lines, [System.Text.UTF8Encoding]::new($false))
}

function Ensure-DeepSeekKey([string]$hermesHome, [hashtable]$model) {
    if ($model["provider"] -ne "deepseek") { return }
    $envPath = Join-Path $hermesHome ".env"
    $current = Get-EnvValue $envPath "DEEPSEEK_API_KEY"
    if ($current) { return }
    # 只读取本机已有官方密钥，写入当前隔离环境，不改其他 Hermes 目录。
    $candidates = @(
        "D:\hermes-xa\.env",
        "D:\hermes-gui\.env",
        "D:\hermes-hq\.env"
    )
    foreach ($src in $candidates) {
        $key = Get-EnvValue $src "DEEPSEEK_API_KEY"
        if ($key) {
            Set-EnvValue $envPath "DEEPSEEK_API_KEY" $key "# DeepSeek 官方 API，仅供当前这一套 Hermes 使用。"
            Write-Host "已写入当前环境的 DEEPSEEK_API_KEY"
            return
        }
    }
    throw "未找到 DEEPSEEK_API_KEY。请先在 hermes-home\.env 中配置官方 DeepSeek 密钥。"
}

function Ensure-OpenRouterKey([string]$hermesHome, [hashtable]$model) {
    if ($model["provider"] -ne "openrouter") { return }
    $envPath = Join-Path $hermesHome ".env"
    $current = Get-EnvValue $envPath "OPENROUTER_API_KEY"
    if ($current) { return }
    # 与 D:\hermes-hq-test 使用同一套 OpenRouter DeepSeek 密钥，只写入当前隔离环境。
    $candidates = @(
        "D:\hermes-hq-test\.env",
        "D:\hermes-hq\.env"
    )
    foreach ($src in $candidates) {
        $key = Get-EnvValue $src "OPENROUTER_API_KEY"
        if ($key) {
            Set-EnvValue $envPath "OPENROUTER_API_KEY" $key "# OpenRouter DeepSeek，仅供当前这一套 Hermes 使用。"
            Write-Host "已写入当前环境的 OPENROUTER_API_KEY"
            return
        }
    }
    throw "未找到 OPENROUTER_API_KEY。请先在 hermes-home\.env 中配置 OpenRouter 密钥。"
}

function Set-YamlBlock([string[]]$lines, [string]$header, [string[]]$block) {
    $start = -1
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match ("^" + [regex]::Escape($header) + "\s*$")) {
            $start = $i
            break
        }
    }
    if ($start -lt 0) {
        $out = @($lines)
        if ($out.Count -gt 0 -and $out[-1] -ne "") { $out += "" }
        return @($out + $block)
    }
    $end = $start
    for ($i = $start + 1; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match "^[^\s#]" -and $lines[$i] -notmatch "^\s*$") {
            break
        }
        $end = $i
    }
    $before = @()
    if ($start -gt 0) { $before = $lines[0..($start - 1)] }
    $after = @()
    if ($end + 1 -lt $lines.Count) { $after = $lines[($end + 1)..($lines.Count - 1)] }
    return @($before + $block + $after)
}

function Ensure-FirecrawlConfig([string]$hermesHome, [string]$hermesConfig, [hashtable]$search) {
    $envPath = Join-Path $hermesHome ".env"
    $apiUrl = $search["api_url"]
    $apiKey = $search["api_key"]
    $backend = $search["backend"]
    $mcpCmd = $search["mcp_command"]
    if (-not $apiUrl) { throw "扩搜配置.yaml 缺少 api_url" }
    if (-not $apiKey) { throw "扩搜配置.yaml 缺少 api_key" }
    if (-not $backend) { $backend = "firecrawl" }
    if (-not $mcpCmd) { throw "扩搜配置.yaml 缺少 mcp_command" }
    if (-not (Test-Path -LiteralPath $mcpCmd)) {
        throw "未找到 Firecrawl MCP 启动器: $mcpCmd"
    }

    Set-EnvValue $envPath "FIRECRAWL_API_URL" $apiUrl "# 本项目独立 Firecrawl 代理，仅供当前这一套 Hermes 使用。"
    Set-EnvValue $envPath "FIRECRAWL_API_KEY" $apiKey
    if ($search["http_proxy"]) {
        Set-EnvValue $envPath "HTTP_PROXY" $search["http_proxy"] "# 本机外网代理。内网地址见 NO_PROXY。"
    }
    if ($search["https_proxy"]) {
        Set-EnvValue $envPath "HTTPS_PROXY" $search["https_proxy"]
    }
    if ($search["no_proxy"]) {
        Set-EnvValue $envPath "NO_PROXY" $search["no_proxy"]
    }

    $lines = [System.IO.File]::ReadAllLines($hermesConfig)
    $webBlock = @(
        "web:",
        ("  backend: " + $backend),
        ("  search_backend: " + $backend),
        ("  extract_backend: " + $backend)
    )
    $lines = Set-YamlBlock $lines "web:" $webBlock

    $mcpBlock = @(
        "mcp_servers:",
        "  firecrawl:",
        "    enabled: true",
        ("    command: " + $mcpCmd),
        "    args: []",
        "    env:",
        "      FIRECRAWL_API_URL: `${FIRECRAWL_API_URL}",
        "      FIRECRAWL_API_KEY: `${FIRECRAWL_API_KEY}",
        "    supports_parallel_tool_calls: true",
        "    timeout: 180",
        "    connect_timeout: 60"
    )
    $hasLiveMcp = $false
    foreach ($line in $lines) {
        if ($line -match "^mcp_servers:\s*$") {
            $hasLiveMcp = $true
            break
        }
    }
    if ($hasLiveMcp) {
        $lines = Set-YamlBlock $lines "mcp_servers:" $mcpBlock
    } else {
        if ($lines.Count -gt 0 -and $lines[-1] -ne "") { $lines += "" }
        $lines += $mcpBlock
    }
    [System.IO.File]::WriteAllLines($hermesConfig, $lines, [System.Text.UTF8Encoding]::new($false))
    Write-Host "已写入扩搜后端: $backend"
    Write-Host "Firecrawl 地址: $apiUrl"
}

function New-ApiServerKey {
    $bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return (([System.BitConverter]::ToString($bytes) -replace "-", "").ToLowerInvariant())
}

function Ensure-ApiServerConfig([string]$hermesHome) {
    $envPath = Join-Path $hermesHome ".env"
    $key = Get-EnvValue $envPath "API_SERVER_KEY"
    if (-not $key -or $key.Length -lt 16) {
        $key = New-ApiServerKey
        Set-EnvValue $envPath "API_SERVER_KEY" $key "# 本套 Hermes 网关 API 密钥，供 03 接口调用。不要对外展示。"
    }
    Set-EnvValue $envPath "API_SERVER_HOST" "127.0.0.1" "# 本套 Hermes 网关只监听本机。"
    Set-EnvValue $envPath "API_SERVER_PORT" "8642"
    Write-Host "已写入网关 API: http://127.0.0.1:8642"
}

function Copy-SkillPackage([string]$source, [string]$destRoot) {
    $skillFilePath = Join-Path $source "SKILL.md"
    if (-not (Test-Path -LiteralPath $skillFilePath)) {
        Write-Host "跳过非技能目录: $source"
        return
    }
    $name = Split-Path -Leaf $source
    New-Item -ItemType Directory -Force -Path $destRoot | Out-Null
    $target = Join-Path $destRoot $name
    if (Test-Path -LiteralPath $target) {
        Remove-Item -LiteralPath $target -Recurse -Force
    }
    Copy-Item -LiteralPath $source -Destination $target -Recurse -Force
    Write-Host "已同步技能: $name"
}

if (-not (Test-Path -LiteralPath $hermesConfig)) {
    throw "未找到 Hermes 配置: $hermesConfig"
}

$model = Read-SimpleYaml $modelFile
if (-not $model.ContainsKey("api_key") -or $null -eq $model["api_key"]) {
    $model["api_key"] = ""
}
Ensure-DeepSeekKey $hermesHome $model
Ensure-OpenRouterKey $hermesHome $model
$skill = Read-SimpleYaml $skillFile
$skillSrc = $skill["源目录"]
$skillDst = $skill["目标目录"]
$stage03 = Split-Path -Parent $configDir

# 全部项目技能都放在 技能 目录下。
# 含 SKILL.md 的目录按技能包同步；不含 SKILL.md 的目录（如 xw）继续向下找子技能。
$skillPackages = New-Object System.Collections.Generic.List[object]
function Add-SkillPackages([string]$root, [string]$destRoot) {
    if (-not (Test-Path -LiteralPath $root)) { return }
    Get-ChildItem -LiteralPath $root -Directory | ForEach-Object {
        $skillFilePath = Join-Path $_.FullName "SKILL.md"
        if (Test-Path -LiteralPath $skillFilePath) {
            $skillPackages.Add(@{ Source = $_.FullName; Dest = $destRoot })
        } else {
            $subDest = Join-Path $destRoot $_.Name
            Add-SkillPackages $_.FullName $subDest
        }
    }
}
Add-SkillPackages (Join-Path $stage03 "技能") $skillDst

$externalDirs = @(
    (Join-Path $stage03 "技能")
)

$lines = [System.IO.File]::ReadAllLines($hermesConfig)
$lines = Set-ModelConfig $lines $model
$lines = Set-ExternalSkillDir $lines $externalDirs
[System.IO.File]::WriteAllLines($hermesConfig, $lines, [System.Text.UTF8Encoding]::new($false))

if (-not (Test-Path -LiteralPath $searchFile)) {
    throw "未找到扩搜配置: $searchFile"
}
$search = Read-SimpleYaml $searchFile
Ensure-FirecrawlConfig $hermesHome $hermesConfig $search
Ensure-ApiServerConfig $hermesHome

if (-not (Test-Path -LiteralPath $skillSrc)) {
    throw "未找到技能源目录: $skillSrc"
}
New-Item -ItemType Directory -Force -Path $skillDst | Out-Null

foreach ($pkg in $skillPackages) {
    Copy-SkillPackage $pkg.Source $pkg.Dest
}

Write-Host "已写入模型: $($model['model'])"
Write-Host "接口地址: $($model['base_url'])"
Write-Host "技能目标: $skillDst"
