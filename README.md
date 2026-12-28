# JARVIS — Local-First Personal AI Operating Workspace (`v0.13.2`)

<p align="center">
  <img src="assets/icons/jarvis_mark.png" alt="JARVIS Logo" width="84" />
</p>

<p align="center">
  <strong>A fast, local-first Windows desktop AI assistant combining a Pure-White PyQt6 Workspace, Aurora Glass VoiceOS Pill, Technical Intelligence HUD, 31 canonical OS tools, and Gemini Live + Ollama hybrid intelligence.</strong>
</p>

<p align="center">
  <a href="https://github.com/YajatArora7518/JARVIS-M/releases/latest"><img src="https://img.shields.io/badge/Download-Windows%20x64%20Setup-007AFF?style=for-the-badge&logo=windows" alt="Download Windows Setup"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg?style=for-the-badge" alt="License: MIT"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Release-v0.13.2-007AFF" alt="Release: v0.13.2">
  <img src="https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.14-blue" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-informational" alt="Platform: Windows 10/11">
  <img src="https://img.shields.io/badge/AI-Gemini%20Live%20Charon%20%7C%20OpenRouter-10B981" alt="AI Engines">
  <img src="https://img.shields.io/badge/Tests-2%2C621%2B%20Passing-success" alt="Tests Passing">
  <img src="https://img.shields.io/badge/Blind%20Intent-98.0%25%20(490%2F500)-10B981" alt="Blind Intent Accuracy">
  <img src="https://img.shields.io/badge/Cursor-3D%20Mjolnir%20144%20FPS%20%7C%200%20Hz%20Idle-8B5CF6" alt="AI Cursor">
</p>

<p align="center">
  <img src="docs/screenshots/workspace_home.png" alt="JARVIS Pure-White Workspace Home" width="92%" />
</p>

---

[Documentation](docs/README.md) · [Maintenance scripts](scripts/README.md) · [Release checks](evidence/README.md) · [Sharing the source](docs/CLEAN_SNAPSHOT.md)

## Windows desktop installer

