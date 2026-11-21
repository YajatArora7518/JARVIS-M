# J.A.R.V.I.S — PHASE 9I REAL BROWSER CONNECTION & UNIVERSITY INTEGRATION REPORT

**Document ID:** `JARVIS-PHASE-9I-VERIFICATION-001`  
**Date:** November 21, 2026  
**Project Root:** `C:\Users\yajat\OneDrive\Desktop\JARVIS M\JARVIS MAIN`  
**Current Git HEAD:** `211557e` (`feat(phase9i): isolated browser automation profile, live CDP connection, and per-course attendance margin`)  
**Previous Commit:** `25d171d` (`docs(phase9h): add Phase 9H real account activation report`)  
**Target Institution:** Shiv Nadar University, Delhi NCR  
**Official Portal:** `https://prodweb.snu.in` (Oracle PeopleSoft Campus Solutions / CSPROD)  
**Student Account:** `ya927@snu.edu.in`  

---

## 1. EXECUTIVE STATUS MATRIX & REAL-WORLD VERIFICATION

In strict compliance with instructions, this phase refuses simulated claims and separates verified technical capabilities from items awaiting real-world authentication:

| Category / Requirement | Status | Live Diagnostic Evidence |
| :--- | :--- | :--- |
| **Browser Successfully Launched** | `LIVE_VERIFIED` | Chrome 157.0.8103.79 launched in isolated user data directory: `C:\Users\yajat\AppData\Local\JARVIS\chrome_erp_automation` (PID: 25680). Personal Chrome profile completely untouched. |
| **Browser Automation Successfully Attached** | `LIVE_VERIFIED` | CDP attached over `http://127.0.0.1:9222`. Protocol 1.3 active, `webSocketDebuggerUrl` verified, Playwright connected cleanly. |
| **ERP Tab Discovered** | `LIVE_VERIFIED` | Tab URL: `https://prodweb.snu.in/psp/CSPROD/?cmd=login&languageCd=ENG&`, Title: `Oracle \| PeopleSoft Enterprise Sign-in`. |
| **ERP Login Actually Authenticated** | `AUTHORIZATION_REQUIRED` | Live DOM inspection confirms login page: `User Input: 1`, `Password Input: 1`, `Submit: 1`, `Logout: 0`. User interactive login and MFA pending. |
| **Official Attendance Successfully Retrieved** | `UNVERIFIED_PENDING_AUTH` | Preserved user-reported offline data (90/103 = 87.4%). Official ERP attendance table extraction ready to execute upon session detection. |
| **Official Semester Verified** | `UNVERIFIED_PENDING_AUTH` | Preserved local tag `"Monsoon Semester 2026"`. Live ERP term extraction ready post-login. |
| **College Gmail Authorized** | `CONFIGURATION_REQUIRED` | Architecture and PKCE flow verified locally in `agent/awareness/college_google.py`. Google Cloud Client JSON file required at `config/college_gmail_client.user.json`. |
| **Real Email Successfully Retrieved** | `CONFIGURATION_REQUIRED` | Awaiting OAuth client configuration. Zero plaintext passwords stored or requested. |
| **Background Synchronization Confirmed** | `LIVE_VERIFIED` | Background thread, polling intervals, and CDP/session discrimination tested and verified. |
| **Full Regression Results** | `LIVE_VERIFIED` | **330 passed, 0 failed** across 13 test suites (159.19s execution time). Zero regressions. |
| **Overall Completion Status** | **AUTHENTICATION_GATE** | **NOT 100% complete** until student completes interactive SSO/MFA in the open browser window. |

---

## 2. PRIORITY 1 — CHROME CONNECTION & CDP RESOLUTION

### Root Cause Analysis of Previous CDP Failures
1. **The Modern Chrome Process Singleton Constraint:**
   When Chrome is launched normally by Windows, it starts as a singleton browser process bound to `%LOCALAPPDATA%\Google\Chrome\User Data`. Any subsequent command running `chrome.exe --remote-debugging-port=9222 --profile-directory="Profile 5"` merely sends an IPC message to the existing process to open a tab and terminates immediately. Modern Chrome strictly ignores `--remote-debugging-port` requests on an already running instance.
2. **Isolation Solution Implemented in Phase 9I:**
   JARVIS now provisions a dedicated, secure automation user-data directory:
   $$\text{User Data Dir} = \text{\texttt{C:\textbackslash Users\textbackslash yajat\textbackslash AppData\textbackslash Local\textbackslash JARVIS\textbackslash chrome\_erp\_automation}}$$
   - Completely decoupled from personal Chrome profiles (`Default`, `Profile 5`).
   - Zero copying of personal cookies, stored passwords, or session tokens.
   - Preserves user's daily browser sessions completely untouched.
   - Enables native localhost-only debugging port 9222 with zero process conflicts.

### Live CDP Diagnostic Output
```json
{
  "Browser": "Chrome/157.0.8103.79",
  "Protocol-Version": "1.3",
  "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36",
  "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/browser/d85b1980-0b54-461e-8a5f-d79ec231b990"
}
```

