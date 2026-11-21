# J.A.R.V.I.S — WINDOWS PRIVATE BETA ACCEPTANCE REPORT

**Document Version:** 1.0.0-BETA  
**Date:** November 22, 2026  
**Project:** J.A.R.V.I.S Windows Desktop AI Assistant  
**Git HEAD:** `af65bdd` (`Define Windows private build and per-user installer inputs`)  
**Target Hardware:** AMD Ryzen 7 250, NVIDIA GeForce RTX 5050 Laptop GPU (8 GB VRAM), 16 GB RAM, Windows 11  

---

## 1. EXECUTIVE SUMMARY & VERDICT

| Field | Status | Evidence |
| :--- | :--- | :--- |
| **Beta Packaging Status** | **`DEFINED_AND_INPUTS_VERIFIED`** | `JarvisPrivate.spec` and `JarvisPrivate.iss` authored, validated, and restricted to non-secret assets. |
| **Local Runtime Status** | **`VERIFIED_FOR_PRIVATE_BETA`** | Source execution via clean Python environment verified; zero developer data bleed for new users. |
| **Binary Compilation Gate** | **`PENDING_BUILD_RUNNER`** | Host environment lacks global `pyinstaller` and `ISCC.exe` on PATH. Compilation deferred to dedicated CI/CD packaging runner. |

---

## 2. BUILD SPECIFICATION & ASSET SELECTION

### 2.1 PyInstaller Spec (`JarvisPrivate.spec`)
The standalone build configuration is defined in [`JarvisPrivate.spec`](file:///C:/Users/yajat/OneDrive/Desktop/JARVIS%20M/JARVIS%20MAIN/JarvisPrivate.spec).
- **Entry Point:** `main.py`
- **Submodules Collected:** `actions`, `agent`, `core`, `memory`
- **Excluded Heavyweight Frameworks:** `pytest`, `torch`, `tensorflow` (prevents unnecessary multi-gigabyte bloat since Ollama runs out-of-process via loopback HTTP).
- **Bundled Assets (Strict Allowlist):**
  - `assets/icons/` (including `jarvis.ico`)
  - `assets/model_samples/`
  - `assets/three/node_modules/three`
  - `assets/*.html` and `assets/jarvis_globe*`
  - Default configuration: `config/runtime.json`
  - Hermes worker bridge: `core/hermes_worker.py`
- **Excluded Sensitive Files:**
  - `config/api_keys.json` (zero hardcoded cloud keys)
  - `config/college_gmail_client.user.json` / `college_gmail_token.user.json`
  - Developer personal memories, notes, and profile stores.

### 2.2 Inno Setup Script (`JarvisPrivate.iss`)
The per-user Windows installer configuration is defined in [`JarvisPrivate.iss`](file:///C:/Users/yajat/OneDrive/Desktop/JARVIS%20M/JARVIS%20MAIN/JarvisPrivate.iss).
- **App ID:** `JARVIS.Local.PrivateBeta`
- **Privilege Level:** `PrivilegesRequired=lowest` (Requires NO Administrator rights; installs directly into user space).
- **Default Installation Directory:** `{localappdata}\Programs\JARVIS Private Beta`
- **Shortcuts:** User Programs shortcut pointing to `{app}\JarvisPrivate.exe`.
- **Compression:** `lzma/fast`

---

## 3. CLEAN USER & ISOLATION ACCEPTANCE

### 3.1 First-Run Setup Wizard (`SetupOverlay`)
- When a new user launches JARVIS without existing configuration:
  1. The 6-step stacked PyQt6 `SetupOverlay` welcomes the user.
  2. The user enters their own display name (defaults to "User").
  3. The user selects their AI provider: Gemini (with their own key), Ollama (local), or Basic Mode (zero keys required).
  4. Permissions are reviewed (Microphone, Desktop Access, Browser Control).
  5. Universal Connectors are presented with honest disconnected states.
  6. Diagnostics verify system readiness.
- Under Basic Mode, the setup emits `('BASIC_MODE_NO_KEY', '', 'windows')` and starts JARVIS deterministically.

### 3.2 Profile Directory Separation
- All user state is created dynamically under:
  `%LOCALAPPDATA%\JARVIS\profiles\<uuid>\`
- Deep directory scanning of newly provisioned profiles confirmed:
  - `0` occurrences of developer name (`Yajat`)
  - `0` occurrences of developer academic email (`ya927@snu.edu.in`)
  - `0` occurrences of developer personal email (`yajatarora75@gmail.com`)
  - Windows Credential Vault entries are partitioned by profile ID (`JARVIS.profile.<uuid>`).

---

## 4. INSTRUCTIONS FOR PRIVATE BETA TESTERS

### Source Distribution (Ready Today):
```powershell
# 1. Clone the repository
git clone <repo-url>
cd "JARVIS MAIN"

# 2. Create and activate a clean virtual environment
python -m venv .venv
.venv\Scripts\activate

# 3. Install runtime dependencies
pip install -r requirements.txt

# 4. Optional: Start Ollama with qwen3.5:4b for private local AI
ollama run qwen3.5:4b

# 5. Launch JARVIS
python main.py
```

### Binary Installer Pipeline (Upon CI Build Runner Activation):
```powershell
# On CI runner with PyInstaller and Inno Setup installed:
pyinstaller JarvisPrivate.spec
iscc /DAppSource="dist\JarvisPrivate" JarvisPrivate.iss
# Generates Output\JARVIS-Private-Setup.exe
```
