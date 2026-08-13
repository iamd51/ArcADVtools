$ErrorActionPreference = 'Stop'
$versionMatch = [regex]::Match((Get-Content -LiteralPath (Join-Path $PSScriptRoot 'ArcADVtools.iss') -Raw), '#define MyAppVersion "([^"]+)"')
if (-not $versionMatch.Success) { throw '無法從 ArcADVtools.iss 讀取版本號。' }
$installer = Join-Path $PSScriptRoot "installer\ArcADVtools-Setup-$($versionMatch.Groups[1].Value).exe"
$tempRoot = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath())
$testId = [guid]::NewGuid().ToString('N')
$installRoot = Join-Path $tempRoot "ArcADVtools-install-qa-$testId"
$dataRoot = Join-Path $tempRoot "ArcADVtools-install-data-qa-$testId"

foreach ($path in @($installRoot, $dataRoot)) {
    $resolved = [System.IO.Path]::GetFullPath($path)
    if (-not $resolved.StartsWith($tempRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw 'Installer QA path escaped the temporary directory.'
    }
}
if (-not (Test-Path -LiteralPath $installer)) { throw "找不到安裝程式：$installer" }

$setup = Start-Process -FilePath $installer -ArgumentList @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/DIR=$installRoot") -WindowStyle Hidden -Wait -PassThru
if ($setup.ExitCode -ne 0) { throw "安裝程式錯誤碼：$($setup.ExitCode)" }

$executable = Join-Path $installRoot 'ArcADVtools.exe'
$uninstaller = Join-Path $installRoot 'unins000.exe'
$figmaManifest = Join-Path $installRoot 'Figma接收器\manifest.json'
if (-not (Test-Path -LiteralPath $executable) -or -not (Test-Path -LiteralPath $uninstaller) -or -not (Test-Path -LiteralPath $figmaManifest)) {
    throw '安裝後缺少主程式、解除安裝程式或 Figma 接收器。'
}

$assetRoot = Join-Path $installRoot '_internal\frontend\dist\app-static'
$currentAsset = Get-ChildItem -LiteralPath $assetRoot -Filter '*.js' | Select-Object -First 1
if (-not $currentAsset) { throw '安裝後缺少前端資源。' }
$staleAsset = Join-Path $assetRoot 'obsolete-cache-file.js'
Copy-Item -LiteralPath $currentAsset.FullName -Destination $staleAsset
$overwriteSetup = Start-Process -FilePath $installer -ArgumentList @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/DIR=$installRoot") -WindowStyle Hidden -Wait -PassThru
if ($overwriteSetup.ExitCode -ne 0) { throw "覆蓋安裝程式錯誤碼：$($overwriteSetup.ExitCode)" }
$staleAssetsRemoved = -not (Test-Path -LiteralPath $staleAsset)
if (-not $staleAssetsRemoved) { throw '覆蓋安裝後仍殘留舊版前端資源。' }

$env:ARCADV_DATA_ROOT = $dataRoot
$env:ARCADV_NO_BROWSER = '1'
$process = Start-Process -FilePath $executable -WindowStyle Hidden -PassThru
try {
    $health = $null
    for ($attempt = 0; $attempt -lt 100; $attempt++) {
        if ($process.HasExited) { throw "安裝版提早結束，錯誤碼：$($process.ExitCode)" }
        try {
            $health = Invoke-RestMethod 'http://127.0.0.1:47653/api/health' -TimeoutSec 1
            if ($health.status -eq 'ok') { break }
        } catch {}
        Start-Sleep -Milliseconds 150
    }
    if (-not $health -or $health.status -ne 'ok') { throw '安裝版健康檢查逾時。' }
    $pageStatus = (Invoke-WebRequest 'http://127.0.0.1:47653/' -UseBasicParsing -TimeoutSec 5).StatusCode
    $sampleExists = Test-Path -LiteralPath (Join-Path $dataRoot 'sample-project\幽町奇譚.storyproject\project.db')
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
    if ($pageStatus -ne 200 -or -not $sampleExists -or -not $figmaReady -or -not $variableEffectsReady -or -not $backupReady) { throw '安裝版首頁、示範資料、旗標效果、備份中心或 Figma 發佈資料不完整。' }
    [PSCustomObject]@{
        SetupExitCode = $setup.ExitCode
        OverwriteExitCode = $overwriteSetup.ExitCode
        StaleAssetsRemoved = $staleAssetsRemoved
        AppHealth = $health.status
        PageStatus = $pageStatus
        SampleCopied = $sampleExists
        FigmaReceiver = Test-Path -LiteralPath $figmaManifest
        FigmaPublish = $figmaReady
        FigmaNodes = $figmaPublish.node_count
        SchemaRevision = $health.schema_revision
        VariableEffects = $graph.variable_effects.Count
        BackupCenter = $backupReady
        Backups = $backupHistory.Count
        InstallRoot = $installRoot
    } | Format-List
} finally {
    if (-not $process.HasExited) {
        Stop-Process -Id $process.Id -Force
        $process.WaitForExit(10000) | Out-Null
    }
    Remove-Item Env:\ARCADV_DATA_ROOT -ErrorAction SilentlyContinue
    Remove-Item Env:\ARCADV_NO_BROWSER -ErrorAction SilentlyContinue
}

$uninstall = Start-Process -FilePath $uninstaller -ArgumentList @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART') -WindowStyle Hidden -Wait -PassThru
if ($uninstall.ExitCode -ne 0) { throw "解除安裝程式錯誤碼：$($uninstall.ExitCode)" }
Start-Sleep -Milliseconds 500

if (Test-Path -LiteralPath $installRoot) {
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        try {
            Remove-Item -LiteralPath $installRoot -Recurse -Force -ErrorAction Stop
            break
        } catch {
            if ($attempt -eq 19) { throw }
            Start-Sleep -Milliseconds 250
        }
    }
}
if (Test-Path -LiteralPath $dataRoot) {
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        try {
            Remove-Item -LiteralPath $dataRoot -Recurse -Force -ErrorAction Stop
            break
        } catch {
            if ($attempt -eq 19) { throw }
            Start-Sleep -Milliseconds 250
        }
    }
}
Write-Host '安裝、啟動與解除安裝驗收通過。' -ForegroundColor Green
