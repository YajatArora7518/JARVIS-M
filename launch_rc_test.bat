@echo off
setlocal EnableExtensions

REM JARVIS Private Beta - Disposable Smoke-Test Launcher (RC10, Cloud AI OFF)
REM Starts JarvisPrivate.exe with a fresh disposable UUID profile, null keyring,
REM cloud AI disabled, and NO access to your real Windows AppData/profile/accounts.

for /f "usebackq delims=" %%G in (`powershell -NoProfile -Command "[guid]::NewGuid().ToString()"`) do set "JARVIS_SMOKE_ID=%%G"
if not defined JARVIS_SMOKE_ID (
    echo [ERROR] Could not generate disposable UUID. Aborting safely.
    exit /b 1
)

set "JARVIS_SMOKE_ROOT=%TEMP%\jarvis-smoke-%JARVIS_SMOKE_ID%"
set "JARVIS_PROFILE_ID=%JARVIS_SMOKE_ID%"
set "JARVIS_PROFILE_DIR=%JARVIS_SMOKE_ROOT%\JARVIS\profiles\%JARVIS_SMOKE_ID%"

mkdir "%JARVIS_PROFILE_DIR%" 2>nul
if errorlevel 1 (
    echo [ERROR] Could not create disposable profile folder: %JARVIS_PROFILE_DIR%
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
echo JARVIS Disposable Smoke-Test Launcher (Cloud AI OFF - Local Only)
echo   EXE        : %TARGET_EXE%
echo   Profile ID : %JARVIS_SMOKE_ID%
echo   Writes to  : %JARVIS_SMOKE_ROOT%
echo   Profile dir: %JARVIS_PROFILE_DIR%
echo   Keyring    : keyring.backends.null.Keyring (null - no saved creds)
echo   Cloud AI   : OFF (JARVIS_CLOUD_AI=false; Charon voice will be silent)
echo.
echo   *** WARNING: Do NOT run cleanup until SM-08 is finished. ***
echo   For SM-07 restart with the SAME profile, run:
echo     relaunch_same_profile.bat %JARVIS_SMOKE_ID%
echo ========================================================================

start "" /d "%~dp0" "%TARGET_EXE%"
endlocal
