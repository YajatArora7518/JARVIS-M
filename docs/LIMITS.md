# J.A.R.V.I.S — Capabilities, Limits & Data Boundary (`jarvis-0.12.3-rc.14`)

This page documents what J.A.R.V.I.S supports, what is deliberately unsupported, what requires internet, what is sent to Google APIs when enabled, and known OS-specific behaviors. Every claim matches verified entries in `STATUS_REGISTRY.csv`.

## 1. What Works Locally (Offline / Zero-Cloud Safe)
- **Pure-White Workspace & Golden Orb:** Multi-pane desktop workspace, Boards, Frames, Settings → Profile (`name`, `roll_number`, `course_codes`), Smart Storage preview, and backup restore dialog.
- **Tri-Model Local AI Routing:** `gemma3:4b`, `llama3.1:8b`, and `qwen2.5:7b` via loopback Ollama (`127.0.0.1:11434`). First-time cold load of `llama3.1:8b` takes ~11.6 s (warm requests < 3 s; 2-hour keep-alive).
- **Local Speech Recognition:** `faster-whisper` (`small`, CUDA `float16` / CPU `int8`), wake-word gating, ducking on speech onset, configurable end-of-turn silence (`800–3000 ms`), and barge-in cancellation (`< 500 ms` queue clear).
- **Windows Desktop & File Control (`31` Canonical Tools):** Launch/focus/minimize/maximize/close apps (strict target identity check; invented names return honest `TARGET_NOT_FOUND`), safe file operations (Recycle Bin deletion, atomic JSON writes with 10 rolling backups), reminders, notes, PDF/DOCX/XLSX document analysis, and full mail/attachment field extraction (`dates`, `times`, `rooms`, `seats`, `deadlines`, `amounts`, `instructions`).
- **Safety Gates:** `shutdown_jarvis` is HIGH-risk and confirmation-gated (casual `"goodbye"` / `"bye"` never exits the app); consecutive-action idempotency and duplicate suppression prevent double reminders/messages; unconfirmed mail follow-ups remain `Unconfirmed`.

## 2. Unsupported Features & Architectural Limits (By Design / P2 Boundaries)
- **Phone Hardware Control (`P3-9-08`):** Placing/answering cellular calls on a mobile phone outside Windows Desktop is **not supported**.
- **Voice Fallbacks (`rc.10`+ Policy):** Windows SAPI (`SpVoice`), `pyttsx3`, Anika, and Vexyl Indic TTS are permanently removed. **Gemini Charon** is the only spoken voice; when Charon cannot run, replies are shown as text with a `"Voice unavailable — reply shown as text"` notice.
- **Automatic Silent Sending (`P3-7-01`, `P3-9-02`):** JARVIS creates Gmail drafts only and requires explicit confirmation before sending WhatsApp messages or placing WhatsApp calls (`"Call <full name>? Yes/No"`).
- **No OS-Level Application Sandbox:** Tool calls validate paths, permissions, and confirmation gates in-process; JARVIS does not wrap child apps in a kernel OS container or Windows Sandbox.
- **No Arbitrary Parallel UI Automation Execution:** Desktop/WhatsApp UI automation steps run serialized under exclusive locks to prevent focus stealing, race conditions, and double sends.
- **No Arbitrary Third-Party STT Plugins:** Local speech recognition uses `faster-whisper` (`Systran/faster-whisper-*`) only; external third-party ASR plugins are not supported.
- **No Concurrent Multi-Agent Driving of Arbitrary Desktop Apps:** Background agents cannot open unrequested UI windows or hijack active foreground desktop applications.
- **No Cloud AI Reasoning in Local-Only Mode:** Enabling `Local Only` raises `CloudAIBlocked`, restricting reasoning to local Ollama (`llama3.1:8b`, `gemma3:4b`, `qwen2.5:7b`) and local `faster-whisper`.
- **Isolated Smoke Real-Profile Model Cache Exception:** Disposable `--rc-smoke` sessions forbid reading or writing real user profile directories (`JARVIS`, `Documents`, `Desktop`, `Downloads`, `.ssh`, `.env`, Chrome `User Data`, arbitrary `.cache/*`). The **sole** permitted read-only exception under `JARVIS_REAL_USERPROFILE` / `JARVIS_REAL_HOME` is validated public `Systran/faster-whisper-*` model weights inside `.cache/huggingface/hub/models--Systran--faster-whisper-*` (symlinks/junctions and path-traversal escapes rejected; `smoke_isolation.guard` blocks all other real-profile paths).

## 6. Clean-Install Verification Procedure (Second Windows Account or Second Laptop)
Because Windows Sandbox (`WindowsSandbox.exe`) is not supported/installed on this laptop (`Home`/disabled feature), clean-install acceptance must be run using ONE of the following:
1. **Second Standard Windows User Account** (on this laptop, with no access to `C:\Users\<primary-user>\*`), OR
2. **A Second Clean Windows 11 Laptop/VM**.

Procedure:
1. Copy `JARVIS-Private-Setup.exe` (`candidate-rc14`) and verify its SHA-256 against `BUILD_IDENTITY.json`.
2. Sign in to the clean Windows account/laptop, install per-user (`%LOCALAPPDATA%\Programs\JARVIS Private Beta\JarvisPrivate.exe`), and confirm `%LOCALAPPDATA%\JARVIS\profiles\default` is freshly created with zero prior emails, contacts, tokens, or student profile data.
3. Run the `OWNER_SMOKE_CARD_RC14.md` checks (`SM-01`..`SM-08`) and record observed timings and outcomes.

## 3. What Requires Internet
- **Gemini Charon Spoken Voice:** Requires `GEMINI_API_KEY` + internet + Hybrid/Cloud mode (`Local Only` blocks all outbound TTS traffic).
- **Live Google Integrations (Gmail, Calendar, Drive, Contacts):** Requires valid OAuth tokens and internet access.
- **Web Search / Webpage Fetching / YouTube:** Requires internet access. Note: automated `--headless=new` Google queries trigger anti-bot verification (`BLOCKED`) and prompt before falling back to an alternate provider; visible non-headless Chrome loads search results normally.

## 4. What Data Goes to Google (When Cloud/Google Features Are Enabled)
- When **Local Only** is ON: **zero bytes** leave the machine (`ai_policy.CloudAIBlocked` blocks Gemini Charon voice and cloud fallback).
- When **Hybrid / Charon Voice** is enabled: the current turn's spoken/assistant text is sent to `generativelanguage.googleapis.com` solely to synthesize Charon audio.
- When **Google OAuth** is connected: read/draft API requests use scoped OAuth tokens stored via Windows DPAPI/Credential Manager (separate per Personal vs College profile).

## 5. Known Windows 11 Behaviors & Open Items
- **Windows 11 Store Notepad Session Restore:** On Windows 11, Store `notepad.exe` restores unsaved tabs from prior user sessions when launched with no arguments. `write_text_in_notepad` preserves existing non-empty tabs by opening a new blank tab (`Ctrl+N`) or isolated new window (`OPEN_NEW_WINDOW`) before inserting text; any pre-existing Store Notepad restored tabs are intentionally left untouched rather than force-closed.
- **Unverified / Pending Live Tests (`rc.12`):** Physical mic + audible Charon (`VT-01`–`VT-07`), live Gmail/Calendar/PeopleSoft/WhatsApp/Discord owner checks, `2h` active / `8h` idle endurance soaks (`10h` wall clock deferred), and clean-VM Windows Sandbox install (`WindowsSandbox` unavailable on host) remain explicitly marked `Not run` / `HUMAN-ONLY`.

