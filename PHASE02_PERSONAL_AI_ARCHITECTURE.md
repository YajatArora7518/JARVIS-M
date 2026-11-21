# Personal JARVIS architecture proposal — Phase 0.2

PROPOSAL ONLY. No production implementation authorized or performed.

Extend existing core/security.py, agent/awareness/permissions.py and registry; do not create a parallel authority system. Map READ to scoped passive access, NORMAL to reversible app/browser commands, SENSITIVE to explicit camera/microphone/screen/private-file grants, HIGH RISK to per-action confirmed deletion, calls, messages, installs and security changes. Existing MEDIUM messaging classification needs an approved migration. A broker decision should carry operation, resource scope, expiry, consent evidence and revocation generation; check before execution and at each long-running capture/automation step. Revocation/global stop cancels queued work and releases devices. Never treat a stored grant as consent for arbitrary consequential operations.

Memory: reuse personal_profile, notes_manager, memory_manager and context retrieval. Existing fields track provenance, confidence and confirmation; add onboarding fields in an approved phase with birthday/DOB UNSET unless explicitly supplied. Separate saved facts, inferred suggestions and temporary context. Provide category toggles, inspect/edit/export/delete and retention controls through existing tools/HUD. Evaluate Windows-supported encryption with recovery/export before migration; current JSON storage is not established as encrypted. Never mine browser history/private files to populate profile.

Screen: reuse visual_agent and awareness/screen_provider. Default off, command-scoped screenshot first. Continuous mode requires explicit opt-in, capture frequency, app exclusions, visible HUD indicator and immediate stop. Sensitive windows excluded by default; no persistent frames by default. Minimize the region/frame sent to cloud providers and disclose cloud transfer. Approved OCR only; no OCR installation now.

Camera: reuse camera_control and awareness/camera_provider. Permission → visible activation → capture → bounded analysis → release; explicit stop must revoke ongoing capture. No storage without a user request, no identity recognition or sensitive inference. Device disconnect must stop and show an error.

Mood: reuse emotional_context and conversation style. Prefer explicit statements; tentative delivery/expression observations require opt-in and uncertainty. Never diagnose, infer private traits or store mood assessments by default. Camera on does not automatically consent to emotion analysis.

Planning: use existing planner/task_planner/workflow_engine and invoke_tool. Plan records expected outcome, tools, permissions, evidence and cancellation checkpoints. Preview sensitive operations; ordinary authorized reversible operations proceed. Fix success propagation before allowing autonomous workflows.

Voice: retain Gemini Live, Faster-Whisper, TTS and main.py state contracts. Distinguish transcript prefix matching from acoustic wake detection and TTS cancellation from physical barge-in. Require real multilingual speech and device-recovery acceptance separately.

HUD: extend existing PyQt6/HTML bridge with listening/thinking/speaking/tool/provider, camera/screen active, permission, confirmation, memory retrieval and error states. Global stop must use the same cancellation path as voice stop. Permission grants and recent action summaries must be inspectable without exposing secrets.

Required future permissions: explicit grants for microphone, camera, continuous screen awareness, selected personal-file scopes, memory categories and cloud transmission; per-action confirmation for high-risk operations. This audit grants none of them.

