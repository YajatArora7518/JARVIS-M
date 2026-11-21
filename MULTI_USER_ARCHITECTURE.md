# J.A.R.V.I.S — MULTI-USER ARCHITECTURE SPECIFICATION

**Date:** November 21, 2026  
**Document Version:** 1.0.0  
**Target Platform:** Windows 10 / Windows 11 (64-bit)  
**System Architecture:** Profile-Isolated Multi-User Desktop AI Assistant  

---

## 1. ARCHITECTURAL OVERVIEW

Prior to this architecture release, J.A.R.V.I.S maintained state inside its repository root directory (`memory/`, `notes/`, `config/`), tying the application directly to the initial developer's workstation. 

The **Multi-User Productization Architecture** transforms J.A.R.V.I.S into a true multi-tenant client desktop application. Each user or identity on a machine operates within a strictly isolated profile sandboxed in the Windows local application data store (`%LOCALAPPDATA%\JARVIS\profiles\<profile_id>\`).

```mermaid
flowchart TD
    AppRoot["J.A.R.V.I.S Core Runtime (ui.py / jarvis.py)"] --> ProfileRouter["core/user_storage.py"]
    ProfileRouter --> ProfileMgr["core/profile_manager.py"]
    
    subgraph StorageRoot["%LOCALAPPDATA%\\JARVIS\\profiles\\"]
        subgraph ProfileDefault["profiles/default/"]
            P1Meta["profile.json"]
            P1Vault["vault/ (Keyring Service: JARVIS_AI_default)"]
            P1Mem["memory/ (notes, reminders, facts)"]
            P1Cache["cache/ (academic, web, sessions)"]
        end
        
        subgraph ProfileUserB["profiles/user_b/"]
            P2Meta["profile.json"]
            P2Vault["vault/ (Keyring Service: JARVIS_AI_user_b)"]
            P2Mem["memory/ (isolated user data)"]
            P2Cache["cache/ (isolated caches)"]
        end
    end
    
    ProfileMgr --> ProfileDefault
    ProfileMgr --> ProfileUserB
```

---

## 2. DIRECTORY LAYOUT & ISOLATION HIERARCHY

Every profile directory adheres to a standardized, deterministic directory layout:

```
%LOCALAPPDATA%\JARVIS\profiles\<profile_id>\
│
├── profile.json                 # Core profile metadata, display name, mode, and settings
│
├── vault\                       # Encrypted local credential fallback store
│   └── secrets.enc              # AES-GCM encrypted tokens when Windows Credential Manager is unavailable
│
├── memory\                      # Long-term conversational and contextual storage
│   ├── personal_profile.json   # User identity facts, preferences, home location
│   ├── notes.json              # Offline and voice-recorded notes
│   ├── reminders.json          # Scheduled reminders and notification alerts
│   ├── workflows.json          # User-defined macro workflows and automation triggers
│   └── cybersecurity_state.json # User-specific breach monitoring targets
│
├── cache\                       # Ephemeral and performance caches
│   ├── academic_cache.json     # Timetable, attendance, and exam cache
│   ├── notice_cache.json       # Filtered academic and organizational notices
│   └── web_cache\              # Scraped pages and search query results
│
└── logs\                        # Profile-isolated execution diagnostics
    ├── audit.log               # Security and tool execution audit trail
    └── session.log             # Runtime console log
```

---

## 3. CORE PROFILE MANAGER (`core/profile_manager.py`)

The profile lifecycle is managed by `ProfileManager`, providing full CRUD capabilities and metadata synchronization:

### 3.1 Profile Lifecycle Operations
- `create_profile(profile_id, display_name, ai_mode, college_name)`:
  Initializes the profile directory structure, writes `profile.json`, and registers the profile in the central profile index.
- `list_profiles()`:
  Discovers all valid profile directories under `%LOCALAPPDATA%\JARVIS\profiles\`, reading their status and metadata.
- `delete_profile(profile_id)`:
  Safely purges profile directories and releases associated keyring credentials from Windows Credential Manager. Protects the default profile from accidental deletion.
- `get_profile_metadata(profile_id)`:
  Retrieves structured metadata, falling back to sensible defaults for backward compatibility.
- `save_profile_metadata(profile_id, metadata)`:
  Atomically writes updated settings with backup rotation.

### 3.2 Metadata Schema (`profile.json`)
```json
{
  "profile_id": "default",
  "display_name": "User",
  "created_at": "2026-11-21T10:00:00Z",
  "last_active": "2026-11-21T21:14:00Z",
  "ai_mode": "gemini",
  "ai_provider_configured": true,
  "basic_mode": false,
  "college": {
    "enabled": false,
    "institution_id": "snu",
    "portal_url": "",
    "email": ""
  },
  "connectors": {
    "google": { "enabled": false, "accounts": [] },
    "whatsapp": { "enabled": true, "method": "desktop_app" }
  }
}
```

---

## 4. SECURE CREDENTIAL VAULT ISOLATION

To ensure complete credential privacy on multi-user systems, Windows Credential Manager service names are dynamically generated per profile:

$$\text{Service Name} = \text{"JARVIS\_AI\_"} + \text{profile\_id}$$

For example:
- Profile `default` $\rightarrow$ Service name `JARVIS_AI_default`
- Profile `user_b` $\rightarrow$ Service name `JARVIS_AI_user_b`

### Key Isolation Guarantees:
1. **Zero Cross-Profile Leakage:** An API key or OAuth token saved by `user_a` cannot be retrieved by `user_b` even if both users execute J.A.R.V.I.S on the same machine.
2. **Encrypted Fallback:** In environments where Windows Credential Manager (`win32cred`) is disabled or restricted, secrets are stored in `%LOCALAPPDATA%\JARVIS\profiles\<profile_id>\vault\secrets.enc` encrypted using machine-bound DPAPI / AES-256-GCM.
3. **Automatic Secret Redaction:** All credential tokens, passwords, and authorization codes are automatically redacted by `core/speech_formatter.py` before any text is rendered to the UI or spoken via Gemini Live / TTS.

---

## 5. BROWSER & CHROME CDP PROFILE ISOLATION

Browser automation (used for academic portals and web intelligence) operates under an isolated browser context:
- Standard user browsing profiles are never commandeered.
- J.A.R.V.I.S uses an isolated user-data directory:
  `%LOCALAPPDATA%\JARVIS\browser_profiles\<profile_id>_automation\`
- Chrome Remote Debugging (`--remote-debugging-port=9222`) is bound strictly to `127.0.0.1` and scoped exclusively to JARVIS-managed browser instances.
- If a profile does not have a designated Chrome profile name (such as the developer's legacy `"Profile 5"`), the launcher gracefully defaults to the default browser profile without throwing errors.

---

## 6. RUNTIME CONTEXT ENGINE DYNAMICS

`core/context_engine.py` dynamically queries `core/user_storage.py:get_user_display_name()`:
- System prompts are generated with the active user's actual display name:
  `"You are J.A.R.V.I.S., a hyper-intelligent AI assistant created to assist {user_name}."`
- In multi-tier AI routing (`core/ai_multitier_engine.py`), prompt construction references the active profile, ensuring personalized responses without hardcoded developer names.
