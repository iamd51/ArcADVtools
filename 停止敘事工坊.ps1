$projectRoot = $PSScriptRoot
$processFile = Join-Path $projectRoot '.storyplanner-processes.json'

if (-not (Test-Path -LiteralPath $processFile)) {
    Write-Host '找不到由啟動器建立的程序記錄；沒有停止任何程序。'
    Start-Sleep -Seconds 2
    exit 0
}

$record = Get-Content -Raw -LiteralPath $processFile | ConvertFrom-Json

function Stop-RecordedProcessTree([int]$rootId) {
    $children = Get-CimInstance Win32_Process | Where-Object { $_.ParentProcessId -eq $rootId }
    foreach ($child in $children) {
        Stop-RecordedProcessTree -rootId $child.ProcessId
    }
    if (Get-Process -Id $rootId -ErrorAction SilentlyContinue) {
        Stop-Process -Id $rootId -Force -ErrorAction SilentlyContinue
    }
}

foreach ($processId in @($record.desktop, $record.api, $record.web)) {
    if ($processId) {
        Stop-RecordedProcessTree -rootId $processId
    }
}
Remove-Item -LiteralPath $processFile -Force
Write-Host '敘事工坊服務已停止。' -ForegroundColor Green
Start-Sleep -Seconds 2
