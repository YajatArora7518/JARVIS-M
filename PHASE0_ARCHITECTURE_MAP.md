# Phase 0 architecture map — 2026-11-17

## Phase 0.2 update — 2026-11-17

Personal capability expansion is proposed in PHASE02_PERSONAL_AI_ARCHITECTURE.md. Reuse the existing permission, memory, visual, voice, planner and HUD boundaries; no production architecture changed.
See PHASE02_FINAL_CLOSURE_REPORT.md and PHASE02_TEST_EVIDENCE_FINAL.json for current evidence and limitations. Earlier dated findings below remain historical.

Current HEAD: b2b8af1bb18303208574928df72952b349369e73. Dirty worktree preserved.
Existing Graphify report dated 2026-09-27 references 31034ce6: stale, useful only for navigation.

- main.py owns audio capture, Gemini Live connection, transcript routing and interruption events.
- main.py routes typed/transcribed commands through core/command_pipeline.py and core/intent_router.py; registry dispatch reaches actions modules.
- core/register_tools.py exposes lazy handlers through core/tool_registry.py; core/security.py classifies risk and gates high-risk operations.
- core/ai_multitier_engine.py attempts Ollama and configured fallback providers; core/local_stt.py lazily loads Faster-Whisper. core/tts_engine.py owns playback workers, generated speech and SAPI fallback.
- core/voice_foundation.py matches wake words AFTER transcription. It is not an acoustic wake-word detector.
- Search: web_search → providers → webpage extraction → web_research; sports_intelligence adds scoped records and conflict handling.
- Browser: browser_search/browser_intelligence → browser_automation CDP → Chrome pages. YouTube metadata/transcript helpers live in youtube_intelligence; browser frame capture is a distinct path.
- actions/visual_agent.py observes screens and executes visual actions; physical reliability remains unverified in this audit.
- agent/workflow_engine.py and agent/macros.py dispatch registered tools. memory contains profile/notes stores; core/context_retriever.py connects context to conversation.
- ui.py and assets implement HUD; jarvis_api exposes application control, backed by config hierarchy.

Public search signature remains web_search_structured(query, num_results=5, preferred_provider=None, force_refresh=False).
Configuration surfaces include config/__init__.py, config/runtime.json, config/search_preferences.json when present, config/api_keys.json, memory JSON and API environment variables. API values override environment/disk according to jarvis_api/config.py; do not assume all other modules share identical precedence.


## Phase 0.1 evidence addendum — 2026-11-17

Phase 0.1: source=test is telemetry context, not a dry-run boundary. Existing tests/conftest.py patches only browser search; command pipeline may still reach Windows/WhatsApp. Runtime registry closures were inspected without invoking actions.

