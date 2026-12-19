@echo off
setlocal EnableExtensions

REM JARVIS Private Beta - Safe Disposable Smoke-Profile Cleanup
REM ONLY run this AFTER SM-08 is finished and JarvisPrivate.exe has fully exited.
REM Usage:
REM   cleanup_smoke.bat <GUID>
REM   OR
REM   cleanup_smoke.bat "%TEMP%\jarvis-smoke-<GUID>"

set "ARG=%~1"
if not defined ARG (
    echo [ERROR] Missing GUID or smoke folder path.
    echo Usage: %~nx0 ^<GUID^>
    exit /b 1
)

tasklist /FI "IMAGENAME eq JarvisPrivate.exe" 2>nul | find /I "JarvisPrivate.exe" >nul
if not errorlevel 1 (
    echo [REFUSED] JarvisPrivate.exe is still running!
    echo Quit JARVIS cleanly, wait until it disappears from Task Manager, then retry.
    exit /b 2
)

if exist "%ARG%\JARVIS\profiles\" (
    set "TARGET_DIR=%ARG%"
    for %%I in ("%ARG%") do set "LEAF=%%~nxI"
    set "TARGET_ID=%LEAF:jarvis-smoke-=%"
) else (
    set "TARGET_ID=%ARG%"
    set "TARGET_DIR=%TEMP%\jarvis-smoke-%ARG%"
)

if not exist "%TARGET_DIR%" (
    echo [ERROR] Smoke folder does not exist: %TARGET_DIR%
    exit /b 1
)

REM Safety check: refuse to delete anything outside jarvis-smoke- folders
echo "%TARGET_DIR%" | find /I "jarvis-smoke-" >nul
if errorlevel 1 (
    echo [REFUSED] Target path does not look like a disposable jarvis-smoke- folder:
    echo   %TARGET_DIR%
    exit /b 3
)

echo ========================================================================
echo *** WARNING: Do NOT run cleanup until SM-08 is finished. ***
echo.
echo This will PERMANENTLY delete the disposable smoke folder:
echo   %TARGET_DIR%
echo.
echo Top-level contents:
dir /B "%TARGET_DIR%"
echo ========================================================================
set /p "CONFIRM=Type exactly  DELETE %TARGET_ID%  to proceed (anything else cancels): "
if not "%CONFIRM%"=="DELETE %TARGET_ID%" (
    echo [CANCELLED] Confirmation did not match. Nothing was deleted.
    exit /b 4
)

rmdir /s /q "%TARGET_DIR%"
if exist "%TARGET_DIR%" (
    echo [ERROR] Folder could not be completely removed: %TARGET_DIR%
    exit /b 5
)
echo [DONE] Deleted disposable smoke folder: %TARGET_DIR%
endlocal
