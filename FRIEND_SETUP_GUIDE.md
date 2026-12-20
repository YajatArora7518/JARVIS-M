# J.A.R.V.I.S — Friend Install & Exploration Guide (`jarvis-0.12.3-rc.12`)

> **Status:** Candidate build only (`jarvis-0.12.3-rc.12`). Built with Inno Setup / PyInstaller and verified with isolated regression suites, packaged PII scan (`0` hits), and isolated UI smoke (`launch_rc_test.bat`). **Clean-VM Windows Sandbox install (`WindowsSandbox` unavailable on host), owner smoke checks (`SM-01`–`SM-08`), live Charon voice checks (`VT-01`–`VT-07`), and live Google/PeopleSoft/WhatsApp account tests remain `NOT RUN`.**

See [Limits & Privacy Boundary](docs/LIMITS.md) before testing for exact feature support and data rules.

---

## Option 1 — Easiest: Windows Installer (No Python Needed)

1. Download **`JARVIS-Private-Setup.exe`** (`jarvis-0.12.3-rc.12`) and verify its SHA-256 against the `BUILD_IDENTITY.json` release manifest:
   ```powershell
   Get-FileHash -Algorithm SHA256 .\JARVIS-Private-Setup.exe
   ```
2. Run `JARVIS-Private-Setup.exe`. It installs per-user under `%LOCALAPPDATA%\Programs\JARVIS Private Beta\` (no admin rights required).
3. **Install Ollama** for local AI:
   - Download from [ollama.com](https://ollama.com/download/windows).
   - Pull the local models (`8 GB` VRAM recommended):
     ```powershell
     ollama pull llama3.1:8b
     ollama pull gemma3:4b
     ollama pull qwen2.5:7b
     ```
4. **Optional — Enable Charon Voice (Cloud TTS only):**
   - Gemini **Charon** is the **only** spoken voice. If `Local Only` is ON or `GEMINI_API_KEY` is unset, replies show cleanly in text with `"Voice unavailable — reply shown as text"`.
5. **Configure Profile Lookup (Optional):**
   - Open **Settings → Profile (Student & Lookup)** and enter your own name, roll number, and comma-separated course codes (`atomic_write_json` saves locally under `%LOCALAPPDATA%\JARVIS\profiles\<id>\settings\profile.json`).

---

## Option 2 — Run From Source (Windows 11, Python 3.10–3.14, Ollama)

```powershell
git clone https://github.com/<owner>/JARVIS-M.git
cd JARVIS-M
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Optional: playwright install chromium
ollama pull llama3.1:8b
py main.py
```

---

## Safe Disposable Testing Scripts
- `launch_rc_test.bat` — launches in a disposable `%TEMP%\jarvis-smoke-<GUID>` profile with **Local Only / Cloud AI OFF** and null keyring.
- `launch_rc_voice_test.bat` — launches in a disposable profile with **Charon cloud voice ON only**.
- `relaunch_same_profile.bat <GUID>` — restarts the **same** disposable profile to check chat/reminder persistence.
- `cleanup_smoke.bat <GUID>` — removes that disposable folder after `JarvisPrivate.exe` exits and typed confirmation matches.
