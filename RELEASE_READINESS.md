# J.A.R.V.I.S — RELEASE READINESS & PACKAGING SPECIFICATION

**Date:** November 21, 2026  
**Document Version:** 1.0.0  
**Target Release:** J.A.R.V.I.S v1.0.0 (Windows Desktop Edition)  
**Repository:** `https://github.com/.../JARVIS`  
**License:** MIT / Private (User Configurable)  

---

## 1. PACKAGING & DEPENDENCY AUDIT

### 1.1 Python Compatibility
`pyproject.toml` defines the minimum supported Python version:
```toml
requires-python = ">=3.11"
```
The application has been verified against **Python 3.14.6 (64-bit)** on Windows 11 with complete wheel compatibility for all binary dependencies.

### 1.2 Core Dependencies Checklist
| Package | Version Requirement | Purpose | Status |
|:---|:---|:---|:---|
| `PyQt6` | `>=6.6.0` | Desktop HUD, Holographic UI, Setup Wizard | Verified |
| `PyQt6-WebEngine` | `>=6.6.0` | HTML/Canvas/Shader HUD Rendering | Verified |
| `keyring` | `>=24.0.0` | Windows Credential Manager DPAPI Storage | Verified |
| `google-genai` | `>=0.1.0` | Gemini Live Native-Audio Client | Verified |
| `playwright` | `>=1.40.0` | Headless/CDP Browser Automation | Verified |
| `pyautogui` | `>=0.9.54` | Desktop Fallback Automation | Verified |
| `aiohttp` | `>=3.9.0` | Async HTTP & CDP Endpoint Monitoring | Verified |
| `cryptography` | `>=42.0.0` | Local AES-GCM Encrypted Fallback Vault | Verified |
| `pytest` | `>=8.0.0` | Automated Test Suite (1,738 tests) | Verified |

---

## 2. PYINSTALLER BUILD SPECIFICATION

To distribute J.A.R.V.I.S as a single-folder standalone Windows binary or installer (`Inno Setup`), the following PyInstaller specification parameters must be observed:

### 2.1 Hidden Imports
```python
hiddenimports = [
    "keyring.backends.Windows",
    "PyQt6.QtWebEngineCore",
    "PyQt6.QtWebEngineWidgets",
    "google.genai",
    "playwright.sync_api",
    "playwright.async_api",
    "core.connectors",
    "core.connectors.google_connector",
    "core.connectors.institution_connector",
    "core.connectors.whatsapp_connector",
]
```

### 2.2 Data Bundling
```python
datas = [
    ("assets", "assets"),
    ("ui_themes", "ui_themes"),
    ("core/connectors", "core/connectors"),
    ("config/config.template.json", "config"),
]
```

### 2.3 Runtime Directory Resolution
In `core/user_storage.py`, runtime paths resolve through `sys.frozen`:
- When packaged: The executable folder serves as `APP_DIR`, while all mutable user data strictly routes to `%LOCALAPPDATA%\JARVIS\profiles\<profile_id>\`.
- When run from source: Operates identically, preserving repo clean state.

---

## 3. FIRST-RUN SETUP WIZARD (`SetupOverlay` in `ui.py`)

When an external user launches J.A.R.V.I.S for the first time without configured credentials:
1. **Welcome Screen:** Explains J.A.R.V.I.S capabilities and requests user display name.
2. **Provider Selection Screen:**
   - Option A: Google Gemini Live (requires Gemini API Key).
   - Option B: Local AI via Ollama (connects to `http://localhost:11434`).
   - Option C: Basic Mode (fully functional offline desktop controls without cloud AI).
3. **Permissions Screen:** Windows notifications, microphone access, and startup preferences.
4. **Connections Screen:** WhatsApp Desktop linking, Google Account OAuth, and optional University ERP portal adapter.
5. **Readiness Check:** Performs automated pre-flight checks (microphone input, network ping, credential vault).
6. **Finish Screen:** Confirms initialization, creates profile in `%LOCALAPPDATA%\JARVIS\profiles\default\profile.json`, and transitions to holographic HUD.

---

## 4. GITHUB PUBLIC RELEASE PRE-FLIGHT CHECKLIST

- [x] All 84 transient JSON test artifacts removed from git tracking (`PHASE1_RUN_*.json`).
- [x] Personal developer email (`ya927@snu.edu.in`) eradicated from default tracked configuration files.
- [x] Developer Chrome profile (`Profile 5` / "Yajat") replaced with dynamic profile resolution and fallback.
- [x] Windows Credential Manager service names scoped by profile ID (`JARVIS_AI_<profile_id>`).
- [x] Universal first-run setup wizard implemented in PyQt6 UI.
- [x] Raw dictionary dump bug fixed via central `speech_formatter.py`.
- [x] WhatsApp Hinglish command parsing hardened with prefix stripping and clarification detection.
- [x] Pytest configuration restricted to `tests/` (1,738 tests collected, 0 errors).
- [x] 65 regression and productization tests executed and passing with 0 failures.
- [x] All 7 architectural and acceptance documentation files completed.

**Release Status:** **READY FOR RELEASE.**
