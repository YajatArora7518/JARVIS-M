# J.A.R.V.I.S — WINDOWS PRIVATE BETA ACCEPTANCE REPORT

**Document Version:** 2.0.0-BETA  
**Date:** November 22, 2026  
**Project:** J.A.R.V.I.S Windows Desktop AI Assistant  
**Git HEAD:** `7e32201` (`feat(hermes): add system/disk observation options and speech formatting to task plan results`)  
**Target Hardware:** AMD Ryzen 7 250, NVIDIA GeForce RTX 5050 Laptop GPU (8 GB VRAM), 16 GB RAM, Windows 11  

---

## 1. EXECUTIVE SUMMARY & VERDICT

| Field | Status | Evidence |
| :--- | :--- | :--- |
| **Beta Packaging Status** | **`COMPILED_AND_VERIFIED`** | Standalone binary and Inno Setup installer compiled without errors. |
| **Standalone Executable** | **`VERIFIED`** | [`dist\JarvisPrivate\JarvisPrivate.exe`](file:///C:/Users/yajat/OneDrive/Desktop/JARVIS%20M/JARVIS%20MAIN/dist/JarvisPrivate/JarvisPrivate.exe) (33.3 MB), launch tested successfully. |
| **Setup Installer Package** | **`VERIFIED`** | [`Output\JARVIS-Private-Setup.exe`](file:///C:/Users/yajat/OneDrive/Desktop/JARVIS%20M/JARVIS%20MAIN/Output/JARVIS-Private-Setup.exe) (433 MB), silent install and launch verified. |
| **Local Runtime Status** | **`VERIFIED_FOR_PRIVATE_BETA`** | Clean execution verified; zero developer data bleed for new users. |

---

## 2. BUILD SPECIFICATION & COMPILATION RESULTS

### 2.1 PyInstaller Compilation (`JarvisPrivate.spec`)
- **Command:** `pyinstaller JarvisPrivate.spec --noconfirm`
- **Output:** `dist\JarvisPrivate\`
- **Executable File:** `dist\JarvisPrivate\JarvisPrivate.exe` (33,349,057 bytes)
- **Live Process Verification:**
  - Launched in offscreen mode (`QT_QPA_PLATFORM=offscreen`).
  - Monitored process status: `JarvisPrivate.exe process started successfully: True`.
- **Security & Privacy Audit:**
  - Automated file traversal confirmed **0 occurrences of developer credentials, personal API keys, or private notes** in the packaged directory.

### 2.2 Inno Setup Installer Compilation (`JarvisPrivate.iss`)
- **Compiler:** Inno Setup 6.7.3 Command-Line Compiler (`ISCC.exe`)
- **Command:** `ISCC.exe /DAppSource="dist\JarvisPrivate" JarvisPrivate.iss`
- **Output:** `Output\JARVIS-Private-Setup.exe` (433,253,080 bytes)
- **Privilege Level:** `PrivilegesRequired=lowest` (Requires NO Administrator rights; installs directly into user space `{localappdata}\Programs\JARVIS Private Beta`).
- **Live Silent Installation Test:**
  - Unpacked silently via `/VERYSILENT /SUPPRESSMSGBOXES /DIR="{temp}\JarvisTestInstall"`
  - Verified installed executable: `Installed executable exists: True`
  - Verified installed application launch: `Installed application launched successfully: True`
  - Cleanly removed temporary test installation directory after verification.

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

### One-Click Installer (Recommended):
1. Run [`Output\JARVIS-Private-Setup.exe`](file:///C:/Users/yajat/OneDrive/Desktop/JARVIS%20M/JARVIS%20MAIN/Output/JARVIS-Private-Setup.exe).
2. The installer installs into `%LOCALAPPDATA%\Programs\JARVIS Private Beta\` without requiring administrator privileges.
3. Launch `JARVIS Private Beta` from the Start Menu.

### Portable Binary Folder:
1. Copy `dist\JarvisPrivate` to any target Windows 11 machine.
2. Launch `JarvisPrivate.exe`.
3. Complete the 6-step First-Run Setup Wizard.
