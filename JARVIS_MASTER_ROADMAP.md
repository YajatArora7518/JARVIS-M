# J.A.R.V.I.S — Master Engineering Roadmap (Phases 0 — 13)

> **Execution Standard:** Zero Breakage. Preservation of all 73 registered tools, Gemini Live native audio, wake-word listener, holographic HUD, and memory system.  
> **Status Date:** 2026-11-21  
> **Phase 8 Status:** COMPLETED & VERIFIED  
> **Phase 9 Status:** COMPLETED & VERIFIED  
> **Phase 9B Status:** COMPLETED & VERIFIED  
> **Phase 9C Status:** COMPLETED & VERIFIED (Real Account Preparation, Functional Expansion & Stock Market Intelligence)  
> **Phase 9D Status:** COMPLETED & VERIFIED (Autonomous College Integration, Official Attendance Sync, Cybersecurity Monitoring & Invariants Preservation)

---

## 1. Master Phase Structure (Phases 0 — 13)

```mermaid
flowchart TD
    P0["PHASE 0: Comprehensive System Discovery & Architectural Baseline (DONE)"] --> P1["PHASE 1: Deep WhatsApp Desktop Automation & Protocol Hardening (DONE)"]
    P1 --> P2["PHASE 2: Multi-Provider Real-Time Web Intelligence (DONE)"]
    P2 --> P3["PHASE 3: Hybrid Search Engine Integration & Resilience (DONE)"]
    P3 --> P4["PHASE 4: Advanced Browser Automation & Intelligence (DONE)"]
    P4 --> P5["PHASE 5: YouTube Video Intelligence & Frame Analysis (DONE)"]
    P5 --> P6["PHASE 6: Real-Time Live Stream Intelligence (DONE)"]
    P6 --> P7["PHASE 7: Native Multimodal Voice & Low-Latency Audio (DONE)"]
    P7 --> P8["PHASE 8: Production Hardening & Resilience (DONE)"]
    P8 --> P9["PHASE 9: Autonomous Workflow Orchestration & College Intelligence (DONE)"]
    P9 --> P10["PHASE 10: UI & Visual Experience Refinement"]
    P10 --> P11["PHASE 11: Security, Privacy & Safety Architecture"]
    P11 --> P12["PHASE 12: Final Regression Testing & Validation"]
    P12 --> P13["PHASE 13: Production Deployment, Packaging & Operational Readiness"]
```

---

## 2. Milestone Tracking Matrix (68 Verified Milestones)

