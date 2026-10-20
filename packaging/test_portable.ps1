$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$executable = Join-Path $PSScriptRoot 'release\ArcADVtools\ArcADVtools.exe'
$figmaManifest = Join-Path $PSScriptRoot 'release\ArcADVtools\Figma接收器\manifest.json'
$qaRoot = Join-Path ([System.IO.Path]::GetTempPath()) ('ArcADVtools-package-qa-' + [guid]::NewGuid().ToString('N'))
$qaResolved = [System.IO.Path]::GetFullPath($qaRoot)
$tempResolved = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath())

if (-not $qaResolved.StartsWith($tempResolved, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw 'QA path escaped the temporary directory.'
}
if (-not (Test-Path -LiteralPath $executable)) {
    throw "找不到封裝程式：$executable"
}
if (-not (Test-Path -LiteralPath $figmaManifest)) {
    throw "找不到 Figma 接收器：$figmaManifest"
}
$mcpBridge = Join-Path $PSScriptRoot 'release\ArcADVtools\ArcADVtools-mcp.exe'
if (-not (Test-Path -LiteralPath $mcpBridge)) {
    throw "找不到 AI 代理連線程式：$mcpBridge"
}

$env:ARCADV_DATA_ROOT = $qaResolved
$env:ARCADV_NO_BROWSER = '1'
$process = Start-Process -FilePath $executable -WindowStyle Hidden -PassThru
try {
    $health = $null
    for ($attempt = 0; $attempt -lt 100; $attempt++) {
        if ($process.HasExited) { throw "封裝程式提早結束，錯誤碼：$($process.ExitCode)" }
        try {
            $health = Invoke-RestMethod 'http://127.0.0.1:47653/api/health' -TimeoutSec 1
            if ($health.status -eq 'ok') { break }
        } catch {}
        Start-Sleep -Milliseconds 150
    }
    if (-not $health -or $health.status -ne 'ok') { throw '封裝程式健康檢查逾時。' }

    $page = Invoke-WebRequest 'http://127.0.0.1:47653/' -UseBasicParsing -TimeoutSec 5
    $scriptAsset = [regex]::Match($page.Content, 'src="([^"]+\.js)"').Groups[1].Value
    $styleAsset = [regex]::Match($page.Content, 'href="([^"]+\.css)"').Groups[1].Value
    $scriptStatus = (Invoke-WebRequest ("http://127.0.0.1:47653$scriptAsset") -UseBasicParsing -TimeoutSec 5).StatusCode
    $styleStatus = (Invoke-WebRequest ("http://127.0.0.1:47653$styleAsset") -UseBasicParsing -TimeoutSec 5).StatusCode
    $sampleExists = Test-Path -LiteralPath (Join-Path $qaResolved 'sample-project\幽町奇譚.storyproject\project.db')
    $figmaPublish = Invoke-RestMethod -Method Post "http://127.0.0.1:47653/api/projects/$($health.project)/publishes/figma" -TimeoutSec 5
    $figmaLatest = Invoke-RestMethod 'http://127.0.0.1:47653/api/figma/publish/latest' -TimeoutSec 5
    $graph = Invoke-RestMethod "http://127.0.0.1:47653/api/projects/$($health.project)/graph" -TimeoutSec 5
    $backupSettings = Invoke-RestMethod 'http://127.0.0.1:47653/api/backup-settings' -TimeoutSec 5
    $backupSnapshot = Invoke-RestMethod -Method Post "http://127.0.0.1:47653/api/projects/$($health.project)/backups?reason=automatic&force=false" -TimeoutSec 15
    $backupHistory = Invoke-RestMethod "http://127.0.0.1:47653/api/projects/$($health.project)/backups" -TimeoutSec 5
    $figmaReady = $figmaLatest.format -eq 'arcadv-figma-publish' -and
        $figmaLatest.revision -eq $figmaPublish.revision -and
        $figmaLatest.nodes.Count -eq $figmaPublish.node_count
    $variableEffectsReady = $health.schema_revision -eq '0005_node_resource_links' -and $graph.variable_effects.Count -ge 3
    $backupReady = $backupSettings.enabled -and $backupSnapshot.created -and $backupHistory.Count -ge 1
    if ($page.StatusCode -ne 200 -or $scriptStatus -ne 200 -or $styleStatus -ne 200 -or -not $sampleExists -or -not $figmaReady -or -not $variableEffectsReady -or -not $backupReady) {
        throw '封裝程式未完整提供首頁、靜態資源、示範專案、旗標效果、備份中心或 Figma 發佈資料。'
    }
    [PSCustomObject]@{
        Pid = $process.Id
        Health = $health.status
        Project = $health.project
        PageStatus = $page.StatusCode
        ScriptStatus = $scriptStatus
        StyleStatus = $styleStatus
        SampleCopied = $sampleExists
        FigmaReceiver = Test-Path -LiteralPath $figmaManifest
        FigmaPublish = $figmaReady
        FigmaNodes = $figmaPublish.node_count
        SchemaRevision = $health.schema_revision
        VariableEffects = $graph.variable_effects.Count
        BackupCenter = $backupReady
        Backups = $backupHistory.Count
        DataRoot = $qaResolved
    } | Format-List
} catch {
    $crashLog = Join-Path $qaResolved 'logs\desktop-crash.log'
    if (Test-Path -LiteralPath $crashLog) {
        Write-Host (Get-Content -LiteralPath $crashLog -Raw) -ForegroundColor Red
    }
    throw
} finally {
    if (-not $process.HasExited) {
        Stop-Process -Id $process.Id -Force
        $process.WaitForExit(10000) | Out-Null
    }
    Remove-Item Env:\ARCADV_DATA_ROOT -ErrorAction SilentlyContinue
    Remove-Item Env:\ARCADV_NO_BROWSER -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $qaResolved) {
        if (-not $qaResolved.StartsWith($tempResolved, [System.StringComparison]::OrdinalIgnoreCase)) {
            throw 'Refusing to remove QA data outside the temporary directory.'
        }
        for ($attempt = 0; $attempt -lt 20; $attempt++) {
            try {
                Remove-Item -LiteralPath $qaResolved -Recurse -Force -ErrorAction Stop
                break
            } catch {
                if ($attempt -eq 19) { throw }
                Start-Sleep -Milliseconds 250
            }
        }
    }
}
