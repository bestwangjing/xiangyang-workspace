$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
$managedPython=Join-Path $projectRoot '.python\cpython-3.11.15-windows-x86_64-none\python.exe'
$legacyPython=Join-Path $projectRoot '.venv\Scripts\python.exe'
$selectedPython=if (Test-Path -LiteralPath $managedPython) { $managedPython } else { $legacyPython }
if (-not (Test-Path -LiteralPath $selectedPython)) { throw '项目 Python 运行时缺失，不停止现有服务。' }
$env:PYTHONPATH=Join-Path $projectRoot '.venv\Lib\site-packages'
# Same data-root precedence as start-workspace.ps1 (machine override file, env var, LOCALAPPDATA).
$dataRootFile=Join-Path $projectRoot '.data-root.local'
if (Test-Path -LiteralPath $dataRootFile) { $env:XIANGYANG_DATA_ROOT=(Get-Content -LiteralPath $dataRootFile -Raw).Trim() }
elseif (-not $env:XIANGYANG_DATA_ROOT) { $env:XIANGYANG_DATA_ROOT=Join-Path $env:LOCALAPPDATA 'XiangyangWorkspace' }
$port=if ($env:XIANGYANG_PORT) { [int]$env:XIANGYANG_PORT } else { 8766 }
$listeners=Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if ($listeners) {
    $baseUrl="http://127.0.0.1:$port"
    $session=New-Object Microsoft.PowerShell.Commands.WebRequestSession
    $null=Invoke-RestMethod -Uri "$baseUrl/api/session" -WebSession $session -TimeoutSec 3
    $response=Invoke-WebRequest -Uri "$baseUrl/api/health" -UseBasicParsing -WebSession $session -TimeoutSec 3
    $health=[Text.Encoding]::UTF8.GetString($response.RawContentStream.ToArray()) | ConvertFrom-Json
    $database=[IO.Path]::GetFullPath((Join-Path $env:XIANGYANG_DATA_ROOT 'data\workspace.db'))
    if ($health.app -ne 'xiangyang-workspace' -or [IO.Path]::GetFullPath($health.database) -ne $database) { throw '端口对应的工作台使用另一个数据目录。' }
    $jobs=Invoke-RestMethod -Uri "$baseUrl/api/jobs" -WebSession $session -TimeoutSec 3
    if ($jobs | Where-Object { $_.state -in @('running','queued','cancelling','recovery_required') }) { throw '请等正在执行或恢复的任务结束后再重启。' }
}
foreach ($listener in $listeners) {
    $ownedProcess=Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
    $launcherProcess=Get-CimInstance Win32_Process -Filter "ProcessId=$($ownedProcess.ParentProcessId)"
    if ($ownedProcess.CommandLine -notlike '*backend.run*' -or ($ownedProcess.ExecutablePath -notin @($managedPython,$legacyPython) -and $launcherProcess.ExecutablePath -notin @($managedPython,$legacyPython))) { throw '端口被其他程序使用，不停止该进程。' }
    Stop-Process -Id $listener.OwningProcess
}
Start-Sleep -Milliseconds 500
& (Join-Path $PSScriptRoot 'start-workspace.ps1') -NoBrowser