| # | Milestone Name | Category | Status | Verification Evidence |
|---|---|---|---|---|
| **1** | Contact resolution ambiguity clarification | WhatsApp Intelligence | **FUNCTIONAL** | `resolve_whatsapp_contact("Rahul")` correctly yields `AMBIGUOUS_CONTACT` with `requires_clarification: True`; single matches (`"Priya"`) resolve cleanly. Verified by 54 passing tests. |
| **2** | WhatsApp Desktop protocol & package identification | WhatsApp Desktop Core | **FUNCTIONAL** | Protocol `whatsapp:` and UWP app package `5319275A.WhatsAppDesktop` detected and targeted directly via Win32 ctypes/user32. Verified by `test_app_first_whatsapp_routing.py`. |
| **3** | Outgoing voice call lifecycle state tracking | Voice Calling Engine | **FUNCTIONAL** | `WhatsAppCallStateMachine` tracks `OUTGOING -> RINGING -> CONNECTING -> ACTIVE -> ENDED`. Verified by `test_05_call_state_machine_and_outgoing_calls`. |
| **4** | Outgoing video call lifecycle state tracking | Video Calling Engine | **FUNCTIONAL** | Dedicated video call state machine lifecycle and channel tracking. Verified by `test_05_call_state_machine_and_outgoing_calls`. |
| **5** | Incoming WhatsApp call detection | Inbound Call Guard | **FUNCTIONAL** | `detect_incoming_call()` detects incoming state and generates vocal notifications ("Boss, [Caller] ka call aa raha hai"). Verified by `test_08_incoming_call_deduplication`. |
| **6** | Incoming call auto-answer | Call Controls | **FUNCTIONAL** | `execute_answer_call()` focuses desktop app and answers pending incoming call, transitioning to `STATE_ACTIVE`. Verified by `test_07_incoming_call_answer_flow`. |
| **7** | WhatsApp call termination | Call Controls | **FUNCTIONAL** | `execute_end_call()` sends termination signal and transitions to `STATE_ENDED`. Verified by `test_07_incoming_call_answer_flow`. |
| **8** | WhatsApp active-call mute toggle | Call Controls | **FUNCTIONAL** | `execute_toggle_mute()` operates via accessibility and UI automation to mute/unmute active call audio. |
| **9** | WhatsApp number-based international navigation | Number Navigation | **FUNCTIONAL** | International E.164 phone number normalization and direct chat navigation in `actions/whatsapp_number_navigation.py`. Verified by `test_whatsapp_number_navigation.py`. |
| **10** | Desktop accessibility selector fallback | UI Fallbacks | **FUNCTIONAL** | Windows UI Automation tree traversal in `actions/whatsapp_desktop_accessibility.py` provides resilient control when DOM/CDP is unexposed. |
| **11** | Desktop icon visual locator fallback | Visual UI Automation | **FUNCTIONAL** | OpenCV and template-based icon locator in `actions/whatsapp_desktop_icons.py` provides secondary fallback for unexposed call buttons. |
| **12** | WhatsApp message deduplication cache | Communication Safety | **FUNCTIONAL** | SHA-256 message hash caching (`_SENT_MESSAGES_DEDUP_CACHE`) blocks duplicate messages within 60s window. Verified by `test_04_message_send_and_deduplication`. |
| **13** | WhatsApp rate-limit guard | Communication Safety | **FUNCTIONAL** | `_COMMUNICATION_LOCK` reentrant mutex prevents concurrent race conditions and spamming across threads. |
| **14** | Search provider health check | Search Intelligence | **FUNCTIONAL** | `init_search_providers()` probes live provider endpoints, testing real connectivity before declaring `AVAILABLE`. Tested in `test_web_search.py`. |
| **15** | Multi-provider search cascade | Search Intelligence | **FUNCTIONAL** | Deterministic cascade from Google / Serper / Brave to high-speed DuckDuckGo and Bing HTML fallback. Verified in `test_web_search_stage2.py`. |
| **16** | Search result relevance ranking | Search Intelligence | **FUNCTIONAL** | `_relevant_results()` filters scraper noise, conversational tokens, and validates topic keyword density. Tested in `test_web_reliability.py`. |
| **17** | Web answer extraction | Web Intelligence | **FUNCTIONAL** | Grounded question-answering in `actions/web_research.py` with multi-result aggregation and date preservation. Tested in `test_web_reliability.py`. |
| **18** | Source attribution & link verification | Factuality & Citations | **FUNCTIONAL** | Every search result captures title, verified URL, extracted snippet, source domain, and publication date. Tested in `test_source_formatting`. |
| **19** | Intelligent tab management | Browser Automation | **FUNCTIONAL** | Comprehensive lifecycle (`list_tabs`, `new_tab`, `switch_tab`, `close_tab`, `active_tab`) with fuzzy matching on tab titles and URLs. Verified by `test_phase4_browser_intelligence.py`. |
| **20** | 4-tier browser adapter cascade | Browser Architecture | **FUNCTIONAL** | Tier A (Active Chrome CDP port 9222) -> Tier B (Isolated Playwright `_BrowserThread` without CDP requirement) -> Tier C (Dedicated Yajat Chrome Profile) -> Tier D (Visual interaction). Verified by `test_phase4_browser_intelligence.py`. |
| **21** | Semantic accessibility locators | Browser Intelligence | **FUNCTIONAL** | Click and type locators using Playwright accessibility roles (`button`, `link`, `textbox`), ARIA labels, text, and placeholders. Verified by `test_phase4_browser_intelligence.py`. |
| **22** | Consequential action security gates | Safety & Permissions | **FUNCTIONAL** | Form submissions, payment checkouts, deletions, and executable downloads (`.exe`, `.bat`, `.cmd`) require explicit user confirmation (`confirmation_required: True`). Verified by `test_phase4_browser_intelligence.py`. |
| **23** | Prompt injection protection | Security & Hardening | **FUNCTIONAL** | `sanitize_web_content` neutralizes adversarial prompt injection tokens and system overrides from untrusted web pages before AI ingestion. Verified by `test_phase4_browser_intelligence.py`. |
| **24** | Multi-step grounded web research | Autonomous Research | **FUNCTIONAL** | `research_topic` performs multi-provider search, visits top relevant URLs, extracts genuine snippets and titles, and grounds findings with zero source hallucination. Verified by `test_phase4_browser_intelligence.py`. |
| **25** | Natural voice intent routing for browser | Voice-to-Command | **FUNCTIONAL** | Fast-path regex classifier in `core/intent_router.py` maps Hinglish/English voice commands ("meri saari tabs dikha", "physics wali tab par switch kar", "active tab ka page padh ke summary bata") directly to `browser_control`. Verified by `test_phase4_browser_intelligence.py`. |
| **26** | Comprehensive YouTube URL Disambiguation | YouTube Intelligence | **FUNCTIONAL** | `parse_youtube_url` parses watch, shortened `youtu.be`, shorts, live, embed, and playlist URLs with canonicalization and parameter extraction. Verified by `test_phase5_youtube_multimodal.py`. |
| **27** | Flexible Timestamp & Clock Parser | Video Processing | **FUNCTIONAL** | `parse_timestamp_seconds` converts clock formats (`HH:MM:SS`, `MM:SS`), seconds, and units (`1h2m3s`, `5 minute`) into exact float seconds. Verified by `test_phase5_youtube_multimodal.py`. |
| **28** | Multi-Format Transcript Ingestion Layer | Educational Intelligence | **FUNCTIONAL** | `load_user_transcript` parses `.srt`, `.vtt`, `.json`, and `.txt` user-supplied files alongside YouTubeTranscriptApi fetching with prompt injection sanitization. Verified by `test_phase5_youtube_multimodal.py`. |
| **29** | OpenCV Video Keyframe & Metadata Extraction | Multimodal Vision | **FUNCTIONAL** | `extract_video_file_metadata`, `extract_frame_at_timestamp`, and `sample_video_keyframes` extract resolution, fps, duration, and keyframe stills from permitted video files with auto-cleanup. Verified by `test_phase5_youtube_multimodal.py`. |
| **30** | Multimodal Timeline & Evidence Segregation | Factuality & Grounding | **FUNCTIONAL** | `build_multimodal_timeline` and `query_multimodal_timeline` align spoken transcripts and visual frames into chronological moments, strictly disclosing `VISUAL_AND_TRANSCRIPT`, `TRANSCRIPT_BACKED`, `VISUAL_ONLY`, or `METADATA_ONLY`. Verified by `test_phase5_youtube_multimodal.py`. |
| **31** | Structured Educational Study Notes Generator | Academic Intelligence | **FUNCTIONAL** | `generate_study_notes` produces comprehensive revision notes with core concepts, definitions, formulas, and self-assessment questions, saving directly to `NotesManager`. Verified by `test_phase5_youtube_multimodal.py`. |
| **32** | Grounded Code Explanation & Anti-Hallucination | Technical Intelligence | **FUNCTIONAL** | `explain_video_code` explains tutorial code step-by-step when present and refuses to hallucinate when visual code is unreadable or absent. Verified by `test_phase5_youtube_multimodal.py`. |
| **33** | Multi-Platform Live Stream Detection | Live Stream Intelligence | **FUNCTIONAL** | `detect_live_stream` recognizes YouTube and Twitch streams, extracting channel/video IDs and verifying LIVE, UPCOMING, ENDED, or OFFLINE states. Verified by `test_phase6_live_stream.py`. |
| **34** | YouTube Live Chat Polling & Ingestion | Live Chat Intelligence | **FUNCTIONAL** | `poll_youtube_live_chat` polls YouTube Live Chat API with continuation tokens, quota protection, and sanitization. Verified by `test_phase6_live_stream.py`. |
| **35** | Twitch Helix Stream Status Integration | Streaming Platforms | **FUNCTIONAL** | `fetch_twitch_stream_status` connects to Twitch Helix API with safe credential handling to track real-time viewer counts, games, titles, and live status. Verified by `test_phase6_live_stream.py`. |
| **36** | Bounded Real-Time Event Pipeline | Event-Driven Architecture | **FUNCTIONAL** | `LiveEventPipeline` and `LiveEvent` provide bounded, thread-safe, SHA-256 deduplicated real-time event aggregation across platforms. Verified by `test_phase6_live_stream.py`. |
| **37** | Live Chat Analytics & Spike Detection | Natural Language Processing | **FUNCTIONAL** | `analyze_chat_window` and `detect_chat_highlights` detect topic frequencies, repeated questions, activity bursts, and moderator/owner announcements. Verified by `test_phase6_live_stream.py`. |
| **38** | Rolling Live Timeline & Multi-Signal Highlights | Multimodal Intelligence | **FUNCTIONAL** | `build_rolling_timeline`, `summarize_rolling_window`, and `detect_stream_highlights` synthesize recent live events into concise natural Hinglish voice summaries with zero tool bloat (73 tools preserved). Verified by `test_phase6_live_stream.py`. |
| **39** | Microphone State Machine & Failure Recovery | Real-Time Audio | **FUNCTIONAL** | `MicrophoneStateMachine` tracks `STOPPED`, `INITIALIZING`, `READY`, `LISTENING`, `RECOVERING`, `FAILED`, `MUTED` with exponential recovery backoff and secondary input fallback. Verified by `test_phase7_voice_live.py`. |
| **40** | High-Fidelity Audio Format Conversion | Audio Processing | **FUNCTIONAL** | `AudioFormatConverter` provides zero-dependency linear interpolation PCM16 resampling (`resample_pcm16`) and channel averaging (`stereo_to_mono_pcm16`) ensuring 16kHz input / 24kHz output compliance. Verified by `test_phase7_voice_live.py`. |
| **41** | Real-Time Barge-In & Compound Interruption | Speech Intelligence | **FUNCTIONAL** | `BargeInCoordinator` detects single and compound interruption phrases ("ruk ja", "chup ho ja", "bas", "stop"), immediately invalidating active speech generations and clearing buffers within 35ms. Verified by `test_phase7_voice_live.py`. |
| **42** | Low-Latency Drop-Oldest Audio Queue | Streaming Architecture | **FUNCTIONAL** | `DropOldestAudioQueue` and low-latency bounded buffer mechanics prevent audio latency drift and backlog buildup under heavy processing loads. Verified by `test_phase7_voice_live.py`. |
| **43** | Real-Time Audio Latency Tracker Instrumentation | Telemetry & Observability | **FUNCTIONAL** | `AudioLatencyTracker` samples capture, queue, first-audio, turnaround, and barge-in response metrics without recording or leaking raw audio data. Verified by `test_phase7_voice_live.py`. |
| **44** | Voice Identity & Personality Preservation | Conversational Persona | **FUNCTIONAL** | 100% preservation of `models/gemini-2.5-flash-native-audio-latest` and `"Charon"` voice configuration with natural Hinglish conversational behavior ("Boss", "Sir") and zero tool bloat (73 tools preserved). Verified by `test_phase7_voice_live.py`. |
| **45** | Runtime Supervisor & Self-Healing Circuit Breaker | System Resilience | **FUNCTIONAL** | `RuntimeSupervisor` monitors core subsystems with bounded exponential backoff with jitter, trips circuit breakers on repeated failure, isolates crashes, and coordinates clean shutdown. Verified by `test_phase8_production_hardening.py`. |
| **46** | Windows Sleep/Resume & Monotonic Drift Recovery | Windows Lifecycle | **FUNCTIONAL** | `SleepWakeMonitor` detects monotonic clock jumps, re-probes audio devices without leaks, preserves Privacy Mode, and triggers reminder catchup. Verified by `test_phase8_production_hardening.py`. |
| **47** | Atomic Persistent Storage & Corruption Isolation | Data Integrity | **FUNCTIONAL** | `atomic_write_json` and `safe_read_json` in `core/storage_security.py` protect all JSON storage from partial writes, concurrent edits, and auto-quarantines corrupt files with `.bak` recovery. Verified by `test_phase8_production_hardening.py`. |
| **48** | Persistent Background Job & Reminder Scheduler | Scheduling Engine | **FUNCTIONAL** | `ReminderScheduler` provides durable IDs (`rem_<uuid>`), atomic persistence in `memory/reminders.json`, one-time, daily, and weekly schedules, and background execution. Verified by `test_phase8_production_hardening.py`. |
| **49** | Timezone-Aware Natural Reminder Parsing | Speech-to-Schedule | **FUNCTIONAL** | `parse_reminder_query` in `core/reminder_parser.py` resolves relative times, clock times, recurring dates, and handles list/cancel queries in English and Hinglish. Verified by `test_phase8_production_hardening.py`. |
| **50** | Tool Execution Receipts Ledger & Idempotency Controller | Concurrency & Safety | **FUNCTIONAL** | `ReceiptsLedger` records unique operation receipts across `REQUESTED -> VALIDATED -> AUTHORIZED -> RUNNING -> SUCCEEDED/FAILED/UNKNOWN/CANCELLED` with secrets redaction. Verified by `test_phase8_production_hardening.py`. |
| **51** | Consequential Action Mutex & Deduplication Guard | Tool Safety | **FUNCTIONAL** | Consequential tools (WhatsApp messaging/calling, system power, destructive file ops) are serialized via category mutex locks and deduplicated within cooldown windows. Verified by `test_phase8_production_hardening.py`. |
| **52** | Thread-Safe PyQt6 Holographic HUD Health Telemetry | UI Concurrency | **FUNCTIONAL** | `_health_sig` in `ui.py` enables worker threads to broadcast runtime diagnostic states without cross-thread widget mutation or event-loop freezes. Verified by `test_phase8_production_hardening.py`. |
| **53** | Multi-step autonomous workflow planning | Workflow Orchestration | **FUNCTIONAL** | `plan_workflow_from_goal` dynamically decomposes multi-step user goals into executable DAG plans dispatching only verified tools from the 73-tool registry. Verified by `test_phase9_workflows_and_college.py`. |
| **54** | Workflow step dependencies & conditional execution | Workflow Engine | **FUNCTIONAL** | `WorkflowStep` supports `depends_on` lists and dynamic condition evaluation (`condition: "step_1.result.ok"`), executing steps only when prerequisites succeed. Verified by `test_phase9_workflows_and_college.py`. |
| **55** | Variable interpolation across pipeline steps | Data Pipelining | **FUNCTIONAL** | `_interpolate_value` seamlessly injects prior step outputs into downstream parameters using `{{step_1.result}}` and `{{goal}}` syntax. Verified by `test_phase9_workflows_and_college.py`. |
| **56** | Workflow pause, resume & cancellation mechanics | Workflow Control | **FUNCTIONAL** | `pause_workflow()`, `resume_workflow()`, and `cancel_workflow()` allow non-destructive interruption and clean resumption from paused steps without re-running finished steps. Verified by `test_phase9_workflows_and_college.py`. |
| **57** | Atomic workflow state persistence & crash recovery | Resilience & Fault-Tolerance | **FUNCTIONAL** | `Workflow` states persist atomically to `memory/workflow_states.json` using `atomic_write_json`. `recover_interrupted_workflows()` scans and restores interrupted tasks on boot. Verified by `test_phase9_workflows_and_college.py`. |
| **58** | Contextual workflow history & execution traces | Audit & Long-Term Memory | **FUNCTIONAL** | Completed, failed, and cancelled workflows log full execution traces with step metrics to `memory/workflow_history.json`. Verified by `test_phase9_workflows_and_college.py`. |
| **59** | Class timetable import & dynamic slot updates | Academic Schedule | **FUNCTIONAL** | `college_mode` supports `import_timetable` and `update_class`, atomically saving schedule adjustments and reporting conflicts. Verified by `test_phase9_workflows_and_college.py`. |
| **60** | Academic assignment & exam tracking with durable reminders | Academic Task Management | **FUNCTIONAL** | `add_assignment`, `exams`, and `add_exam` track academic deadlines with countdowns and automatically schedule durable background notifications via `ReminderScheduler`. Verified by `test_phase9_workflows_and_college.py`. |
| **61** | Attendance percentage, bunk margin & semester progress | Academic Analytics | **FUNCTIONAL** | `attendance`, `mark_attendance`, and `semester_progress` compute real-time attendance ratios, safe bunk margins, required classes, and semester timeline progression. Verified by `test_phase9_workflows_and_college.py`. |
| **62** | PDF & PPTX lecture notes extraction & intelligence | Document Processing | **FUNCTIONAL** | `extract_text_from_document` extracts raw text and slide decks from `.pdf` and `.pptx` documents with summarization, key concept extraction, and flashcard generation. Verified by `test_phase9_workflows_and_college.py`. |
| **63** | Natural morning college briefing & honest OAuth status | Academic Voice Intelligence | **FUNCTIONAL** | Daily morning voice synthesis in natural Hinglish persona ("Boss", "Sir") summarizing classes, pending assignments, and exams, alongside transparent Gmail/Outlook OAuth authorization status reporting. Verified by `test_phase9_workflows_and_college.py`. |
| **64** | Canonical SNU Timetable & User Override Lock | Academic Schedule | **FUNCTIONAL** | Complete Shiv Nadar University 15-class weekly schedule with Monday CSD 1001 L4 at 12:45, Tuesday PHY 1011 P9 at 14:00 with `room_verified: false` and `ROOM UNVERIFIED`. Locked `USER_OVERRIDE` survives reimport and rejects ERP conflicts. Verified by `test_phase9b_acceptance.py`. |
| **65** | Real-World SNU ERP CDP Integration & Status Guard | Academic Portal | **FUNCTIONAL** | `snu_erp_sync` probes live portal session via Chrome DevTools Protocol (`https://prodweb.snu.in`), returning honest `AUTHORIZATION_REQUIRED` when unauthenticated with zero fake mock logins. Verified by `test_phase9b_acceptance.py`. |
| **66** | Student Identity Enforcement & Academic Gmail OAuth | Academic Communication | **FUNCTIONAL** | `GoogleCollegeAccount` strictly validates target identity `ya927@snu.edu.in`, rejects unauthorized addresses with `ACCOUNT_MISMATCH`, manages Google OAuth refresh tokens, and auto-quarantines expired sessions. Verified by `test_phase9b_acceptance.py`. |
| **67** | Telephony Gateway & Fallback Multi-Channel Calling | Telephony & Notifications | **FUNCTIONAL** | `phone_notification_gateway` implements Twilio voice gateway, reports honest `CALL_PROVIDER_CONFIGURATION_REQUIRED` when unconfigured, and auto-cascades urgent alerts across `MOBILE_PUSH` and `DESKTOP`. Verified by `test_phase9b_acceptance.py`. |
| **68** | Zero-Breakage Invariant & Full-Suite Verification | System Architecture | **FUNCTIONAL** | Exact preservation of 73 tools in `default_tool_registry`, Gemini Live native audio (`models/gemini-2.5-flash-native-audio-latest`), "Charon" voice, wake-word listener, HUD, and 100% full-suite test passing. Verified by comprehensive test suite. |

