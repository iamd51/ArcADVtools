@echo off
setlocal
chcp 65001 >nul

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0停止敘事工坊.ps1"
set "ARCADV_EXIT_CODE=%ERRORLEVEL%"

if not "%ARCADV_EXIT_CODE%"=="0" (
    echo.
    echo 敘事工坊停止程序執行失敗。
    echo.
    pause
)

exit /b %ARCADV_EXIT_CODE%
