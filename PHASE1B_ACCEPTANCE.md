# Phase 1B acceptance and roadmap handoff

## Voice baseline

The installed Google Gen AI SDK is 2.17.0. JARVIS uses Gemini Live v1beta with gemini-3.8-live and the prebuilt Charon voice. The configured backup is gemini-2.5-flash-native-audio-preview-12-2025. The text brain uses gemini-3.5-flash-lite. The native path streams mono 16 kHz signed PCM from the input device, accepts audio and transcription events, and plays 24 kHz audio. The Live session includes the saved system prompt from core/prompt.txt, the conversation style and banter settings, recent dialogue and daily context. Voice requires addressing JARVIS. The configured acoustic barge-in flag is false. Spoken control commands and existing interruption handling remain available. No voice name, rate, prompt, style, model preference or fallback setting was edited.

Existing session resumption and context compression follow Google's [Live session management guide](https://ai.google.dev/gemini-api/docs/live-session). The current hotfix bounds stalled audio sends, detects a stopped input stream and retains recent function-call outcomes across socket replacement. A repeated provider call ID receives its previous result. A cancelled invocation with an uncertain outcome returns UNKNOWN on replay. This in-memory protection lasts up to two hours and does not survive an application restart. The registry includes execution stages alongside its existing statuses. Voice and chat still share the command pipeline, existing tools and authorization checks.

## Credential and provider operations

JARVIS requests the Windows credential with service JARVIS and username GEMINI_API_KEY. The fallback order is GEMINI_API_KEY, GOOGLE_API_KEY, then legacy local configuration. Explicit keys supplied by an SDK caller still take priority for that client. Changes to a key already loaded in the text engine take effect after restarting JARVIS. The setup form saves new Gemini keys to the credential store. The isolated regression runner selects a null credential backend.

To replace the local credential, run `python -m keyring set JARVIS GEMINI_API_KEY` at a private Windows terminal. The prompt accepts the value without placing it in shell history. A successful keyring read proves only local availability. Validate the saved value with a real authenticated request before accepting the voice milestone.

The keyring entry was present for the live probes. Neither environment variable was set. The initially stored value was rejected (HTTP 400 and Live code 1007). After the user confirmed the exact entry, Google authenticated the selected credential, returned model metadata and completed a text turn. Live then returned native audio. See PHASE1B_LIVE_RESULTS.json. A synthetic OpenRouter request to its chat-completions endpoint returned HTTP 200 with a choice using the [free router](https://openrouter.ai/openrouter/free). The default router can be overridden with OPENROUTER_MODEL or runtime.json openrouter_model. Ollama had no executable on PATH and its local endpoint was unavailable. The existing JARVIS text router also recovered from the initial Gemini credential failure with a nonempty OpenRouter completion in 6.436 seconds. No model was installed. Provider failures have bounded cooldowns. Deterministic commands continue through their existing local handlers.

The default input stream opened at 16 kHz and closed cleanly. Device enumeration found 14 input-capable and 17 output-capable entries across Windows audio backends. No microphone recording or comparison sample was saved. A synthetic Charon turn produced 1.70 seconds of non-silent PCM. Initial connection took 862 ms, the first 100 ms of PCM arrived in 596 ms after submission, and reconnection with the returned session handle took 1,127 ms. Gemini transcribed the generated audio as “कल मेरी क्लास कितने बजे है?” The separate text completion took 1,893 ms. Live also issued a function call for the harmless calculation 2 × 3; the actual local pipeline verified 6. Follow-up speech for that calculation was not observed in the probe. The audio probe consumed 0.42 process CPU seconds and ended at 193.1 MiB RSS, including the SDK and signal processing libraries. These are single probe measurements. Subjective pronunciation, physical speaker interruption and steady-state HUD CPU/RAM remain unmeasured.

## Files touched

| Area | Project-relative files |
|---|---|
| Credential selection, storage and health | config/__init__.py, memory/config_manager.py, memory/memory_manager.py, jarvis_api/config.py, core/health_check.py, ui.py, requirements.txt |
| Existing action clients | actions/code_helper.py, actions/dev_agent.py, actions/file_processor.py |
| Live, text and tool execution | main.py, core/ai_multitier_engine.py, core/tool_registry.py |
| Language and follow-ups | core/intent_router.py, core/command_pipeline.py, agent/task_manager.py |
| Regression coverage and isolation | tests/test_phase1b.py, tools/phase1_test_runner.py |

## Later milestone specifications

These specifications supplement the existing master roadmap. Existing phase numbering and dependencies govern implementation.

| Work item | Integration and acceptance gate |
|---|---|
| College email and semester intelligence | Use the existing college intelligence service and Google Workspace OAuth. Keep the minimum mail permissions. Verify a rescheduled practical, an irrelevant promotion and a duplicate notice using fixtures. Carry sender provenance into the briefing. |
| Timetable and deadlines | Apply official dated exceptions to the semester timetable, preserve the base recurrence and distinguish an inferred date from a confirmed deadline. Test a room change, cancellation and timezone boundary. |
| Notes, PDF and PPT organization | Reuse the document attachment parser. Associate the course and source notice, preserve originals and deduplicate repeated attachments by content. Verify a revised slide deck remains distinguishable. |
| Assignment and exam reminders | Reuse the task board and reminders. Record due time and source, replace stale reminders on rescheduling and honour dismissal. Test duplicate notification suppression. |
| Mobile companion and incoming voice reminders | Pair a device explicitly, support revocation and route reminders only to the configured user. Require opt-in for urgent academic calls, deduplicate by notice and honour quiet hours. Test with a simulated recipient before physical acceptance. |
| Advanced memory | Extend existing memory records with source, retention preference and edit/delete controls. Verify a corrected fact replaces the old answer and credentials never enter a prompt or saved memory. |
| Windows and browser automation | Route through the existing registry and browser adapter. Verify the active target before input. Exercise cancellation, confirmation and ambiguous-window recovery. |
| Cybersecurity monitoring | Integrate read-only local security event summaries, source timestamps and deduplicated alerts. Test against synthetic defensive events and verify sensitive values are redacted. |
| Screen and camera intelligence | Reuse the existing capture providers and permission controls. Require explicit capture scope, visible activity and immediate stop. Verify device release and private-window exclusion. |
| Advanced workflows | Persist approved step boundaries and distinguish completed, failed and uncertain steps. Resume only eligible remaining steps. Test cancellation after one successful external action. |
| Holographic HUD | Bind existing PyQt6 indicators to verified provider and tool states. Preserve appearance, keyboard controls and responsiveness under reconnect and tool timeout. |
| Performance and final acceptance | Measure the same scripted Hindi, Hinglish and English turns before and after any voice change with user-approved audio comparison. Record first audio, interruption latency, reconnect time and process CPU/RAM. Require full regressions and physical-device evidence for each claimed live capability. |

## Regression evidence

The pre-change run discovered 1,382 tests. It recorded 1,381 passes and one Windows loopback connection abort in the 3D import test. The final full run passed 1,393 tests, including that case, with three warnings. The focused run passed 134 tests with one warning. The registry listed 73 tools. Evidence files are PHASE1_RUN_p1b_baseline.json, PHASE1_RUN_p1b_release_focus.json and PHASE1_RUN_p1b_release.json.

The isolated 100-dispatch probe averaged 0.825 ms before and 2.185 ms after. The final maximum was 18.843 ms. This is a local synthetic dispatch benchmark, separate from cloud inference and device latency.

The next acceptance step is a user-led listening and interruption test on the normal HUD, using the same Hindi, Hinglish and English phrases and everyday audio devices. Capture comparison audio only with separate permission.
