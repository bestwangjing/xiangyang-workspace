param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$managedPython = Join-Path $projectRoot '.python\cpython-3.11.15-windows-x86_64-none\python.exe'
$pythonPath = if (Test-Path -LiteralPath $managedPython) { $managedPython } else { Join-Path $projectRoot '.venv\Scripts\python.exe' }
$env:PYTHONPATH = Join-Path $projectRoot '.venv\Lib\site-packages'
# Data root precedence: per-machine .data-root.local file, then XIANGYANG_DATA_ROOT,
# then a portable LOCALAPPDATA default (machines without a D: drive must still work).
$dataRootFile = Join-Path $projectRoot '.data-root.local'
if (Test-Path -LiteralPath $dataRootFile) { $env:XIANGYANG_DATA_ROOT = (Get-Content -LiteralPath $dataRootFile -Raw).Trim() }
elseif (-not $env:XIANGYANG_DATA_ROOT) { $env:XIANGYANG_DATA_ROOT = Join-Path $env:LOCALAPPDATA 'XiangyangWorkspace' }
$port = if ($env:XIANGYANG_PORT) { [int]$env:XIANGYANG_PORT } else { 8766 }
if ($port -lt 1 -or $port -gt 65535) { throw 'XIANGYANG_PORT 必须为有效端口。' }
$baseUrl = "http://127.0.0.1:$port"
$env:XIANGYANG_DATA_ROOT = [IO.Path]::GetFullPath($env:XIANGYANG_DATA_ROOT)
$expectedDatabase = Join-Path $env:XIANGYANG_DATA_ROOT 'data\workspace.db'
function Get-WorkspaceHealth {
    try {
        $session = New-Object Microsoft.PowerShell.Commands.WebRequestSession
        $null = Invoke-RestMethod -Uri "$baseUrl/api/session" -WebSession $session -TimeoutSec 2
        $response = Invoke-WebRequest -Uri "$baseUrl/api/health" -UseBasicParsing -WebSession $session -TimeoutSec 2
        return ([Text.Encoding]::UTF8.GetString($response.RawContentStream.ToArray()) | ConvertFrom-Json)
    } catch { return $null }
}
function Show-Workspace {
    Write-Output "工作台已启动：$baseUrl"
    if (-not $NoBrowser) { Start-Process $baseUrl }
}
function Test-TargetWorkspace($health) {
    return $health -and $health.app -eq 'xiangyang-workspace' -and $health.database -and [IO.Path]::GetFullPath($health.database) -eq $expectedDatabase
}
if (Test-TargetWorkspace (Get-WorkspaceHealth)) { Show-Workspace; return }
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
    throw "端口 $port 已被其他服务或数据目录使用。请设置 XIANGYANG_PORT 后再启动。"
}
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Python 环境缺失，请按开发使用说明安装依赖。' }
if (-not (Test-Path -LiteralPath (Join-Path $projectRoot 'web-dist\index.html'))) { throw '前端构建缺失，请运行 npm run build。' }
$logRoot = Join-Path $projectRoot 'runtime-logs'
New-Item -ItemType Directory -Path $logRoot -Force | Out-Null
Start-Process -FilePath $pythonPath -ArgumentList '-m','backend.run' -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logRoot 'server.out.log') -RedirectStandardError (Join-Path $logRoot 'server.err.log')
for ($attempt=0; $attempt -lt 30; $attempt++) {
    Start-Sleep -Milliseconds 500
    if (Test-TargetWorkspace (Get-WorkspaceHealth)) { Show-Workspace; return }
}
throw "服务未能启动，请查看 $logRoot\server.err.log"