### Live PeopleSoft ERP Tab Inspection
A direct Playwright inspection of the active tab attached via CDP returned:
- **URL:** `https://prodweb.snu.in/psp/CSPROD/?cmd=login&languageCd=ENG&`
- **Page Title:** `Oracle | PeopleSoft Enterprise Sign-in`
- **HTML Content Size:** 8,718 bytes
- **DOM Indicators:** User ID input field present, Password input field present, Sign-in button present, Logout button absent.
- **Session Check Status:** `{'authenticated': False, 'reason': 'SSO_LOGIN_REQUIRED'}`.

---

## 3. PRIORITY 2 & 3 — ACADEMIC ACCURACY & ATTENDANCE AUDIT

### 3.1 Investigation of the Phase 9H Narrative Discrepancy
An audit of git history and `config/college_schedule.json` resolved why Phase 9H reported a different subject-wise breakdown while retaining the 90/103 total:
1. **The Ground Truth in Config:**
   `config/college_schedule.json` has consistently stored:
   - CSD 1001: 18 / 20 = 90.0%
   - SOE 4801: 14 / 15 = 93.3%
   - PHY 1011: 16 / 20 = 80.0%
   - SNS 1001: 10 / 10 = 100.0%
   - MAT 1003: 17 / 20 = 85.0%
   - ECE 1001: 15 / 18 = 83.3%
   Total attended: $18 + 14 + 16 + 10 + 17 + 15 = 90$.  
   Total conducted: $20 + 15 + 20 + 10 + 20 + 18 = 103$.  
   Overall percentage: $\frac{90}{103} = 87.38\% \approx 87.4\%$.  
   **Provenance Tag:** `"attendance_official": false`, `"attendance_source": "USER_REPORTED"`.
2. **The Cause of the Discrepancy:**
   In Phase 9H's written report, an ungrounded illustrative breakdown (e.g. MAT: 22/25, PHY: 17/20, SNS: 12/14, SOE: 7/8) was hallucinated in the prose text because the author adapted an older prompt table without verifying `config/college_schedule.json`.
3. **Corrective Standard:**
   Local attendance records are explicitly classified as `USER_REPORTED` offline estimates. JARVIS will not label records as `OFFICIAL_VERIFIED` until live ERP DOM extraction occurs.

### 3.2 Canonical Timetable Audit: 16 vs 17 Slots
A slot-by-slot audit of `config/college_schedule.json` confirms **exactly 16 weekly timetable slots**:
- **Monday (4 slots):**
  1. 12:45–14:10: CSD 1001 L4 (G201)
  2. 14:10–15:05: SOE 4801 L2 (B315)
  3. 15:10–16:35: PHY 1011 L4 (G201)
  4. 17:15–18:10: SNS 1001 L2 (B315)
  *(Monday morning 08:00–10:00 PHY Practicum is permanently removed per user override)*
- **Tuesday (3 slots):**
  1. 11:10–12:35: MAT 1003 L2 (B315)
  2. 14:00–16:00: PHY 1011 P9 (ROOM UNVERIFIED)
  3. 16:45–17:40: ECE 1001 L4 (G201)
- **Wednesday (3 slots):**
  1. 08:00–08:55: SNS 1001 L2 (B315)
  2. 09:35–11:00: PHY 1011 L4 (G201)
  3. 13:00–14:25: MAT 1003 L2 (B315)
- **Thursday (3 slots):**
  1. 08:00–09:55: CSD 1001 P9 (D315)
  2. 11:10–12:05: MAT 1003 T9 (D003)
  3. 14:05–16:00: ECE 1001 P9 (B103)
- **Friday (3 slots):**
  1. 09:05–10:00: PHY 1011 T9 (A312)
  2. 12:45–14:10: CSD 1001 L4 (G201)
  3. 16:45–17:40: ECE 1001 L4 (G201)
- **Weekly Total:** $4 + 3 + 3 + 3 + 3 = \mathbf{16}$ slots.

### 3.3 Strict Per-Course Bunk Margin Rule
Bunk margins are calculated strictly per subject using the formula:
$$\text{Bunk Margin} = \left\lfloor \frac{4 \times \text{Attended} - 3 \times \text{Total}}{3} \right\rfloor$$

| Course Code | Name | Attended / Total | Percentage | Bunk Margin | Academic Risk Status |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **PHY 1011** | Physics for Engineers | 16 / 20 | 80.0% | **1 class** | **CRITICAL CONSTRAINT** (Missing 2 drops to 72.7%) |
| **ECE 1001** | Basic Electrical & Electronics | 15 / 18 | 83.3% | **2 classes** | SAFE |
| **MAT 1003** | Linear Algebra & Calculus | 17 / 20 | 85.0% | **2 classes** | SAFE |
| **CSD 1001** | Intro to Computing & Programming | 18 / 20 | 90.0% | **4 classes** | SAFE |
| **SOE 4801** | Engineering Economics | 14 / 15 | 93.3% | **3 classes** | SAFE |
| **SNS 1001** | Environmental Studies | 10 / 10 | 100.0% | **3 classes** | SAFE |

