# J.A.R.V.I.S — UNIVERSAL CONNECTIONS & INTEGRATION GUIDE

**Date:** November 21, 2026  
**Document Version:** 1.0.0  
**Target Platform:** Windows 10 / Windows 11 (64-bit)  
**System Architecture:** Pluggable Modular Connectors (`core/connectors/`)  

---

## 1. UNIVERSAL CONNECTOR FRAMEWORK

J.A.R.V.I.S provides a unified connector framework (`core/connectors/`) that abstracts external integrations across cloud APIs, university portals, and desktop applications.

```mermaid
flowchart TD
    Registry["ConnectorRegistry (core/connectors/registry.py)"]
    
    Registry --> Google["GoogleConnector (Multi-Account)"]
    Registry --> Inst["InstitutionConnector (Pluggable Adapters)"]
    Registry --> WA["WhatsAppConnector (Desktop UI + Protocol)"]
    
    subgraph GoogleAccounts["Google Multi-Account"]
        GPersonal["Personal Account (Gmail, Drive)"]
        GAcademic["Academic Account (Workspace)"]
    end
    Google --> GPersonal
    Google --> GAcademic
    
    subgraph Adapters["University Adapters"]
        SNU["SNUPeoplesoftAdapter (prodweb.snu.in)"]
        Generic["GenericPortalAdapter"]
    end
    Inst --> SNU
    Inst --> Generic
```

### 1.1 Base Interface (`core/connectors/base.py`)
All connectors inherit from `BaseConnector`:
- `name`: Human-readable identifier.
- `auth_type`: `API_KEY`, `OAUTH2`, `SESSION_COOKIE`, `LOCAL_APP`, or `NONE`.
- `is_configured()`: Boolean state check.
- `authenticate()`: Initiates authorization or session capture.
- `disconnect()`: Revokes or cleans up credentials.
- `get_status()`: Structured status dictionary with truth values and operational diagnostics.

---

## 2. GOOGLE CONNECTOR (MULTI-ACCOUNT)

`GoogleConnector` manages personal and institutional Google accounts without credential collisions.

### 2.1 Multi-Account Topology
- **Personal Account:** Used for personal calendar, notes, personal email alerts.
- **Academic Account:** Scoped specifically for university notices, course updates, and professor emails.

### 2.2 Local Desktop OAuth 2.0 Flow
1. Desktop OAuth Client credentials file configured per-profile:
   `%LOCALAPPDATA%\JARVIS\profiles\<profile_id>\config\google_client_<account_id>.json`
2. Scopes requested: Strictly read-only (`https://www.googleapis.com/auth/gmail.readonly`).
3. Loopback redirect server: Runs on `127.0.0.1` on an ephemeral local port.
4. Token caching: Refresh tokens are stored directly in the profile's isolated keyring service (`JARVIS_AI_<profile_id>`).

---

## 3. UNIVERSITY ERP CONNECTOR (PLUGGABLE ADAPTERS)

`InstitutionConnector` utilizes the Adapter Pattern to support diverse university portals while presenting a uniform interface to JARVIS awareness systems.

### 3.1 Built-in Adapters
- **`SNUPeoplesoftAdapter`:** 
  Tailored for Shiv Nadar University's PeopleSoft ERP (`https://prodweb.snu.in`).
  - Supports iframe navigation, CS and CSD attendance tables, and course registration extraction.
  - Computes exact attendance margins ($\ge 75\%$ requirement) and calculates allowable bunks.
- **`GenericPortalAdapter`:**
  A configurable fallback adapter supporting standard academic timetable and attendance schemas.

### 3.2 CDP Session State Discrimination
The ERP connector discriminates between three distinct operational states:
1. `AUTHENTICATED`: Active session token found; DOM tables accessible.
2. `LOGIN_REQUIRED`: Browser portal is at the login page; awaiting user credentials/MFA.
3. `CDP_INACTIVE`: Chrome remote-debugging endpoint is offline or not launched.

---

## 4. WHATSAPP DESKTOP CONNECTOR

`WhatsAppConnector` automates Windows WhatsApp Desktop without requiring unofficial APIs or reverse-engineered cloud tokens.

### 4.1 Hybrid Execution Pipeline
1. **URI Protocol Activation:** Initiates contact navigation via `whatsapp://send?phone=...` or Windows search.
2. **UI Automation / Windows Automation API:** Inspects element trees to locate the target contact and trigger the voice/video call buttons.
3. **PyAutoGUI Safe Fallback:** Only active when UI elements are unexposed. Transitions state truthfully without assuming false connections.

### 4.2 State Machine
The connector maintains an explicit state model:
`IDLE` $\rightarrow$ `NAVIGATING` $\rightarrow$ `CONTACT_FOUND` $\rightarrow$ `CALL_INITIATED` $\rightarrow$ `RINGING` $\rightarrow$ `CONNECTED` $\rightarrow$ `ENDED`

### 4.3 Hinglish Parsing & Clarification Handling
`actions/whatsapp_automation.py:parse_whatsapp_command` handles natural spoken Hinglish:
- **Multi-intent prefix stripping:**
  `"WhatsApp kholo aur Mumma ko call lagao"` correctly isolates `"Mumma"`.
- **User corrections & clarifications:**
  `"Mumma hai contact call initiated nhi hai"` extracts `"Mumma"` and recognizes that the call needs to be retried.
- **Negative keyword rejection:**
  Rejects candidates containing `"call"`, `"initiated"`, `"kholo"`, `"nhi"` from being mistakenly recognized as contact names.

---

## 5. PERMISSIONS, PRIVACY & DATA SOVEREIGNTY

1. **Local-Only Credential Storage:** No third-party proxy or cloud intermediary handles authentication tokens.
2. **Least Privilege Scopes:** Google APIs are restricted to read-only access.
3. **Audited Logging:** All connector actions are logged in the profile's local `logs/audit.log` with tokens redacted.