For Windows 10 version 1809 or later and Windows 11 x64, download **`JARVIS-Private-Setup.exe`** (`542.11 MB`) directly from [GitHub Releases (`v0.13.2`)](https://github.com/YajatArora7518/JARVIS-M/releases/tag/v0.13.2). The source ZIP is for developers. The installer bundles the Python runtime. Start with typed commands, enable your own microphone, then connect any cloud services you want to use via **Settings → Connections** (stored securely in Windows Credential Manager).

- **Installer SHA-256:** `35B7126787495ED799CDF7B92688D28F9270ABB1C7E1C1416D6E46575F48CF3F`
- **Installed EXE SHA-256:** `AB7CAE7B9977F9740C9947C24BFC8A04CC0CDA0DE72D17DFA7E7D544469477EA`
- **Canonical 3D Mjolnir Cursor SHA-256:** `EB61F47DEC331D02BB65BC08E9105499F718AEC533945691A973F40D7A190220`

[Installation and first launch](docs/WINDOWS.md) · [Build a Windows release](docs/WINDOWS_BUILD.md)

## Table of Contents

- [Visual Showcase](#-visual-showcase)
- [What's New in v0.13.2](#-whats-new-in-v0132)
- [Key Capabilities](#-key-capabilities)
- [System Architecture](#-system-architecture)
- [Repository Structure](#-repository-structure)
- [Installation & Setup](#-installation--setup)
- [Configuration](#-configuration)
- [Usage & Commands](#-usage--commands)
- [API, CLI & Python SDK](#-api-cli--python-sdk)
- [Verification & Testing](#-verification--testing)
- [Security Model & Privacy](#-security-model--privacy)
- [Limitations](#-limitations)
- [Project Vision & Authorship](#-project-vision--authorship)
- [License](#-license)

---

## Visual Showcase

### Pure-White Workspace & Conversational Canvas
> Clean, high-DPI pure-white interface (`#FFFFFF` / `#F7F8FA` / `#007AFF`) with live conversation turns, inline action frames, and quick-action cards.

<p align="center">
  <img src="docs/screenshots/workspace_chat.png" alt="JARVIS Pure-White Chat Workspace" width="88%" />
</p>

### Universal 3D Thor Mjolnir AI Cursor (`46 px` · `127–144 FPS` Active · `0.0 Hz` Idle)
> Photorealistic 3D Thor Mjolnir cursor with opaque striking-corner hotspot (`0.09 px` accuracy), smooth glide, `-13°` strike tilt, minimal circular ripple, clean fade-out, `WDA_EXCLUDEFROMCAPTURE` OCR protection, and **7 customizable cursor designs**.

<p align="center">
  <img src="docs/screenshots/mjolnir_cursor_calc.png" alt="Thor Mjolnir striking Windows Calculator 7" width="24%" />
  <img src="docs/screenshots/mjolnir_cursor_notepad.png" alt="Thor Mjolnir striking Windows 11 Notepad" width="24%" />
  <img src="docs/screenshots/mjolnir_cursor_explorer.png" alt="Thor Mjolnir striking File Explorer" width="24%" />
  <img src="docs/screenshots/mjolnir_cursor_paint.png" alt="Thor Mjolnir striking Paint Canvas" width="24%" />
</p>

<p align="center">
  <img src="docs/screenshots/cursor_all_7_designs.png" alt="All 7 Customizable JARVIS AI Cursor Designs" width="84%" />
</p>

### VoiceOS Aurora Glass Pill (Light & Dark Slate) & Technical Intelligence HUD
> Theme-aware compact floating VoiceOS capsule with live audio waveforms (`core/floating_ui.py`), alongside the event-driven Technical Intelligence HUD featuring an AST-safe pure vector SVG math plotter (`core/technical_hud.py`, `core/visual_intelligence.py`).

<p align="center">
  <img src="docs/screenshots/floating_voice_pill.png" alt="Aurora Glass Light VoiceOS Pill" width="44%" />
  &nbsp;&nbsp;
  <img src="docs/screenshots/pill_dark_slate.png" alt="Dark Slate VoiceOS Pill" width="44%" />
</p>
<p align="center">
  <img src="docs/screenshots/technical_hud.png" alt="Technical Intelligence HUD with Vector SVG Plotter" width="76%" />
</p>

### Actions Studio, Coding Workspace & Pure-White Terminal
> Unified studio for Web/Screen Vision, approval-gated WhatsApp Desktop workflows, SNU portals, and an intelligent Coding Workspace with Git diff, safe pytest runner, and `qwen2.5:7b` assistance.

<p align="center">
  <img src="docs/screenshots/workspace_studio.png" alt="Web, WhatsApp & Screen Studio" width="48%" />
  &nbsp;&nbsp;
  <img src="docs/screenshots/workspace_coding.png" alt="Pure-White Coding Workspace & Terminal" width="48%" />
</p>

### Connected Accounts, AI Outbox & Smart 3-Model Settings
> Strict account isolation with content-bound `OutboxQueue` approval tokens, Thor Mjolnir AI cursor customization, Charon voice controls, and live Ollama/Gemini model routing telemetry.

<p align="center">
  <img src="docs/screenshots/workspace_connections.png" alt="Connected Accounts & AI Outbox" width="48%" />
  &nbsp;&nbsp;
  <img src="docs/screenshots/workspace_settings.png" alt="Settings & Smart 3-Model Routing" width="48%" />
</p>

---

## What's New in `v0.13.2`

- **Pure-White Productivity Workspace (`workspace_ui.py`):** Modernized 4-zone interface with 6 primary navigation items (`Home`, `Chats`, `Actions`, `Activity`, `Connections`, `Settings`), 17 interactive Frame types, Boards, Deep Research, and pure-white terminal.
- **Aurora Glass VoiceOS Pill (`core/floating_ui.py`):** Translucent floating capsule displaying live microphone/TTS waveforms, multi-step progress, and confirmation cards without stealing window focus.
- **Technical Intelligence HUD (`core/technical_hud.py`):** 4-mode overlay (`Normal`, `Technical`, `Study`, `Core`) with async OS telemetry and a deterministic pure-vector SVG math/algorithm visualizer (`core/visual_intelligence.py`).
- **Torch-Free Voice & Vision Stack:** ONNX Silero VAD for `< 500 ms` barge-in detection, `faster-whisper` local STT, PaddleOCR-ONNX primary screen/UI text recognition, and **Gemini Charon** native audio with per-turn English/Hindi/Hinglish matching.
- **31 Canonical Tools (`core/register_tools.py`):** Consolidated from 73 fragmented tools down to 31 high-signal, lazy-loaded tools—dramatically reducing prompt token overhead and tool-selection errors for local models.
- **Hardened Security & Reliability:** Masked API key replacement with pre-save validation, deterministic Silero VAD ONNX & QtWebEngine teardown, single-instance deployment locking, and atomic checksummed JSON storage (`core/storage_security.py`).

---

## Key Capabilities

### Production-Ready Subsystems
- **Bidirectional Voice & Local Speech Fallback:** Full-duplex Gemini Live WebSocket audio (`Charon` voice) with automatic failover to local `faster-whisper` STT + Ollama inference and opt-in Piper TTS.
- **Deterministic Multilingual Intent Router (`core/intent_router.py`):** Instant zero-token routing for English, Hindi (Devanagari), and Hinglish commands before invoking an LLM.
- **Universal Windows App & Window Control (`actions/open_app.py`, `actions/windows_system_controller.py`):** Discovers Win32 executables, Start Menu shortcuts, UWP apps, and web apps; controls volume, brightness, screenshots, processes, and Windows services with post-action OS verification.
- **WhatsApp Desktop & Social Automation (`actions/windows_whatsapp_desktop_executor.py`, `actions/whatsapp.py`):** WebView2/UIA-verified contact lookup, message drafting, and confirmation-gated calling/messaging (never auto-sends without approval).
- **Academic & Mail Intelligence (`actions/college_intelligence.py`, `core/academic_inbox.py`):** Isolated Personal vs. College Google OAuth accounts, bounded PDF/DOCX/PPTX/XLSX scanning, timetable tracking, and attendance provenance tracking.
- **Deep Research & Coding Workspace (`core/research_agent.py`, `core/coding_workspace.py`):** Local-first document indexing with source citations, repository inspection, git diff previews, allowlisted `pytest` execution, and rollback backups.
- **Persistent Standing Agents (`agent/standing_agents.py`):** Configurable background monitors with quiet hours, retry backoff, deduplication, and `OutboxQueue` staging.
- **Developer Platform (`jarvis_api/`):** FastAPI REST server (`/docs`), Python SDK (`JarvisAPI`), CLI (`jarvis`), and MCP server (`jarvis_api/mcp_server.py`).

---

## System Architecture

```mermaid
flowchart TD
    User([User Voice / Text / API]) --> Entry[Workspace UI / Floating Voice Pill / CLI / REST API]

    Entry --> FastRouter[Multilingual Intent Router & Command Pipeline]
    FastRouter -->|Deterministic Match| ToolRegistry[Tool Registry: 31 Canonical Tools]
    FastRouter -->|Reasoning / Conversation| ModelRouter{Smart Model Router}

    ModelRouter -->|Fast / General / Coding| Ollama[Local Ollama: gemma3:4b / llama3.1:8b / qwen2.5:7b]
    ModelRouter -->|Live Voice / Cloud Fallback| Gemini[Google Gemini Live & Flash]

    Ollama --> ToolRegistry
    Gemini --> ToolRegistry

    ToolRegistry --> SecurityGate{4-Tier Security Manager\nLOW / MEDIUM / HIGH / CRITICAL}
    SecurityGate -->|High / External Impact| Outbox[User Confirmation / OutboxQueue]
    SecurityGate -->|Authorized| Executors[Action Executors]

    subgraph Executors [Execution & Verification Layer]
        WinOS[Win32 / System Controller / App Resolver]
        Browser[Playwright & Chrome CDP]
        WhatsApp[WhatsApp Desktop Executor]
        Research[Deep Research & Coding Workspace]
        College[Academic & Calendar Engines]
    end

    Executors --> Verifier[Post-Action State Verification & Receipts Ledger]
    Verifier --> Output[Workspace UI / Technical HUD / Charon Audio]
    Verifier --> Storage[(Atomic Checksummed JSON Storage)]
```

---

## Repository Structure

```text
JARVIS MAIN/
├── main.py                  # Main entrypoint, boot sequence, JarvisLive voice/event loop
├── workspace_ui.py          # Pure-White 4-zone PyQt6 Productivity Workspace
├── connections_ui.py        # Google OAuth & Chrome profile connection manager
├── college_ui.py            # College & Academic Intelligence configuration dialog
├── ui.py                    # Legacy 3D Holographic HUD (retained for compatibility tests)
├── core/                    # Pipeline, intent router, 31-tool registry, security, HUD, voice/VAD, research, coding
├── actions/                 # Windows OS control, app resolver, WhatsApp Desktop, browser, college, web search
├── agent/                   # Standing agents, daily planner, task planner, workflow engine, awareness
├── memory/                  # Adaptive intelligence, notes manager, personal profile, long-term memory
├── jarvis_api/              # FastAPI REST server, Python SDK (JarvisAPI), models, MCP server
├── config/                  # Non-secret configuration templates (runtime.json, search_preferences.json)
├── assets/                  # App SVG icons, Thor cursor, branding marks, HUD templates
├── docs/                    # Architecture notes, LIMITS.md, CLEAN_SNAPSHOT.md, and UI screenshots
├── scripts/                 # Audits, performance, manual checks, acceptance and smoke tests
├── evidence/                # Test fixtures, reference baselines and local run output
├── packaging_hooks/         # Windows packaging helpers
├── tools/                   # Release guard, test runners, and closure fixtures
├── tests/                   # Comprehensive automated pytest regression & acceptance suite
├── examples/                # SDK, REST API, Node.js, and cURL usage examples
├── JarvisPrivate.spec       # PyInstaller build specification
├── JarvisPrivate.iss        # Inno Setup Windows installer script
├── pyproject.toml           # Package metadata, console scripts, and pytest configuration
└── requirements.txt         # Python dependencies
```

---

## Installation & Setup

### Prerequisites
- **OS:** Windows 10 or Windows 11 (64-bit).
- **Python:** `3.11`, `3.12`, or `3.14` (recommended: `3.14`).
- **Audio Hardware:** Working microphone and speaker/headset for voice mode.
- **Optional Local AI:** [Ollama](https://ollama.com/) (`gemma3:4b`, `llama3.1:8b`, `qwen2.5:7b`).
- **Optional Cloud Voice/LLM:** Google Gemini API key from [Google AI Studio](https://aistudio.google.com/).

### 1. Clone the Repository
```bash
git clone https://github.com/YajatArora7518/JARVIS-M.git
cd JARVIS-M
```

### 2. Create a Virtual Environment & Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
playwright install chromium
```

### 3. Configure Keys & Local Environment
```powershell
copy .env.example .env
copy config\api_keys.example.json config\api_keys.json
```
Edit `.env` or `config/api_keys.json` (both are git-ignored) with your Gemini API key if using cloud voice/fallback, or set `JARVIS_CLOUD_AI=false` for strict local-only mode.

---

## Configuration

| Variable / Setting | Description | Default |
|---|---|---|
| `GEMINI_API_KEY` | Google Gemini API key for Live audio & cloud fallback | *None* |
| `JARVIS_CLOUD_AI` | Enable cloud fallback (`false` enforces strict Local Only mode) | `true` |
| `OLLAMA_ENABLED` | Enable local Ollama model routing | `true` |
| `OLLAMA_BASE_URL` | Local Ollama server endpoint | `http://localhost:11434` |
| `GEMINI_LIVE_MODEL` | Gemini Live native-audio model (`config/runtime.json`) | `models/gemini-2.5-flash-native-audio-latest` |
| `JARVIS_HOST` / `JARVIS_PORT` | REST API bind address and port | `127.0.0.1` / `8000` |

---

## Usage & Commands

### Launch Desktop Workspace & Voice Assistant
```powershell
python main.py
```

### Launch Safe Demo Mode
```powershell
python main.py --demo
```

### Example Voice / Chat Commands
- **Apps & OS:** *"Open Notepad"*, *"Set volume to 50%"*, *"Take a screenshot"*, *"Show CPU and RAM usage"*
- **Technical HUD & Visuals:** *"Plot y = sin(x) * cos(x/2)"*, *"Open Technical Mode"*
- **Productivity & Mail:** *"Open my mail"*, *"Show my schedule"*, *"Remind me at 7 PM to review notes"*
- **Coding & Research:** *"Start coding"*, *"Run pytest"*, *"Research this topic using my PDFs"*
- **Hinglish Commands:** *"Meri attendance dikhao"*, *"Aaj meri classes kya hain?"*, *"Meri mail kholo"*

---

## API, CLI & Python SDK

### CLI Commands
```powershell
jarvis                  # Launch Desktop Workspace + Voice Loop
jarvis status           # Run hardware, AI provider, and dependency diagnostics
jarvis tools            # List all 31 canonical tools and risk levels
jarvis execute "Open Notepad"
jarvis-api              # Start FastAPI server (Swagger UI at http://127.0.0.1:8000/docs)
```

### Python SDK
```python
from jarvis_api import JarvisAPI

jarvis = JarvisAPI()
status = jarvis.get_status()
print(f"Status: {status.status}, Operational: {status.all_systems_operational}")

res = jarvis.call_tool("system_info", {"metric": "all"})
print(res.message)
```

---

## Verification & Testing

```powershell
# Run the full automated pytest suite
python -m pytest -q --tb=short

# Run baseline regression & consolidation checks
python -m pytest tests/regression/test_baseline_regression.py tests/test_unified_windows_whatsapp_consolidation.py -v

# Run hygiene & zero-PII/secret checks
python -m pytest tests/test_w6_hygiene_and_layout.py -v
```

---

## Security Model & Privacy

- **4-Tier Risk Gate (`core/security.py`):** Every tool call is classified as `LOW`, `MEDIUM`, `HIGH`, or `CRITICAL`. High-impact actions (external messaging, calls, service control, file deletion, power actions) require explicit user confirmation.
- **Content-Bound Outbox (`core/outbox.py`):** External email/message drafts are staged with single-use content-bound approval tokens.
- **Local-First Storage (`core/storage_security.py`):** Memory, notes, and user settings are stored locally with atomic writes and rolling checksummed backups; secrets (`config/api_keys.json`, `.env`, `*.user.json`) are excluded from version control and logs.
- **Prompt Injection Defense (`core/rules_engine.py`):** External emails, webpages, and retrieved documents are treated as untrusted data.

---

## Limitations

- Primary desktop automation, Win32 app resolution, Pycaw audio mixing, and WhatsApp Desktop integration are engineered specifically for **Windows 10/11** (see [`docs/LIMITS.md`](docs/LIMITS.md)).
- Third-party integrations (Google OAuth, WhatsApp Desktop, institutional ERP portals) require user-authorized local sessions.
- Cloud voice streaming (`Gemini Live`) requires internet connectivity and a valid Gemini API key; offline environments fall back to local `faster-whisper` + Ollama.

---

## Project Vision & Authorship

**JARVIS was conceived, designed, and directed by Yajat Arora.**

The original ideas, product vision, architecture requirements, security boundaries, and overall direction originate from the creator of this project, with AI coding systems assisting in implementation, testing, and iteration under the creator's direction.

---

## License

This project is licensed under the **MIT License** — see [`LICENSE`](LICENSE) for details.

```text
Copyright (c) 2026 Yajat Arora
```
