# J.A.R.V.I.S Private Beta (`jarvis-0.12.3-rc.14`)

Local-first Windows 11 desktop AI assistant built with Python 3.14, PyQt6, `faster-whisper`, Ollama (`gemma3:4b`, `llama3.1:8b`, `qwen2.5:7b`), and Gemini **Charon** reply audio.

> **Build Identity Reconciliation:** Active repair work lives on branch `fix/rc7-followup` (`rc.14`, continuing from `rc.13` commits `3324972` and `191af23`, atop `rc.12` `aa22e54`). The frozen pre-repair OneDrive mirror remains untouched at `5bbe2b9`. See [`BUILD_IDENTITY.json`](BUILD_IDENTITY.json) for exact source/binary hashes of the built candidate.

## Architecture & Key Modules
- **Workspace UI (`workspace_ui.py`, `core/orb_widget.py`):** Pure-White Workspace, Golden Reactive Orb, Top Header Bar responsive at `1280x720`–`1920x1080`, Boards & Frame Cards, Web/WhatsApp/Vision Studio, Coding Workspace, Settings → Profile (`name`, `roll_number`, `course_codes`), and Smart Storage preview.
- **Command & Intent Pipeline (`core/command_pipeline.py`, `core/intent_router.py`, `core/multilingual_normalizer.py`):** Deterministic multilingual routing (English, Hindi Devanagari, Hinglish) with unified `trace_id` propagation (`core/trace_context.py`).
- **31 Canonical Tools (`core/register_tools.py`, `core/tool_registry.py`):** App launch/window lifecycle (`actions/open_app.py`, `actions/windows_window_controller.py`), atomic file & note management (`actions/file_controller.py`, `memory/notes_manager.py`), reminders (`core/reminder_scheduler.py`), web/document study (`core/study_documents.py`), and confirmation-gated `shutdown_jarvis`.
- **Voice & Turn-Taking (`core/local_stt.py`, `core/turn_taking.py`, `core/tts_engine.py`):** Offline `faster-whisper` transcription, speech ducking, `< 500 ms` barge-in cancellation, configurable end-of-turn pause (`800–3000 ms`), and **Charon-only** spoken voice output (no robotic fallback).
- **Academic & Mail Intelligence (`core/academic_inbox.py`, `core/academic_documents.py`, `core/mail_announcements.py`):** Bounded PDF/DOCX/XLSX/CSV attachment scanning, structured detail extraction (`dates`, `times`, `rooms`, `seats`, `deadlines`, `amounts`, `instructions`), saved-profile room/seat lookup, confirmation-gated follow-up proposals (`Unconfirmed` until confirmed), and rate-limited/once-only announcement delivery that never speaks over active speech or typing.
- **Data Protection (`core/storage_security.py`, `core/profile_manager.py`, `core/ai_policy.py`):** Atomic write-temp-fsync-replace JSON storage with 10 rolling checksummed backups per file, corruption quarantine + restore dialog, disposable UUID smoke isolation (`core/smoke_isolation.py`), and strict `Local Only` zero-cloud enforcement.

## Documentation & Release Guides
- [Limits & Privacy Boundary](docs/LIMITS.md) — Supported features, deliberately unsupported features, internet/Google boundaries, Windows 11 Store Notepad note, and unproven live gates.
- [Friend Setup & Testing Guide](FRIEND_SETUP_GUIDE.md) — Installer vs source setup, Ollama setup, and isolated disposable smoke launchers.
- [Clean Snapshot Recipe](docs/CLEAN_SNAPSHOT.md) — Reproducible script for exporting a history-free, PII-free snapshot.

