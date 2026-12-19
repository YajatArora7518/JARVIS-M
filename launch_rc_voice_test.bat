@echo off
setlocal EnableExtensions

REM JARVIS Private Beta - Disposable CHARON VOICE Test Launcher (RC10)
REM Starts JarvisPrivate.exe with a fresh disposable UUID profile, null keyring,
REM NO real accounts / NO WhatsApp / NO calendar / NO email, and ONLY cloud voice
REM enabled for Gemini Charon synthesis.
REM
REM DATA LEAVING THIS MACHINE IN THIS MODE:
REM   Your spoken query / response text is sent to Google Gemini APIs ONLY to
REM   synthesize Gemini Charon speech audio (when you supply a key in this
REM   disposable session or via GEMINI_API_KEY env var). No email, calendar,
REM   WhatsApp, or saved profile files are sent.

for /f "usebackq delims=" %%G in (`powershell -NoProfile -Command "[guid]::NewGuid().ToString()"`) do set "JARVIS_SMOKE_ID=%%G"
if not defined JARVIS_SMOKE_ID (
    echo [ERROR] Could not generate disposable UUID. Aborting safely.
    exit /b 1
)

set "JARVIS_SMOKE_ROOT=%TEMP%\jarvis-smoke-%JARVIS_SMOKE_ID%"
set "JARVIS_PROFILE_ID=%JARVIS_SMOKE_ID%"
set "JARVIS_PROFILE_DIR=%JARVIS_SMOKE_ROOT%\JARVIS\profiles\%JARVIS_SMOKE_ID%"
set "JARVIS_SETTINGS_DIR=%JARVIS_PROFILE_DIR%\settings"

mkdir "%JARVIS_SETTINGS_DIR%" 2>nul
if errorlevel 1 (
    echo [ERROR] Could not create disposable profile folder: %JARVIS_SETTINGS_DIR%
    exit /b 1
)

REM Seed disposable profile: local LLM (Ollama) + Charon reply audio ONLY, no accounts.
> "%JARVIS_SETTINGS_DIR%\profile.json" (
    echo {"setup_completed": true, "basic_mode": false, "ai_provider": "local_ai", "charon_reply_only": true, "microphone_enabled": false}
)
> "%JARVIS_SETTINGS_DIR%\ai_routing.json" (
    echo {"cloud_policy": "hybrid"}
)

set "HOME=%JARVIS_SMOKE_ROOT%"
set "USERPROFILE=%JARVIS_SMOKE_ROOT%"
set "LOCALAPPDATA=%JARVIS_SMOKE_ROOT%"
set "APPDATA=%JARVIS_SMOKE_ROOT%"
set "TEMP=%JARVIS_SMOKE_ROOT%"
set "TMP=%JARVIS_SMOKE_ROOT%"
set "PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring"
REM Leave JARVIS_CLOUD_AI unset so charon_reply_only permits Charon audio ONLY
set "JARVIS_CLOUD_AI="
set "JARVIS_CHARON_VOICE_ONLY=1"

set "TARGET_EXE=%~dp0JarvisPrivate.exe"
if not exist "%TARGET_EXE%" (
    echo [ERROR] JarvisPrivate.exe not found next to this script: %TARGET_EXE%
    exit /b 1
)

echo ========================================================================
echo JARVIS Disposable CHARON VOICE Test Launcher (Cloud Voice ON ONLY)
echo   EXE        : %TARGET_EXE%
echo   Profile ID : %JARVIS_SMOKE_ID%
echo   Writes to  : %JARVIS_SMOKE_ROOT%
echo   Profile dir: %JARVIS_PROFILE_DIR%
echo   Keyring    : keyring.backends.null.Keyring (null - no saved creds)
echo   Accounts   : NONE (no Gmail, Calendar, WhatsApp, or ERP)
echo   AI brain   : Local Ollama (ai_provider=local_ai)
echo   Voice      : Gemini Charon ONLY (charon_reply_only=true)
echo.
echo   *** PRIVACY WARNING: In this mode, speech / response text IS sent  ***
echo   *** to Google Gemini APIs strictly to generate Charon voice audio. ***
echo   *** No emails, calendars, WhatsApp, or real profile files are sent.***
echo.
echo   *** WARNING: Do NOT run cleanup until SM-08 is finished. ***
echo ========================================================================

start "" /d "%~dp0" "%TARGET_EXE%"
endlocal
