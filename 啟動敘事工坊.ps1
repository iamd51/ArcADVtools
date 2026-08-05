$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$processFile = Join-Path $projectRoot '.storyplanner-processes.json'
$launcherErrorLog = Join-Path $projectRoot 'launcher-error.log'

trap {
    $message = "[$((Get-Date).ToString('yyyy-MM-dd HH:mm:ss'))] $($_.Exception.Message)"
    $message | Out-File -LiteralPath $launcherErrorLog -Encoding UTF8 -Append
    Write-Host '敘事工坊啟動失敗。' -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host "詳細記錄：$launcherErrorLog"
    exit 1
}

Set-Location -LiteralPath $projectRoot

if (-not (Test-Path -LiteralPath (Join-Path $projectRoot 'frontend\node_modules'))) {
    & npm.cmd --prefix frontend install
    if ($LASTEXITCODE -ne 0) { throw '前端套件安裝失敗。' }
}

$pythonCommand = Get-Command python.exe -ErrorAction Stop
$python = $pythonCommand.Source
& $python -c "import fastapi, sqlalchemy, alembic, PIL, openpyxl, playwright, webview" 2>$null
if ($LASTEXITCODE -ne 0) {
    & $python -m pip install -r backend\requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Python 套件安裝失敗。' }
}

$frontendIndex = Join-Path $projectRoot 'frontend\dist\index.html'
$needsBuild = -not (Test-Path -LiteralPath $frontendIndex)
if (-not $needsBuild) {
    $latestInput = Get-ChildItem -LiteralPath (Join-Path $projectRoot 'frontend\src') -Recurse -File |
        Sort-Object LastWriteTimeUtc -Descending |
        Select-Object -First 1
    if ($latestInput -and $latestInput.LastWriteTimeUtc -gt (Get-Item -LiteralPath $frontendIndex).LastWriteTimeUtc) {
        $needsBuild = $true
    }
}
if ($needsBuild) {
    & npm.cmd --prefix frontend run build
    if ($LASTEXITCODE -ne 0) { throw '前端 production build 失敗。' }
}

$pythonw = Join-Path (Split-Path -Parent $python) 'pythonw.exe'
if (-not (Test-Path -LiteralPath $pythonw)) { $pythonw = $python }
$desktopProcess = Start-Process -FilePath $pythonw -ArgumentList '-m','backend.desktop' -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru

$ready = $false
for ($attempt = 0; $attempt -lt 100; $attempt++) {
    if ($desktopProcess.HasExited) {
        $crashLog = Join-Path $env:LOCALAPPDATA 'ArcADVtools\logs\desktop-crash.log'
        throw "敘事工坊桌面視窗提早結束。請查看 $crashLog"
    }
    try {
        $ready = (Invoke-RestMethod 'http://127.0.0.1:47653/api/health' -TimeoutSec 1).status -eq 'ok'
        if ($ready) { break }
    } catch {}
    Start-Sleep -Milliseconds 150
}

if (-not $ready) { throw '敘事工坊桌面服務啟動逾時。' }

@{
    desktop = $desktopProcess.Id
    started_at = (Get-Date).ToString('o')
} | ConvertTo-Json | Set-Content -LiteralPath $processFile -Encoding UTF8

Write-Host '敘事工坊桌面視窗已啟動。' -ForegroundColor Green
Start-Sleep -Seconds 2
