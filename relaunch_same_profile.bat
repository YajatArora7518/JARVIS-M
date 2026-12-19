@echo off
setlocal EnableExtensions

REM JARVIS Private Beta - Relaunch SAME Disposable Smoke Profile (SM-07 / SM-08)
REM Usage:
REM   relaunch_same_profile.bat <GUID>
REM   OR
REM   relaunch_same_profile.bat "%TEMP%\jarvis-smoke-<GUID>"

set "ARG=%~1"
if not defined ARG (
    echo [ERROR] Missing GUID or folder path.
    echo Usage: %~nx0 ^<GUID^>
    exit /b 1
)

if exist "%ARG%\JARVIS\profiles\" (
    set "JARVIS_SMOKE_ROOT=%ARG%"
    for %%I in ("%ARG%") do set "LEAF=%%~nxI"
    set "JARVIS_SMOKE_ID=%LEAF:jarvis-smoke-=%"
) else (
    set "JARVIS_SMOKE_ID=%ARG%"
    set "JARVIS_SMOKE_ROOT=%TEMP%\jarvis-smoke-%ARG%"
)

set "JARVIS_PROFILE_ID=%JARVIS_SMOKE_ID%"
set "JARVIS_PROFILE_DIR=%JARVIS_SMOKE_ROOT%\JARVIS\profiles\%JARVIS_SMOKE_ID%"

if not exist "%JARVIS_PROFILE_DIR%" (
    echo [ERROR] Existing disposable profile NOT found:
    echo   %JARVIS_PROFILE_DIR%
    echo Aborting so you do not accidentally test an empty profile.
    exit /b 1
)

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

start "" /d "%~dp0" "%TARGET_EXE%"
endlocal
