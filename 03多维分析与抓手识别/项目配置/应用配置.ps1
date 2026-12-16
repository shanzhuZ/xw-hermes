# 把项目配置应用到当前这一套 Hermes。
# 1. 按 模型配置.yaml 写入 hermes-home\config.yaml
# 2. 官方 DeepSeek 接口时，保证 hermes-home\.env 中有 DEEPSEEK_API_KEY
# 3. 按 技能同步.yaml 把项目技能同步到 hermes-home\skills
# 用法：
#   powershell -NoProfile -ExecutionPolicy Bypass -File D:\AiProject\xw-hemres\03多维分析与抓手识别\项目配置\应用配置.ps1

$ErrorActionPreference = "Stop"

$configDir = $PSScriptRoot
$projectRoot = Split-Path -Parent (Split-Path -Parent $configDir)
$hermesHome = Join-Path $projectRoot "hermes-home"
$hermesConfig = Join-Path $hermesHome "config.yaml"
$modelFile = Join-Path $configDir "模型配置.yaml"
$skillFile = Join-Path $configDir "技能同步.yaml"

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

function Set-EnvValue([string]$path, [string]$name, [string]$value) {
    $lines = @()
    if (Test-Path -LiteralPath $path) {
        $lines = [System.IO.File]::ReadAllLines($path)
    }
    $prefix = $name + "="
    $found = $false
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i].StartsWith($prefix)) {
            $lines[$i] = $prefix + $value
            $found = $true
            break
        }
    }
    if (-not $found) {
        $lines += ""
        $lines += "# DeepSeek 官方 API，仅供当前这一套 Hermes 使用。"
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
            Set-EnvValue $envPath "DEEPSEEK_API_KEY" $key
            Write-Host "已写入当前环境的 DEEPSEEK_API_KEY"
            return
        }
    }
    throw "未找到 DEEPSEEK_API_KEY。请先在 hermes-home\.env 中配置官方 DeepSeek 密钥。"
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
