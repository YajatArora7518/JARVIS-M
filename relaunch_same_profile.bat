@echo off
setlocal EnableExtensions

REM JARVIS Private Beta - Relaunch SAME Disposable Smoke Profile (SM-07 / SM-08)
REM Usage:
REM   relaunch_same_profile.bat <GUID>
REM   OR

set "ARG=%~1"
if not defined ARG (
    echo [ERROR] Missing GUID or folder path.
    echo Usage: %~nx0 ^<GUID^>
    exit /b 1
)

powershell -NoProfile -Command "if ($env:ARG -cnotmatch '^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$') {exit 1}"
if errorlevel 1 exit /b 1
set "JARVIS_SMOKE_ID=%ARG%"
set "JARVIS_SMOKE_ROOT=%TEMP%\jarvis-smoke-%ARG%"
if not exist "%JARVIS_SMOKE_ROOT%\.isolated-rc11" exit /b 1
set "JARVIS_PROFILE_ID=%JARVIS_SMOKE_ID%"
set "JARVIS_PROFILE_DIR=%JARVIS_SMOKE_ROOT%\JARVIS\profiles\%JARVIS_SMOKE_ID%"

if not exist "%JARVIS_PROFILE_DIR%" (
    echo [ERROR] Existing disposable profile NOT found:
    echo   %JARVIS_PROFILE_DIR%
    echo Aborting so you do not accidentally test an empty profile.
    exit /b 1
)

set "JARVIS_REAL_HOME=%HOME%"
set "JARVIS_REAL_USERPROFILE=%USERPROFILE%"
set "JARVIS_REAL_LOCALAPPDATA=%LOCALAPPDATA%"
set "JARVIS_REAL_APPDATA=%APPDATA%"
set "JARVIS_REAL_TEMP=%TEMP%"
set "JARVIS_REAL_TMP=%TMP%"

set "HOME=%JARVIS_SMOKE_ROOT%"
set "USERPROFILE=%JARVIS_SMOKE_ROOT%"
set "LOCALAPPDATA=%JARVIS_SMOKE_ROOT%"
set "APPDATA=%JARVIS_SMOKE_ROOT%"
set "TEMP=%JARVIS_SMOKE_ROOT%"
set "TMP=%JARVIS_SMOKE_ROOT%"
set "PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring"
set "JARVIS_CLOUD_AI=false"

set "TARGET_EXE=%~dp0JarvisPrivate.exe"
if not exist "%TARGET_EXE%" (
    echo [ERROR] JarvisPrivate.exe not found next to this script: %TARGET_EXE%
    exit /b 1
)

echo ========================================================================
echo JARVIS Relaunching EXISTING Disposable Smoke Profile (Cloud AI OFF)
echo   EXE        : %TARGET_EXE%
echo   Profile ID : %JARVIS_PROFILE_ID%
echo   Root       : %JARVIS_SMOKE_ROOT%
echo   Profile dir: %JARVIS_PROFILE_DIR%
echo   Keyring    : keyring.backends.null.Keyring
echo   Cloud AI   : OFF (JARVIS_CLOUD_AI=false)
echo.
echo   *** WARNING: Do NOT run cleanup until SM-08 is finished. ***
echo ========================================================================

powershell -NoProfile -Command "if (Get-Process JarvisPrivate -ErrorAction SilentlyContinue) {exit 1}"
if errorlevel 1 (
    echo Close other JARVIS sessions first. Test refused.
    exit /b 1
)
for /f "usebackq delims=" %%G in (`powershell -NoProfile -Command "[guid]::NewGuid().ToString()"`) do set "JARVIS_RC_PROBE=%%G"
if not defined JARVIS_RC_PROBE exit /b 1
start "" /d "%~dp0" "%TARGET_EXE%" --rc-smoke
powershell -NoProfile -Command "1..60 | ForEach-Object { if (Test-Path -LiteralPath (Join-Path $env:JARVIS_SMOKE_ROOT ('ready-'+$env:JARVIS_RC_PROBE))) {exit 0}; Start-Sleep -Milliseconds 250 }; exit 1"
if errorlevel 1 exit /b 1
echo ISOLATED: no external profile data found
endlocal
