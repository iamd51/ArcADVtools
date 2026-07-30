@echo off
setlocal
chcp 65001 >nul

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0啟動敘事工坊.ps1"
set "ARCADV_EXIT_CODE=%ERRORLEVEL%"

if not "%ARCADV_EXIT_CODE%"=="0" (
    echo.
    echo 敘事工坊啟動失敗。請查看同一資料夾內的 launcher-error.log。
    echo.
    pause
)

exit /b %ARCADV_EXIT_CODE%
