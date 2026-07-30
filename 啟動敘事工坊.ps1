$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$processFile = Join-Path $projectRoot '.storyplanner-processes.json'
$apiLog = Join-Path $projectRoot 'api.log'
$apiErrorLog = Join-Path $projectRoot 'api-error.log'
$webLog = Join-Path $projectRoot 'web.log'
$webErrorLog = Join-Path $projectRoot 'web-error.log'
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

if (-not (Test-Path -LiteralPath (Join-Path $projectRoot 'node_modules'))) {
    npm install
}
if (-not (Test-Path -LiteralPath (Join-Path $projectRoot 'frontend\node_modules'))) {
    npm --prefix frontend install
}

python -c "import fastapi, sqlalchemy, alembic, PIL, openpyxl, playwright" 2>$null
if ($LASTEXITCODE -ne 0) {
    python -m pip install -r backend\requirements.txt
}

$apiReady = $false
try {
    $apiReady = (Invoke-RestMethod 'http://127.0.0.1:8000/api/health' -TimeoutSec 1).status -eq 'ok'
} catch {}

$apiProcess = $null
if (-not $apiReady) {
    $apiProcess = Start-Process -FilePath 'python' -ArgumentList '-m','uvicorn','backend.app.main:app','--host','127.0.0.1','--port','8000' -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput $apiLog -RedirectStandardError $apiErrorLog
}

$webReady = $false
try {
    $webReady = (Invoke-WebRequest 'http://127.0.0.1:5173/' -UseBasicParsing -TimeoutSec 1).StatusCode -eq 200
} catch {}

$webProcess = $null
if (-not $webReady) {
    $webProcess = Start-Process -FilePath 'npm.cmd' -ArgumentList '--prefix','frontend','run','dev','--','--host','127.0.0.1' -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput $webLog -RedirectStandardError $webErrorLog
}

for ($attempt = 0; $attempt -lt 40; $attempt++) {
    try {
        $apiReady = (Invoke-RestMethod 'http://127.0.0.1:8000/api/health' -TimeoutSec 1).status -eq 'ok'
        $webReady = (Invoke-WebRequest 'http://127.0.0.1:5173/' -UseBasicParsing -TimeoutSec 1).StatusCode -eq 200
        if ($apiReady -and $webReady) { break }
    } catch {}
    Start-Sleep -Milliseconds 500
}

if (-not ($apiReady -and $webReady)) {
    throw '敘事工坊未能完整啟動，請查看 api-error.log 與 web-error.log。'
}

@{
    api = if ($apiProcess) { $apiProcess.Id } else { $null }
    web = if ($webProcess) { $webProcess.Id } else { $null }
    started_at = (Get-Date).ToString('o')
} | ConvertTo-Json | Set-Content -LiteralPath $processFile -Encoding UTF8

Start-Process 'http://127.0.0.1:5173/'
Write-Host '敘事工坊已啟動：http://127.0.0.1:5173/' -ForegroundColor Green
Write-Host '需要關閉服務時，請雙擊「停止敘事工坊.bat」。'
Start-Sleep -Seconds 2
