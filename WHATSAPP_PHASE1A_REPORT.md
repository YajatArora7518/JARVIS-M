# WhatsApp Phase 1A repair report

Date: 2026-11-20. Status: PARTIAL: live sending and calling have not been authorized or tested.

## Diagnosis

- Required contact validation ran before the registered wrappers could extract the contact from the query.
- Desktop search and exact-contact failures originate in the OCR-based `execute_visual` path; the installed app exposes no accessibility tree to the inspection tool on this machine. Layout, OCR and signed-in state affect reliability.
- Native call failure occurs when UIA and icon detection cannot identify a unique control; the existing icon template was dark-theme only while this installation uses the light theme.
- `WhatsApp: NOT CONFIGURED` referred to the optional WhatsApp Cloud API, not the installed app.

## Changes

Call recipient extraction and required parameter normalization preserve existing schemas. Capability questions, missing contacts, ambiguous contacts, cancellation, and own-phone requests do not trigger calls. Calls and messages use explicit confirmation and exact target details. Directory normalization and conservative fuzzy suggestions never choose a recipient automatically. Sending and calling are serialized; cancellation is checked before external input. Call phases distinguish UI activity from peer connection. Web fallback uses an existing authenticated controlled tab and only falls back before an uncertain native attempt. Tick status distinguishes sent, delivered and read. The optional cloud provider is labeled separately. Existing desktop-first behavior remains; an authenticated Web fallback may be used only when native controls are unavailable before an attempt.

Files: actions/contact_directory.py, actions/whatsapp.py, actions/whatsapp_automation.py, actions/whatsapp_desktop_accessibility.py, actions/whatsapp_desktop_dom.py, actions/whatsapp_desktop_icons.py, actions/whatsapp_desktop_visual.py, actions/windows_whatsapp_desktop_executor.py, actions/universal_messaging.py, core/command_pipeline.py, core/health_check.py, core/intent_router.py, core/security.py, core/tool_registry.py, tests/test_whatsapp_phase1a.py, tests/test_extended_assistant_controls.py, tests/test_voice_chat_parity.py, tests/test_windows_whatsapp_desktop.py, tests/test_whatsapp_upgrade.py.

## Evidence

Baseline: 122 focused tests passed. After changes: 225 focused tests passed in PHASE1_RUN_whatsapp_1a_retest.json. Previous full run: 1,369 passed and 3 failed because positive tests lacked newly required synthetic confirmation; those tests passed in the focused retest after explicitly supplying confirmation. Full repeat: 1,372 passed, zero failed, three warnings (PHASE1_RUN_whatsapp_1a_full2.json). This is the tests/ suite, not a live-device acceptance run. Registry is checked by the focused suite. No real message or call was made.

The signed-in desktop app and visible voice/video icons were inspected. The native accessibility tree was unavailable. Real contact search, sending, actual call ringing/connection, video calling, and Web call support remain unverified. Video icon-only native operation may remain unsupported; manually use the verified chat if controls are unavailable. No claim of zero regression or live delivery is made.

Backup: ../WHATSAPP_1A_checkpoint_20261120_131743.zip. Earlier College Intelligence changes remain incomplete and outside this phase.