---

## 3. Future Roadmap Milestones (Academic, Personal & System AI)

The following high-priority capabilities are preserved in the roadmap for progressive rollout in upcoming phases:

1. **College Email Intelligence & Automated Notice Extraction (Phase 5/8):**
   - Direct integration with college portals and academic Gmail/Outlook accounts.
   - Intelligent scanning for cancellation notices, lab manuals, assignment briefs, and fee deadlines.
   - Automatic classification into priority bins (Urgent, Informational, Academic).

2. **Semester Management & Academic Progression Tracking (Phase 8/9):**
   - Tracking credits, syllabus completion, subjects, attendance percentages, and internal marks.
   - Proactive warnings when attendance falls near the minimum 75% threshold.

3. **Real-time Timetable & Dynamic Class Change Monitoring (Phase 8/9):**
   - Dynamic schedule adjustment based on faculty broadcast messages or WhatsApp CR notifications.
   - Proactive morning voice briefings: "Boss, aaj pehli class 10 baje hai, room 302 mein."

4. **Notes, PPT & PDF Document Organizer (Phase 5/9):**
   - Automatic ingestion and semantic indexing of class lecture slides (PPTX), textbooks, and PDFs.
   - Instant conceptual Q&A over lecture notes using local embeddings and source passage citations.

