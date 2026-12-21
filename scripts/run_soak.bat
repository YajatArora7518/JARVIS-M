@echo off
setlocal EnableExtensions
set "SCRIPT_DIR=%~dp0"
set "MODE=%~1"
if "%MODE%"=="" set "MODE=active"
set "MINUTES=%~2"
if "%MINUTES%"=="" set "MINUTES=30"

powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%run_soak.ps1" -Mode "%MODE%" -DurationMinutes %MINUTES%
exit /b %ERRORLEVEL%
