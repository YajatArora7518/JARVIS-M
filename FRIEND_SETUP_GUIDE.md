# J.A.R.V.I.S — Friend Install & Exploration Guide (`jarvis-0.12.3-rc.10`)

> **Status:** Candidate build only (`jarvis-0.12.3-rc.10`). Automated/simulated checks passed (`2,374 passed, 0 failed, 0 errors`), and the 30-min active soak + 10-min goodbye-phrase test passed in headless mode. **Real Windows clean-install testing, owner smoke checks (`SM-01`–`SM-08`), and live Charon voice checks (`VT-01`–`VT-07`) are still NOT RUN.**

---

## Option 1 — Easiest: Windows Installer (No Python Needed)

1. Download **`JARVIS-0.12.3-rc.10-Setup.exe`** (`393.69 MB`) from the **GitHub Release** attached to tag `jarvis-0.12.3-rc.10`:
   - Expected SHA-256: `7979345bfd65bf1bf1006eea12deb0a911ef7bc00a8928d3214d472c168966f7`
   - Installed `JarvisPrivate.exe` SHA-256: `74173851fd48de0354b1259a5fdae5a8d63fe1f35df250e7468b87d6757c6934`
   - *(Note: the installer metadata internally prints version `0.12.2` because it uses the existing `JarvisPrivate.iss` script.)*
2. Verify the download hash (optional, recommended):
   ```powershell
   Get-FileHash -Algorithm SHA256 .\JARVIS-0.12.3-rc.10-Setup.exe
   ```
3. Run `JARVIS-0.12.3-rc.10-Setup.exe`. It installs per-user under:
   `%LOCALAPPDATA%\Programs\JARVIS Private Beta\` (no admin rights required).
4. **Install Ollama** (for local AI brain — required if you don't use cloud AI):
   - Download from [ollama.com](https://ollama.com/download/windows).
   - Pull the model(s) you want (8 GB VRAM recommended for `llama3.1:8b`):
     ```powershell
     ollama pull llama3.1:8b
     # Optional (used by tri-model Auto routing):
     ollama pull gemma3:4b
     ollama pull qwen2.5:7b
     ```
5. **Optional — Enable Charon Voice (Cloud TTS only):**
   - Gemini **Charon** is the **only** spoken voice in `rc.10` (all local fallback voices like SAPI, `pyttsx3`, OmniVoice, Vexyl Indic, and Anika were removed).
   - If you do **not** configure a Gemini API key or if **Local Only** mode is ON, JARVIS still works fully and shows replies as text with `"Voice unavailable — reply shown as text (no fallback voice)"`.
   - To hear Charon, create your own key at Google AI Studio and either enter it inside **Connections → Set Gemini key** or set `GEMINI_API_KEY` in your terminal session before launching.
   - *Privacy note:* when Charon voice is enabled, your speech / response text is sent to Google Gemini APIs strictly to generate Charon audio.
6. Launch **JARVIS Private Beta** from the Start Menu.

---

## Option 2 — Run From Source (Developers)

Requires **Windows 11**, **Python 3.10+ (tested on 3.14.6)**, and **Ollama**.

```powershell
git clone https://github.com/YajatArora7518/JARVIS-M.git
cd JARVIS-M
git checkout jarvis-0.12.3-rc.10

py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Optional: Playwright Chromium (for browser automation features)
playwright install chromium

# Start Ollama & pull local model(s)
ollama pull llama3.1:8b

# Run JARVIS
py main.py
```

*(Note: `requirements.txt` still lists `pyttsx3` as a legacy unused package from before `rc.10` removed it; it is never called at runtime.)*

---

## Safe Testing Mode (No Personal Data Saved to Real AppData)

If you want to try the app with a disposable profile:
- `launch_rc_test.bat` — creates a fresh disposable UUID profile under `%TEMP%\jarvis-smoke-<GUID>` with **Local Only / Cloud AI OFF** and null keyring.
- `launch_rc_voice_test.bat` — same disposable profile, with **Charon cloud voice ON only** (no email/calendar/WhatsApp accounts).
- `relaunch_same_profile.bat <GUID>` — restarts the **same** disposable profile so you can test persistence across restarts.
- `cleanup_smoke.bat <GUID>` — safely deletes that temp folder after JARVIS has fully exited (requires typed confirmation).

---

## What You Can Explore vs What Needs Your Own Setup

| Feature | Included out of the box? | Notes |
| --- | --- | --- |
| Pure-White Workspace UI & Golden Orb | **Yes** | Qt change `e0888ff` is **UNVERIFIED** on real GPU rendering — check for flicker/blank panels when resizing Web & Studio. |
| Local AI Chat (Tri-Model Router) | **Needs Ollama + models** | Auto prewarm uses `llama3.1:8b` (~11.6 s cold load, <100 ms warm, `2h` keep-alive). |
| 31 Canonical Tools (Apps, Windows Control, Files, Scripts, Reminders, Search, etc.) | **Yes** | `shutdown_jarvis` is registered as `HIGH` risk and requires confirmation. |
| Speech Recognition (Faster-Whisper, Wake Word, Mic Mute) | **Yes** | Local STT; no cloud needed for mic capture. |
| Spoken Voice Output (Gemini **Charon**) | **Needs your own `GEMINI_API_KEY` + Cloud enabled** | Charon is the only spoken voice. Silent + text notice in Local Only / offline / quota. |
| Gmail / Calendar / Drive / College ERP / Outlook | **No (your own OAuth/setup)** | Zero accounts or tokens are bundled. |
| WhatsApp Desktop Automation | **Needs WhatsApp Desktop signed in locally** | Confirmation-gated; never sends silently. |
| Pre-downloaded LLMs / API Keys | **No** | Not bundled in the repo or installer. |

---

## Important Note Before Sharing This Repo Publicly

This repository currently retains its full 59-commit history (`main`), which includes some owner-specific files/references (`config/daily_planner.json`, `memory/watchlist.json`, `memory/price_alerts.json`, `graphify-out/`, and hardcoded email/roll-number strings in source/tests). **Keep this repository Private and share it only with trusted friends** until a sanitized public-safe snapshot is created.
