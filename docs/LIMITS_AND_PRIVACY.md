# J.A.R.V.I.S Private Beta 0.12.2 — Written Limits, Privacy & Data Flows

## 1. What Works Locally (Zero Internet Required)
- Local AI inference via installed Ollama models (`gemma3:4b`, `llama3.1:8b`, `qwen2.5:7b`)
- Deterministic Windows app opening, window switching/minimize/restore/close, system telemetry (CPU/RAM/disk/battery/processes/audio), and safe file operations
- Notes, profiles, reminders, local storage integrity checks, and rolling 10-backup recovery
- Tool registry validation (`31` canonical tools) with tri-state verification (`VERIFIED_SUCCESS` / `VERIFIED_FAILURE` / `UNKNOWN`) and idempotency keys

## 2. What Needs Internet / External Services
- Google Gemini cloud reasoning (Hybrid mode only)
- Gemini Charon natural TTS voice (**blocked automatically** whenever **Local Only** mode is enabled)
- Web search (`DuckDuckGo` fallback / configured search providers) and webpage fetching
- Gmail, Google Calendar, Google Drive, Google Contacts (authorized OAuth tokens stored via Windows Credential Manager / DPAPI)
- Shiv Nadar University (SNU) PeopleSoft ERP / SAMS attendance (requires your interactive SSO/MFA session in Chrome)
- WhatsApp Desktop / Discord automation (requires signed-in desktop apps and explicit confirmation for consequential sends/calls)

## 3. What Is Deliberately Unsupported / Retired
These legacy names are retired from `ToolRegistry` and return explicit `Unregistered tool` errors instead of fake success or silent redirects:
- Carrier phone calling (`make_call`), phone call log (`read_call_log`), carrier SMS (`send_sms`, `read_sms`)
- Telegram automation (`telegram`)
- Dedicated weather tool (`weather_report`), flight booking finder (`flight_finder`), game updater (`game_updater`)
- Standalone mobile ADB gateway (`mobile_gateway` — only optional read-only telemetry feed in `unified_connection_status` if `adb` is present)
- 3D model viewer (`model_3d`)

## 4. What Data Is Sent Outside When Local Only Is OFF vs ON
- **When `Local Only` is ON:** Zero outbound speech, text, screen content, or file data leaves the machine — including Gemini Charon voice synthesis.
- **When `Hybrid` is ON:** Only the explicit prompt/reply text needed for Gemini inference or Charon TTS, or user-approved screen captures for Vision analysis, are sent to Google APIs. Every capture and cloud access/block decision is logged in sanitized form (no raw images, transcripts, tokens, or passwords) under `<profile>/events/privacy_audit.jsonl`.
- **Sensitive Window Protection:** Windows matching passwords, passkeys, OTP/2FA, credential prompts, password managers (`KeePass`, `1Password`, `Bitwarden`), incognito/private browsing, Tor, banking, netbanking, UPI, payment/checkout, and CVV titles are blocked from capture automatically.

## 5. Pending Human / Hardware / Long-Run Verification
Automated regression tests cover code contracts and mocked external adapters, **not** physical reality. Before declaring full production acceptance:
- Physical microphone wake-word (quiet room, noise, 2 m), English/Hindi/Hinglish recognition accuracy, audible Charon speaker/headphone playback, and `"Jarvis ruk"` interruption
- Live WhatsApp Desktop send & consenting-peer voice/video call state tests
- Live interactive Paint screen-vision capture test
- SNU PeopleSoft SSO verification (including resolving `MED1001` vs `MFD1001`, section assignments, and Tuesday practical room)
- Uninterrupted 2-hour active soak + 8-hour idle soak on the frozen release binary
- Clean Windows 11 machine/VM install test and 2–3 friend usability checks