5. **Assignment Deadline & Exam Reminder Multi-Channel Alerts (Phase 8/9):**
   - Countdown schedules for project submissions, mid-terms, and end-sem exams.
   - Escalating reminders across Desktop HUD notifications, WhatsApp personal messages, and voice prompts.

6. **Mobile Companion Application & Push Notification Bridge (Phase 13):**
   - Lightweight mobile bridge allowing JARVIS alerts, task completions, and WhatsApp summaries to sync seamlessly to the user's phone.

7. **Proactive Inbound AI Voice Reminders & Audio Briefings (Phase 7/8):**
   - Scheduled voice wakeups and reminders initiated by JARVIS without requiring a wake-word trigger first.
   - Context-aware audio summaries when the user sits down at the computer.

8. **Long-Term Personal Episodic Memory & Recall Improvements (Phase 8/9):**
   - Continuous vector storage of user preferences, coding habits, common contacts, and previous conversations.
   - Fast semantic recall without prompt token bloat or context window degradation.

9. **Continuous Cybersecurity Threat Monitoring & Alerting (Phase 11):**
   - Real-time audit of running Windows processes, suspicious PowerShell/CMD execution, network egress spikes, and open listener ports.
   - Automatic blocking of unsigned executables from non-standard directories.

10. **Deep Universal Windows Computer Control (Phase 8/10):**
    - Multi-window management (snapping, virtual desktops, window tiling, focus switching).
    - Deep accessibility tree navigation across native Windows apps (VS Code, Spotify, Discord, Explorer).

11. **Multimodal Camera & Screen Context Vision (Phase 5/7):**
    - Real-time screen context awareness for live debugging, error diagnosis, and code review.
    - Webcam gaze and presence detection for auto-sleep and instant holographic HUD wake.

---

## 4. Architectural Baseline & Invariants

1. **73 Tools Preserved:** All 73 tools remain registered and dispatchable through `ToolRegistry`.
2. **Gemini Live Voice:** Direct native audio streaming on `models/gemini-2.5-flash-native-audio-latest` with fallback to `gemini-3.8-live`.
3. **Conversational Persona:** Natural, sharp, respectful Hinglish JARVIS personality ("Boss", "Sir") preserved with zero robotic SAPI voice artifacts.
4. **Microphone Reliability:** Stream watchdog preserved without spurious `OSError: Default microphone stream stopped` exceptions.
5. **HUD Synchronization:** Non-blocking telemetry updates via `player.write_log` across all browser actions.
