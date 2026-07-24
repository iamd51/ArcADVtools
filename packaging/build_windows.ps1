param(
    [switch]$InstallInnoSetup
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$buildEnvironment = Join-Path $projectRoot '.build-venv'
$python = Join-Path $buildEnvironment 'Scripts\python.exe'
$installerScript = Join-Path $PSScriptRoot 'ArcADVtools.iss'

Set-Location -LiteralPath $projectRoot
npm --prefix frontend run build
if (-not (Test-Path -LiteralPath (Join-Path $projectRoot 'figma-plugin\node_modules'))) {
    npm --prefix figma-plugin ci
}
npm --prefix figma-plugin run check
npm --prefix figma-plugin run build

if (-not (Test-Path -LiteralPath $python)) {
    python -m venv $buildEnvironment
}
& $python -m pip install --disable-pip-version-check -r backend\requirements.txt pyinstaller
& $python packaging\create_icon.py
& $python -m PyInstaller --noconfirm --clean --distpath packaging\release --workpath packaging\build packaging\ArcADVtools.spec

$figmaReceiver = Join-Path $projectRoot 'packaging\release\ArcADVtools\Figma接收器'
New-Item -ItemType Directory -Force -Path $figmaReceiver | Out-Null
Copy-Item -LiteralPath (Join-Path $projectRoot 'figma-plugin\manifest.json') -Destination $figmaReceiver -Force
Copy-Item -LiteralPath (Join-Path $projectRoot 'figma-plugin\code.js') -Destination $figmaReceiver -Force
Copy-Item -LiteralPath (Join-Path $projectRoot 'figma-plugin\README.md') -Destination $figmaReceiver -Force

$iscc = Get-Command iscc.exe -ErrorAction SilentlyContinue
if (-not $iscc) {
    $knownPaths = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'),
        'C:\Program Files (x86)\Inno Setup 6\ISCC.exe',
        'C:\Program Files\Inno Setup 6\ISCC.exe'
    )
    $isccPath = $knownPaths | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if ($isccPath) { $iscc = Get-Item -LiteralPath $isccPath }
}
if (-not $iscc -and $InstallInnoSetup) {
    winget install --id JRSoftware.InnoSetup --exact --silent --accept-package-agreements --accept-source-agreements
    $postInstallPaths = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'),
        'C:\Program Files (x86)\Inno Setup 6\ISCC.exe',
        'C:\Program Files\Inno Setup 6\ISCC.exe'
    )
    $isccPath = $postInstallPaths | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if ($isccPath) { $iscc = Get-Item -LiteralPath $isccPath }
}
if (-not $iscc) {
    throw '找不到 Inno Setup。安裝後重新執行，或使用 -InstallInnoSetup 自動安裝。'
}

Push-Location -LiteralPath $PSScriptRoot
try {
    & $iscc.FullName $installerScript
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup 編譯失敗，錯誤碼：$LASTEXITCODE" }
} finally {
    Pop-Location
}

$installer = Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'installer') -Filter 'ArcADVtools-Setup-*.exe' | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $installer) { throw 'Inno Setup 未產生安裝程式。' }
Write-Host "安裝程式已建立：$($installer.FullName)" -ForegroundColor Green