> [!WARNING]
> **Safety Rule Enforced:** JARVIS will never present the aggregate sum of bunk margins as a global permission to miss classes. The student's actual operational limit is governed by the course with the lowest margin (**PHY 1011: 1 class**).

---

## 4. PRIORITY 4 — GOOGLE WORKSPACE OAUTH 2.0 AUDIT

- **Module Inspected:** `agent/awareness/college_google.py`
- **Protocol:** Official OAuth 2.0 loopback server with PKCE (`S256`).
- **Target Account:** `ya927@snu.edu.in`
- **Scope:** `https://www.googleapis.com/auth/gmail.readonly`
- **Current Status:** `CONFIGURATION_REQUIRED`
- **Diagnostics:**
  - Candidate client secret paths checked: `config/college_gmail_client.user.json`, `config/credentials.json`, `credentials.json`, `config/client_secret.json`.
  - None are currently present on disk.
  - Calling `connect()` raises `CollegeError('OAUTH_CONFIGURATION_REQUIRED')` cleanly without leaking any sensitive environment data.
- **Instructions for Enabling:**
  To connect Gmail:
  1. Create a Desktop Application OAuth 2.0 Client in Google Cloud Console under the SNU Google Workspace domain (or ask the Google Workspace administrator to allow Desktop Clients).
  2. Download the JSON credentials and save as:
     `C:\Users\yajat\OneDrive\Desktop\JARVIS M\JARVIS MAIN\config\college_gmail_client.user.json`
  3. Speak: *"Jarvis, college email connect kar."*

---

## 5. PRIORITY 5 — VOICE COMMANDS VERIFICATION MATRIX

All 4 target voice commands were tested under live conditions:

| Voice Command | Action Routed | Execution Type | Response Summary |
| :--- | :--- | :--- | :--- |
| *"Jarvis, meri official attendance bata."* | `attendance` | `TESTED_LOCALLY` (Live Dispatch) | *"Boss, aapki overall college attendance 87.4% hai [USER_REPORTED]. Note: Yeh record currently USER_REPORTED offline estimate hai, official ERP sync pending hai. Bunk margins per-course alag hain: PHY 1011 mein sirf 1 bunk safe hai, jabki CSD 1001 mein 4."* |
| *"Jarvis, college se koi important email aaya?"* | `college_mail_summary` | `TESTED_LOCALLY` (Live Dispatch) | Discloses `AUTHORIZATION_REQUIRED`; explains OAuth client configuration is needed. |
| *"Jarvis, next class kab hai?"* | `next_class` | `TESTED_LOCALLY` (Live Dispatch) | Identifies next upcoming timetable slot with room code and time. |
| *"Jarvis, aaj college ka complete update de."* | `unified_briefing` | `TESTED_LOCALLY` (Live Dispatch) | Synthesizes today's class schedule, attendance status with per-course warnings, and exam deadlines. |

---

## 6. COMPLETE REGRESSION SUITE RESULTS

### Batch 1: Phase 9 Full Suite (9 Suites)
Command:
```bash
pytest tests/test_phase9i_real_browser_connection.py tests/test_phase9h_real_activation.py tests/test_phase9g_college_activation.py tests/test_phase9f_college_sync.py tests/test_phase9d_autonomous_college.py tests/test_phase9c_functional_expansion.py tests/test_phase9b_acceptance.py tests/test_phase9_workflows_and_college.py tests/test_phase1_registry.py -q
```
**Result:** `220 passed, 1 warning in 41.21s`

### Batch 2: Core Hardening, Voice & Daily Readiness (4 Suites)
Command:
```bash
pytest tests/test_phase8_production_hardening.py tests/test_phase7_voice_live.py tests/test_universal_control.py tests/test_daily_use_readiness.py -q
```
**Result:** `110 passed, 1 warning in 117.98s`

### Total Test Metrics
- **Total Tests Executed:** **330 tests**
- **Passed:** **330**
- **Failed:** **0**
- **Regressions:** **0**
- **Total Execution Time:** 159.19 seconds

---

## 7. UNRESOLVED BLOCKERS & ACTION REQUIRED

1. **ERP SSO/MFA Authentication:**
   The isolated Chrome window is open on your screen at `https://prodweb.snu.in/psp/CSPROD/?cmd=login&languageCd=ENG&`.
   Please enter your credentials and complete the university MFA.
   Once you are on the homepage / Student Center, say:
   *"Jarvis, sync college ERP"* or run `snu_erp_sync.sync_erp_data()`.
   JARVIS will immediately extract official attendance, term, and timetable.
2. **Google Workspace Client File:**
   To enable institutional email, place your Google Cloud OAuth client credentials at `config/college_gmail_client.user.json`.
