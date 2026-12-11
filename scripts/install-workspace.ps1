[CmdletBinding()]
param([switch]$DesktopShortcut, [switch]$SkipStart, [switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    $python = $null
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        & $launcher.Source -3.11 --version
        if ($LASTEXITCODE -eq 0) { $python = $launcher.Source; $pythonArgs = @('-3.11') }
    }
    if (-not $python) { $python = (Get-Command python.exe).Source; $pythonArgs = @() }
    & $python @pythonArgs -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3,11) else 1)'
    if ($LASTEXITCODE -ne 0) { throw '请先安装 Python 3.11。' }
    $nodeVersion = & node.exe --version
    if ($LASTEXITCODE -ne 0 -or [version]$nodeVersion.TrimStart('v') -lt [version]'20.0') { throw '请先安装 Node.js 20 或更新的 LTS 版本。' }
    $venvPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $venvPython)) {
        & $python @pythonArgs -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw '创建 Python 环境失败。' }
    }
    & $venvPython -m pip install --disable-pip-version-check --no-input --only-binary ':all:' -r requirements.lock.txt
    if ($LASTEXITCODE -ne 0) { throw '安装 Python 依赖失败。' }
    & $venvPython -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Python 依赖检查失败。' }
    & npm.cmd ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw '安装前端依赖失败。' }
    & npm.cmd run build
    if ($LASTEXITCODE -ne 0) { throw '构建前端失败。' }
    if ($DesktopShortcut) {
        $shell = New-Object -ComObject WScript.Shell
        $shortcutPath = Join-Path ([Environment]::GetFolderPath('Desktop')) '向阳AI工作台.lnk'
        $shortcut = $shell.CreateShortcut($shortcutPath)
        $startFile = Join-Path $PSScriptRoot 'start-workspace.ps1'
        $shortcut.TargetPath = (Get-Command powershell.exe).Source
        $shortcut.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + $startFile + '"'
        $shortcut.WorkingDirectory = $projectRoot
        $shortcut.Save()
    }
} finally { Pop-Location }
if (-not $SkipStart) { & (Join-Path $PSScriptRoot 'start-workspace.ps1') -NoBrowser:$NoBrowser }
