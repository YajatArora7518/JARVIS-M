# Phase 0.1 complete test-file matrix

## Phase 0.2 update — 2026-11-17

Historical matrix retained below. PHASE02_TEST_MATRIX.md supersedes the blanket 78-file blocked baseline with an actual attempt of every file and separate passed, failed/unresolved and guard-blocked counts.
See PHASE02_FINAL_CLOSURE_REPORT.md and PHASE02_TEST_EVIDENCE_FINAL.json for current evidence and limitations. Earlier dated findings below remain historical.

82 files accounted for by AST inspection of implementations, imports, fixture declarations and call sites. Counts below are test function definitions, NOT expanded pytest parameterized collection counts. Transitive dependency behavior and all mock coverage are not certified. Thus this inventory is complete at file level, but isolation assessment remains incomplete.

Network, desktop, messaging and file flags are conservative POSSIBLE/UNKNOWN for unreviewed transitive paths; they are not proven side effects. Four explicitly reviewed files use read-only/source or synthetic handlers. All other files require further isolation review and remain BLOCKED, rather than being declared unsafe solely by filename.

| Test file | Static count | Class | Network | Desktop/audio | Messaging | File/system mutation | Safe method | Actual status |
|---|---:|---|---|---|---|---|---|---|
| tests/regression/test_baseline_regression.py | 8 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_adaptive_intelligence.py | 9 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_addressing.py | 7 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_android_whatsapp_and_system_fixes.py | 9 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_app_first_whatsapp_routing.py | 9 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_app_registry.py | 16 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_assistant_api_controls.py | 3 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_assistant_controls.py | 17 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_assistant_repair.py | 18 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_browser_frame_capture_stage51.py | 1 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_browser_intelligence_stage4.py | 6 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_camera_access.py | 14 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_chrome_whatsapp_web_search.py | 11 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_communication.py | 3 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_companion_banter.py | 10 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_contextual_adaptive.py | 25 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_conversation_upgrade.py | 10 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_daily_companion.py | 23 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_daily_use_readiness.py | 3 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_dashboard_acceptance.py | 7 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_direct_action_execution_stage51.py | 6 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_extended_assistant_controls.py | 23 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_extended_browser_controls.py | 3 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_final_account_session.py | 6 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_final_integration.py | 3 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_google_chrome_session.py | 6 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_holographic_hud.py | 35 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_holographic_info_hud.py | 15 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_holographic_ui_replacement.py | 10 | SAFE AUTOMATED | Denied | None | None | Denied | In-memory audit guard; no conftest/plugins | Executed in 20-pass selection |
| tests/test_live_search_recovery.py | 14 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_memory_fallback.py | 4 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_model_3d.py | 15 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_model_3d_viewer.py | 1 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_natural_reply_voice.py | 3 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_non3d_recovery.py | 5 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_optimization_repairs.py | 23 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_package.py | 1 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_predictive_adaptive.py | 30 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_proactive_companion.py | 11 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_real_acceptance_repairs.py | 3 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_real_awareness.py | 23 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_real_startup.py | 1 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_real_voice_pipeline.py | 3 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_reference_upgrade.py | 19 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_runtime_glitches.py | 21 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_runtime_routing_fixes.py | 15 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_sdk.py | 1 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_search_preferences_stage22.py | 13 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_security.py | 1 | SAFE AUTOMATED | Denied | None | None | Denied | In-memory audit guard; no conftest/plugins | Executed in 20-pass selection |
| tests/test_security_confirmation.py | 5 | SAFE AUTOMATED | Denied | None | None | Denied | In-memory audit guard; no conftest/plugins | Executed in 20-pass selection |
| tests/test_server.py | 1 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_session_continuity.py | 8 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_single_execution_guarantee.py | 3 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_social_chat_browser.py | 3 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_source_grounding.py | 16 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_sports_intelligence_stage6.py | 15 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_sports_intelligence_stage611.py | 5 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_stage3_search_intelligence.py | 8 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_stage712_voice_acceptance_runner.py | 2 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_study_media_contacts.py | 39 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_telegram_cdp.py | 4 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_tools.py | 1 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_ultimate_awareness.py | 5 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_universal_app_launcher.py | 6 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_universal_control.py | 41 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_universal_desktop_control.py | 29 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_universal_social_automation.py | 9 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_voice.py | 2 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_voice_call_recovery.py | 7 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_voice_chat_parity.py | 32 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_voice_foundation_stage71.py | 4 | SAFE AUTOMATED | Denied | None | None | Denied | In-memory audit guard; no conftest/plugins | Executed in 20-pass selection |
| tests/test_web_automation.py | 15 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_web_first_master.py | 10 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_web_reliability.py | 10 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_web_search.py | 14 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_web_search_stage2.py | 17 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_whatsapp_delivery.py | 10 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_whatsapp_full_action_automation.py | 9 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_whatsapp_production_upgrade.py | 45 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_whatsapp_upgrade.py | 10 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_windows_whatsapp_desktop.py | 10 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |
| tests/test_youtube_stage5_intelligence.py | 8 | REQUIRES ISOLATION | Possible / unknown | Possible / unknown | Possible / unknown | Possible / unknown | Transitive path review + disposable environment required | BLOCKED: isolation not established |

## Per-file source evidence

### tests/regression/test_baseline_regression.py

Imports / dependency candidates: actions.chrome_profile, actions.college_mode, core.context_engine, core.register_tools, core.security, core.tool_registry, core.verification, json, memory.memory_manager, os, pathlib, sys, unittest.

Fixtures: none detected.

Relevant call sites (may include mocked calls): none detected.

### tests/test_adaptive_intelligence.py

Imports / dependency candidates: datetime, json, memory.adaptive_intelligence, os, pathlib, shutil, tempfile, unittest.

Fixtures: setUp, tearDown.

Relevant call sites (may include mocked calls): self.engine.record_tool_reflex, self.insights_file.write_text.

### tests/test_addressing.py

Imports / dependency candidates: actions.college_mode, actions.open_app, actions.telegram, actions.whatsapp, core.intent_router, pathlib, re, sys, unittest.

Fixtures: none detected.

Relevant call sites (may include mocked calls): open_app.

### tests/test_android_whatsapp_and_system_fixes.py

Imports / dependency candidates: actions.android_whatsapp_executor, actions.web_search, actions.web_search_providers, actions.windows_system_controller, core.command_pipeline, or_client, os, sys, unittest, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): client._call_with_fallback, execute_system_capability, open, patch, patch.dict, process_user_command, send_installed_android_whatsapp_message.

### tests/test_app_first_whatsapp_routing.py

Imports / dependency candidates: actions.app_registry, actions.open_app, actions.whatsapp, actions.whatsapp_automation, core.intent_router, pathlib, sys, unittest, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): mock_focus.assert_called_once, open_app_structured, parse_whatsapp_command, patch.

### tests/test_app_registry.py

Imports / dependency candidates: actions.app_registry, actions.open_app, core.security, pathlib, sys, unittest, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): open_app_structured, patch.

### tests/test_assistant_api_controls.py

Imports / dependency candidates: fastapi.testclient, jarvis_api.server, pytest, types, unittest.mock.

Fixtures: api.

Relevant call sites (may include mocked calls): assistant.call_tool.assert_called_once_with, assistant.execute.assert_called_once_with, assistant.execute.assert_not_called, client.post('/api/v1/execute', json={'command': 'calculate 3 * 7'}, headers=headers).json.

### tests/test_assistant_controls.py

Imports / dependency candidates: actions.browser_automation, actions.send_message, actions.universal_calls_sms, actions.whatsapp_automation, actions.whatsapp_desktop_visual, actions.windows_whatsapp_desktop_executor, agent.proactive_engine, asyncio, core.command_pipeline, core.tool_registry, datetime, main, pytest, threading, types, unittest.mock.

Fixtures: test_phone_call_requires_resolved_number_before_dispatch.

Relevant call sites (may include mocked calls): asyncio.run, call_state_machine.transition_to, dispatch.assert_not_called, engine.get_or_open_page, execute.assert_called_once_with, execute_visual, launch.assert_not_called, live._dispatch_voice_to_pipeline.assert_not_called, make_call, parse_whatsapp_command, paste.assert_not_called, patch, press.assert_not_called, process_user_command, send_message, windows_whatsapp_desktop_executor.execute_send_message.

### tests/test_assistant_repair.py

Imports / dependency candidates: actions.reminder, actions.social_chat, ast, asyncio, config, core.ai_multitier_engine, core.ai_policy, core.command_pipeline, core.intent_router, core.register_tools, core.reminder_parser, core.security, core.tool_registry, datetime, json, main, os, pytest, threading, time, types, unittest.mock, xml.etree.

Fixtures: none detected.

Relevant call sites (may include mocked calls): RuntimeError, Tool('attempt', '', {}, execute_func=lambda params: {'success': True, 'verified': False, 'message': 'Requested; status unknown'}).execute, Tool('broken', '', {}, execute_func=_lazy_tool('test', 'broken')).execute, Tool('broken', '', {}, execute_func=broken).execute, Tool('fail', '', {}, execute_func=lambda params: {'success': False, 'verified': False, 'message': 'Login required'}).execute, asyncio.run, calls.append, default_tool_registry.execute_tool, execute_social_chat, live._execute_tool, live._on_text_command, live.speak.assert_called_once_with, monkeypatch.delenv, monkeypatch.setenv, parse_social_command, patch, patch.dict, process.assert_called_once_with, process_user_command, run.

### tests/test_browser_frame_capture_stage51.py

Imports / dependency candidates: actions.browser_intelligence, asyncio, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): asyncio.run, patch.

### tests/test_browser_intelligence_stage4.py

Imports / dependency candidates: actions, actions.browser_intelligence, actions.fetch_webpage, asyncio, bs4, pytest.

Fixtures: none detected.

Relevant call sites (may include mocked calls): _execute, asyncio.run, monkeypatch.setattr.

### tests/test_camera_access.py

Imports / dependency candidates: actions.assistant_access, actions.camera_control, actions.screen_processor, agent.awareness.permissions, core.intent_router, io, json, pytest, types, ui, unittest.mock.

Fixtures: permissions.

Relevant call sites (may include mocked calls): (tmp_path / 'runtime.json').exists, RuntimeError, cap.release.assert_called_once, capture.assert_called_once, capture.assert_not_called, cloud.assert_not_called, continuous.assert_not_called, credentials.write_text, disable.assert_called_once, grant.assert_not_called, monkeypatch.setattr, patch, patch.object, path.write_text, runtime.read_text, runtime.write_text, ui._dispatch_command.assert_called_once_with, ui._hand_worker.stop.assert_called_once, ui._start_hand_tracker.assert_called_once, ui._start_hand_tracker.assert_not_called, ui.set_camera_active.assert_called_once_with.

### tests/test_chrome_whatsapp_web_search.py

Imports / dependency candidates: actions.chrome_profile, actions.open_app, actions.web_search, actions.whatsapp, core.intent_router, json, os, pathlib, sys, tempfile, unittest, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): mock_popen.assert_called_once, open_app_structured, open_url_in_chrome_profile, open_whatsapp_web_in_yajat_profile, patch, patch.dict, web.assert_called_once, web.assert_not_called.

### tests/test_communication.py

Imports / dependency candidates: actions.chrome_profile, actions.discord, actions.whatsapp, pathlib, sys.

Fixtures: none detected.

Relevant call sites (may include mocked calls): res_call.get, res_send.get, run_communication_tests.

### tests/test_companion_banter.py

Imports / dependency candidates: actions.screen_processor, agent.emotional_context, asyncio, core, core.command_pipeline, core.intent_router, json, main, pytest, threading, types, unittest.mock.

Fixtures: preferences.

Relevant call sites (may include mocked calls): asyncio.run, capture.assert_not_called, cloud.assert_not_called, execute.assert_not_called, live._execute_tool, monkeypatch.setattr, patch, preferences.write_text, process_user_command, style.handle_banter_command.

### tests/test_contextual_adaptive.py

Imports / dependency candidates: datetime, json, memory.adaptive_intelligence, pathlib, shutil, tempfile, threading, unittest.

Fixtures: setUp, tearDown.

Relevant call sites (may include mocked calls): self.engine.record_tool_reflex, self.engine.sequence_engine.record_sequence, self.insights_file.write_text.

### tests/test_conversation_upgrade.py

Imports / dependency candidates: asyncio, base64, collections, core.command_sequence, core.memory_commands, core.tts_engine, core.voice_conversation, main, memory.memory_manager, pytest, tests.test_runtime_glitches, threading, types, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): engine._on_notice_cb.assert_called_once, engine._sapi_voice.Speak.assert_not_called, engine._speak_natural, execute.assert_not_called, execute.reset_mock, execute_sequence, extract.assert_not_called, handle_memory_command, live._record_conversation_turn, live._request_voice_followup, patch, patch.object, run_packets.

### tests/test_daily_companion.py

Imports / dependency candidates: agent.ambient_orchestrator, agent.daily_planner, agent.emotional_context, agent.proactive_engine, agent.task_manager, asyncio, core.command_pipeline, core.conversation_style, datetime, json, main, pytest, threading, types, unittest.mock.

Fixtures: planner.

Relevant call sites (may include mocked calls): asyncio.run, call.kwargs.get, execute.assert_not_called, live._observe_companion_turn.assert_called_once_with, live._observe_companion_turn.assert_not_called, live.set_speaking, live.ui.write_log.assert_called_once_with, other.handle_command, patch, patch.object, path.write_text, planner.handle_command, process_user_command, reload.assert_called_once, runner.tick, save.assert_not_called.

### tests/test_daily_use_readiness.py

Imports / dependency candidates: actions.browser_automation, actions.chrome_profile, agent.awareness.calendar_provider, agent.awareness.camera_provider, agent.awareness.email_provider, agent.awareness.instagram_provider, agent.awareness.permissions, agent.awareness.screen_provider, agent.awareness.status_model, agent.awareness.whatsapp_provider, agent.context_engine, agent.proactive_engine, core.intent_router, unittest, unittest.mock.

Fixtures: setUp.

Relevant call sites (may include mocked calls): none detected.

### tests/test_dashboard_acceptance.py

Imports / dependency candidates: actions.application_launch_executor, actions.chrome_profile, actions.open_app, asyncio, json, os, pathlib, playwright.async_api, pytest, subprocess, sys, types, ui, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): asyncio.run, browser.close, callback, memory_path.write_text, open_app, open_app_structured, patch, patch.object, run, subprocess.run.

### tests/test_direct_action_execution_stage51.py

Imports / dependency candidates: actions.computer_settings, core.intent_router, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): patch, setter.assert_called_once_with, setter.assert_not_called.

### tests/test_extended_assistant_controls.py

Imports / dependency candidates: PIL, actions, actions.browser_automation, actions.discord_automation, actions.notification_engine, actions.reminder, actions.service_discovery, actions.social_actions, actions.universal_app_resolver, actions.universal_calls_sms, actions.whatsapp, actions.whatsapp_desktop_accessibility, actions.whatsapp_desktop_dom, actions.whatsapp_desktop_icons, actions.windows_whatsapp_desktop_executor, asyncio, concurrent.futures, core.command_pipeline, core.register_tools, core.security, core.tool_registry, main, pathlib, pytest, shlex, sys, types, unittest.mock.

Fixtures: aggregator.

Relevant call sites (may include mocked calls): (answer if action == 'answer' else end).invoke.assert_called_once, ConnectionError, Image.open, RuntimeError, asyncio.run, call.assert_called_once_with, click.assert_called_once_with, click.assert_not_called, color_call_button, connect.assert_awaited_once, discord_provider.call, execute_accessible_call, execute_call_control, execute_icon_call, execute_social_action, fallback.assert_not_called, getattr(universal_calls_sms, method), live._send_realtime, live.session.send_realtime_input.assert_awaited_once, monkeypatch.setattr, patch, patch.dict, patch.object, process_user_command, read.assert_not_called, run, send.assert_called_once_with, send_sms_message, shell.Popup.assert_called_once_with, tool.execute, voice.Speak.assert_called_once_with.

### tests/test_extended_browser_controls.py

Imports / dependency candidates: actions.chrome_profile, actions.social_actions, actions.whatsapp_desktop_dom, asyncio, playwright.async_api, pytest.

Fixtures: none detected.

Relevant call sites (may include mocked calls): asyncio.run, browser.close, callback, execute_desktop_page, execute_social_page.

### tests/test_final_account_session.py

Imports / dependency candidates: actions.browser_automation, actions.chrome_profile, agent.awareness.calendar_provider, agent.awareness.camera_provider, agent.awareness.email_provider, agent.awareness.instagram_provider, agent.awareness.permissions, agent.awareness.screen_provider, agent.awareness.status_model, agent.awareness.whatsapp_provider, agent.context_engine, agent.proactive_engine, unittest, unittest.mock.

Fixtures: setUp.

Relevant call sites (may include mocked calls): patch, patch.object.

### tests/test_final_integration.py

Imports / dependency candidates: actions.browser_automation, actions.chrome_profile, agent.awareness.calendar_provider, agent.awareness.camera_provider, agent.awareness.email_provider, agent.awareness.instagram_provider, agent.awareness.permissions, agent.awareness.screen_provider, agent.awareness.status_model, agent.awareness.whatsapp_provider, agent.context_engine, agent.proactive_engine, core.intent_router, unittest, unittest.mock.

Fixtures: setUp.

Relevant call sites (may include mocked calls): none detected.

### tests/test_google_chrome_session.py

Imports / dependency candidates: actions.browser_automation, actions.chrome_profile, agent.awareness.calendar_provider, agent.awareness.email_provider, agent.awareness.instagram_provider, agent.awareness.permissions, agent.awareness.status_model, agent.awareness.whatsapp_provider, agent.context_engine, unittest, unittest.mock.

Fixtures: setUp.

Relevant call sites (may include mocked calls): patch, patch.object.

### tests/test_holographic_hud.py

Imports / dependency candidates: os, pathlib, re, sys, unittest.

Fixtures: none detected.

Relevant call sites (may include mocked calls): none detected.

### tests/test_holographic_info_hud.py

Imports / dependency candidates: os, pathlib, sys, unittest.

Fixtures: none detected.

Relevant call sites (may include mocked calls): none detected.

### tests/test_holographic_ui_replacement.py

Imports / dependency candidates: os, pathlib, sys, unittest.

Fixtures: none detected.

Relevant call sites (may include mocked calls): none detected.

### tests/test_live_search_recovery.py

Imports / dependency candidates: actions.web_search, actions.web_search_providers, asyncio, base64, core.command_pipeline, core.intent_router, core.register_tools, main, pytest, tests.test_runtime_glitches, time, types, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): ConnectionError, RuntimeError, asyncio.run, live._execute_tool.assert_awaited_once, live.run, live.speak.assert_not_called, patch, patch.dict, process_user_command, run_packets.

### tests/test_memory_fallback.py

Imports / dependency candidates: memory.memory_manager, unittest, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): client.assert_not_called, mock_g_client.models.generate_content.assert_called_once, mock_genai.Client.assert_not_called, patch, provider.chat.assert_called_once.

### tests/test_model_3d.py

Imports / dependency candidates: actions.model_3d, core.command_pipeline, core.intent_router, core.study_documents, core.tool_registry, json, pytest, struct, unittest.mock, urllib.error, urllib.request.

Fixtures: studio.

Relevant call sites (may include mocked calls): (studio.STORE / 'studio.json').write_text, execute.assert_called_once_with, file.write_bytes, handle_attachment_command, mod._server.server_close, monkeypatch.setattr, opened.assert_called_once_with, patch, patch.object, process_user_command, request, request_headers.update, urllib.request.Request, urllib.request.urlopen.

### tests/test_model_3d_viewer.py

Imports / dependency candidates: actions.model_3d, pathlib, playwright.sync_api, pytest.

Fixtures: studio.

Relevant call sites (may include mocked calls): browser.close, mod._server.server_close, monkeypatch.setattr.

### tests/test_natural_reply_voice.py

Imports / dependency candidates: core.tts_engine, pytest, threading, types, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): client.aio.aclose.assert_awaited_once, client.aio.live.connect.assert_not_called, client.assert_not_called, engine._cloud_speech_loop.call_soon_threadsafe.assert_called_once_with, engine._speak_natural, engine._stop_requested.set, output.assert_not_called, output.return_value.__enter__.return_value.write.assert_called_once_with, output.return_value.__enter__.return_value.write.assert_not_called, patch.

### tests/test_non3d_recovery.py

Imports / dependency candidates: actions.fetch_webpage, actions.web_research, asyncio, json, pytest, requests, tests.test_runtime_glitches, tests.test_source_grounding, types, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): RuntimeError, asyncio.run, engine.is_speaking, engine.speak, live._execute_tool.assert_awaited_once_with, live.speak.assert_called_once_with, live.speak.assert_not_called, patch, requests.HTTPError, response.close.assert_called_once.

### tests/test_optimization_repairs.py

Imports / dependency candidates: actions.browser_automation, actions.browser_search, actions.contact_directory, actions.web_search, actions.youtube_browser, asyncio, concurrent.futures, core.study_documents, json, main, pytest, threading, types, unittest.mock.

Fixtures: directory, study.

Relevant call sites (may include mocked calls): RuntimeError, asyncio.run, client.write_text, engine._loop.call_soon_threadsafe, engine._loop.close, engine._loop.is_closed, engine._loop.is_running, engine.run, execute.assert_not_called, file.write_bytes, file.write_text, live._execute_tool, monkeypatch.setattr, parse_youtube_request, patch, patch.object, study.attachment_request, study.handle_attachment_command.

### tests/test_package.py

Imports / dependency candidates: jarvis_api, pathlib, sys.

Fixtures: none detected.

Relevant call sites (may include mocked calls): none detected.

### tests/test_predictive_adaptive.py

Imports / dependency candidates: datetime, json, memory.adaptive_intelligence, pathlib, shutil, tempfile, threading, unittest.

Fixtures: setUp, tearDown.

Relevant call sites (may include mocked calls): self.engine.routine_engine.record_routine_observation, self.engine.sequence_engine.record_sequence, self.engine.sequence_engine.record_suggestion_feedback, self.insights_file.write_text.

### tests/test_proactive_companion.py

Imports / dependency candidates: agent.ambient_orchestrator, agent.awareness.calendar_provider, agent.awareness.camera_provider, agent.awareness.email_provider, agent.awareness.instagram_provider, agent.awareness.permissions, agent.awareness.screen_provider, agent.awareness.whatsapp_provider, agent.context_engine, agent.proactive_engine, time, unittest.

Fixtures: setUp.

Relevant call sites (may include mocked calls): none detected.

### tests/test_real_acceptance_repairs.py

Imports / dependency candidates: actions.google_contacts_browser, actions.whatsapp_desktop_accessibility, actions.whatsapp_desktop_visual, pytest, threading, time, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): _execute_visual, calls.append, coro.close, monkeypatch.setattr, patch, patch.object, press.assert_called_once_with, press.assert_not_called, verify.assert_called_once_with.

### tests/test_real_awareness.py

Imports / dependency candidates: agent.ambient_orchestrator, agent.awareness.calendar_provider, agent.awareness.camera_provider, agent.awareness.email_provider, agent.awareness.instagram_provider, agent.awareness.permissions, agent.awareness.screen_provider, agent.awareness.whatsapp_provider, agent.context_engine, agent.proactive_engine, time, unittest.

Fixtures: setUp.

Relevant call sites (may include mocked calls): none detected.

### tests/test_real_startup.py

Imports / dependency candidates: PyQt6.QtCore, PyQt6.QtWidgets, os, sys, ui, unittest.

Fixtures: none detected.

Relevant call sites (may include mocked calls): win.close, win.deleteLater.

### tests/test_real_voice_pipeline.py

Imports / dependency candidates: agent.awareness.permissions, core.intent_router, sounddevice, unittest, unittest.mock.

Fixtures: setUp.

Relevant call sites (may include mocked calls): none detected.

### tests/test_reference_upgrade.py

Imports / dependency candidates: actions.chrome_profile, actions.computer_settings, agent.task_manager, agent.task_planner, asyncio, core, core.ai_multitier_engine, core.command_pipeline, core.intent_router, core.security, core.tool_registry, main, os, pathlib, playwright.async_api, pytest, types, ui, unittest.mock.

Fixtures: isolated_context.

Relevant call sites (may include mocked calls): RuntimeError, _handle_power_request, _parse_power_request, _run_power_action, asyncio.run, browser.close, callback.assert_called_once, execute.assert_called_once_with, execute.assert_not_called, manager.handle_natural_command, normalize_command_prefix, patch, patch.dict, patch.object, pipeline._handle_power_request, planner._dispatch_action, power.assert_not_called, process_user_command, run, security.set_confirmation_callback.

### tests/test_runtime_glitches.py

Imports / dependency candidates: actions.application_launch_executor, asyncio, collections, core.ollama_health_manager, core.tts_engine, main, pytest, queue, threading, types, ui, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): JarvisLive.set_speaking, RuntimeError, asyncio.run, call.kwargs.get, engine._on_start_cb.assert_not_called, engine._sapi_voice.Speak.assert_not_called, engine._speak_natural, engine._speak_natural.assert_not_called, engine.speak, factory.assert_called_once, factory.assert_not_called, focus.assert_not_called, launch.assert_called_once, live._execute_tool.assert_awaited_once_with, live._voice_requires_pipeline.assert_called_once_with, live.run, live.set_speaking.assert_called_once_with, live.set_speaking.assert_not_called, live.speak.assert_called_once_with, live.speak.assert_not_called, live.ui.set_state.assert_called_once_with, manager._run_check, patch, patch.object, run_packets, sleep.assert_not_called, window.chat_panel.append_message.assert_called_once_with, window.hud.appendChat.assert_called_once_with, window.hud.setResponse.assert_not_called, worker.assert_called_once, worker.call_args.kwargs['target'].

### tests/test_runtime_routing_fixes.py

Imports / dependency candidates: actions.computer_control, actions.open_app, actions.screen_processor, actions.windows_whatsapp_desktop_executor, core.command_pipeline, core.intent_router, core.register_tools, core.safe_calculator, core.tool_registry, unittest, unittest.mock.

Fixtures: setUp.

Relevant call sites (may include mocked calls): callable, default_tool_registry.execute_tool, open_app, open_app_structured, patch, patch.object, process_user_command.

### tests/test_sdk.py

Imports / dependency candidates: jarvis_api, pathlib, sys.

Fixtures: none detected.

Relevant call sites (may include mocked calls): jarvis.call_tool, jarvis.delete_memory.

### tests/test_search_preferences_stage22.py

Imports / dependency candidates: actions, actions.web_search, core.intent_router, core.register_tools, inspect, json, pytest.

Fixtures: none detected.

Relevant call sites (may include mocked calls): callable, calls.append, monkeypatch.setattr, prefs._CONFIG.write_text.

### tests/test_security.py

Imports / dependency candidates: core.security, core.tool_registry, pathlib, sys.

Fixtures: none detected.

Relevant call sites (may include mocked calls): registry.execute_tool.

### tests/test_security_confirmation.py

Imports / dependency candidates: core.security, unittest, unittest.mock.

Fixtures: setUp.

Relevant call sites (may include mocked calls): mock_cb.assert_called_once, mock_cb.assert_not_called, self.security.set_confirmation_callback.

### tests/test_server.py

Imports / dependency candidates: jarvis_api.client, jarvis_api.server, pathlib, sys.

Fixtures: none detected.

Relevant call sites (may include mocked calls): none detected.

### tests/test_session_continuity.py

Imports / dependency candidates: asyncio, base64, core.command_pipeline, main, pytest, tests.test_runtime_glitches, threading, types, unittest.mock.

Fixtures: clean_context.

Relevant call sites (may include mocked calls): asyncio.run, device.return_value.__enter__.return_value.write.assert_called_once, engine._speak_generated, live._execute_tool, live._record_conversation_turn, live.tts_engine.stop.assert_not_called, patch, pipeline.assert_called_once_with, power.assert_called_once_with, power.assert_not_called, process_user_command, run_packets, tts.stop.assert_called_once.

### tests/test_single_execution_guarantee.py

Imports / dependency candidates: core.command_pipeline, pathlib, sys, unittest.

Fixtures: none detected.

Relevant call sites (may include mocked calls): process_user_command.

### tests/test_social_chat_browser.py

Imports / dependency candidates: actions.chrome_profile, actions.discord_automation, actions.social_chat, actions.whatsapp_desktop_dom, asyncio, playwright.async_api, pytest.

Fixtures: none detected.

Relevant call sites (may include mocked calls): asyncio.run, browser.close, context.close, execute, execute_desktop_page, execute_discord_control, execute_social_chat, page.get_by_role('button', name='Disconnect').count, run.

### tests/test_source_grounding.py

Imports / dependency candidates: actions.fetch_webpage, actions.screen_processor, actions.web_research, actions.web_search, actions.web_search_providers, asyncio, core.intent_router, core.tool_registry, datetime, json, main, pytest, tests.test_runtime_glitches, threading, types, ui, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): JarvisLive._execute_tool, RuntimeError, asyncio.run, brain.generate_response.assert_not_called, client.models.generate_content.assert_not_called, fetch.assert_called_once, get.assert_called_once, live._dispatch_voice_to_pipeline.assert_not_called, live.speak.assert_called_once_with, patch, request.get, request['event'].is_set, run_packets, window.hide.assert_called_once, window.showMaximized.assert_called_once.

### tests/test_sports_intelligence_stage6.py

Imports / dependency candidates: actions.sports_intelligence, core.intent_router.

Fixtures: none detected.

Relevant call sites (may include mocked calls): none detected.

### tests/test_sports_intelligence_stage611.py

Imports / dependency candidates: actions.sports_intelligence.

Fixtures: none detected.

Relevant call sites (may include mocked calls): none detected.

### tests/test_stage3_search_intelligence.py

Imports / dependency candidates: actions, actions.fetch_webpage, actions.web_research, actions.web_search, actions.web_search_providers, bs4, core.intent_router, pytest, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): google.assert_not_called, monkeypatch.setattr, patch, patch.dict, serper.assert_not_called.

### tests/test_stage712_voice_acceptance_runner.py

Imports / dependency candidates: tools.stage7_1_2_voice_acceptance.

Fixtures: none detected.

Relevant call sites (may include mocked calls): monkeypatch.setattr.

### tests/test_study_media_contacts.py

Imports / dependency candidates: actions.browser_automation, actions.browser_search, actions.contact_directory, actions.google_contacts_browser, actions.web_search, actions.windows_whatsapp_desktop_executor, actions.youtube_browser, actions.youtube_video, asyncio, core.command_pipeline, core.command_sequence, core.important_contact_watcher, core.intent_router, core.study_documents, json, main, pptx, pptx.util, pytest, threading, types, unittest.mock.

Fixtures: directory, attachment.

Relevant call sites (may include mocked calls): RuntimeError, analyze.assert_not_called, asyncio.run, attachment.handle_attachment_command, browser.assert_called_once, directory.CLIENT.write_text, engine.run, execute.assert_not_called, file.write_bytes, file.write_text, future.cancel.assert_called_once, handle_attachment_command, live._on_text_command, live.ui.set_state.assert_called_once_with, monkeypatch.setattr, page.get_by_role.assert_not_called, patch, patch.dict, patch.object, process_user_command, read.call_args.args[0]['file_path'].endswith, study.assert_called_once.

### tests/test_telegram_cdp.py

Imports / dependency candidates: actions.telegram_automation, unittest, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): mock_chrome.assert_called_once, patch.

### tests/test_tools.py

Imports / dependency candidates: core.security, core.tool_registry, pathlib, sys.

Fixtures: none detected.

Relevant call sites (may include mocked calls): reg.execute_tool.

### tests/test_ultimate_awareness.py

Imports / dependency candidates: agent.awareness.calendar_provider, agent.awareness.camera_provider, agent.awareness.email_provider, agent.awareness.instagram_provider, agent.awareness.permissions, agent.awareness.screen_provider, agent.awareness.status_model, agent.awareness.whatsapp_provider, agent.context_engine, agent.proactive_engine, unittest, unittest.mock.

Fixtures: setUp.

Relevant call sites (may include mocked calls): none detected.

### tests/test_universal_app_launcher.py

Imports / dependency candidates: actions.application_launch_executor, actions.open_app, actions.universal_app_resolver, core.command_pipeline, core.intent_router, os, pathlib, sys, unittest.

Fixtures: none detected.

Relevant call sites (may include mocked calls): open_app_structured, process_user_command.

### tests/test_universal_control.py

Imports / dependency candidates: actions.app_first_routing, actions.app_registry, actions.discord_automation, actions.mic_control, actions.social_platform_resolver, core.command_pipeline, core.important_contact_watcher, core.intent_router, core.ollama_provider, core.register_tools, core.security, core.tool_registry, main, os, pathlib, sys, time, unittest, unittest.mock.

Fixtures: setUp.

Relevant call sites (may include mocked calls): default_important_watcher.remove_important_contact, discord_provider.disconnect_voice, discord_provider.send_message, handle_mic_command, live.set_speaking, patch, process_user_command.

### tests/test_universal_desktop_control.py

Imports / dependency candidates: actions.app_registry, actions.mic_control, actions.system_telemetry, core.command_pipeline, pathlib, time, typing, ui, unittest.

Fixtures: setUp.

Relevant call sites (may include mocked calls): handle_mic_command, process_user_command.

### tests/test_universal_social_automation.py

Imports / dependency candidates: actions.mobile_pc_gateway, actions.notification_engine, actions.service_discovery, actions.social_actions, actions.universal_calls_sms, actions.universal_messaging, core.intent_router, core.register_tools, core.tool_registry, pathlib, sys, unittest.

Fixtures: none detected.

Relevant call sites (may include mocked calls): execute_social_action, get_unified_connection_status, res_send.get, send_universal_message.

### tests/test_voice.py

Imports / dependency candidates: actions.desktop_shortcut, main, pathlib, sys, threading, time.

Fixtures: none detected.

Relevant call sites (may include mocked calls): jarvis.set_speaking.

### tests/test_voice_call_recovery.py

Imports / dependency candidates: actions.whatsapp_desktop_icons, actions.youtube_browser, asyncio, core.tts_engine, datetime, email.utils, httpx, pytest, tests.test_runtime_glitches, types, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): asyncio.run, click.assert_called_once_with, engine._sapi_voice.Speak.assert_not_called, engine._speak_natural, engine.speak, execute_icon_call, factory.assert_called_once, factory.assert_not_called, httpx.Request, patch, patch.object, primary.assert_called_once, primary.assert_not_called.

### tests/test_voice_chat_parity.py

Imports / dependency candidates: actions.chrome_profile, actions.social_chat, actions.whatsapp_desktop_visual, asyncio, core, core.command_pipeline, core.intent_router, core.tool_registry, json, main, pathlib, playwright.async_api, pytest, threading, types, unittest.mock.

Fixtures: isolated_context.

Relevant call sites (may include mocked calls): RuntimeError, _execute_visual, asyncio.run, browser.close, call, call.assert_called_once_with, command_pipeline._collect_send_details, execute.assert_called_once_with, execute.assert_not_called, execute_social_chat, execute_visual, initialize.assert_called_once, live._dispatch_voice_to_pipeline.assert_not_called, live._execute_text_command, live._execute_tool, live._execute_tool.assert_awaited_once_with, live._on_text_command, live._send_realtime, live.audio_in_queue.put_nowait.assert_called_once_with, live.speak.assert_called_once_with, live.tts_engine.barge_in_stop.assert_called_once, live.ui.set_state.assert_called_once_with, live.ui.write_log.assert_called_once_with, parse_social_command, patch, press.assert_not_called, process_user_command, run, search_results.click_line.assert_called_once_with.

### tests/test_voice_foundation_stage71.py

Imports / dependency candidates: core.voice_foundation.

Fixtures: none detected.

Relevant call sites (may include mocked calls): none detected.

### tests/test_web_automation.py

Imports / dependency candidates: actions.chrome_profile, actions.college_schedule, actions.instagram_automation, actions.telegram_automation, actions.web_search, actions.whatsapp_automation, core.intent_router, datetime, unittest, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): patch, whatsapp_make_call, whatsapp_send_message.

### tests/test_web_first_master.py

Imports / dependency candidates: actions.chrome_profile, actions.open_app, actions.telegram, actions.web_registry, actions.web_search, actions.whatsapp, core.intent_router, json, os, pathlib, sys, unittest, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): mock_popen.assert_called_once, open_app_structured, open_url_in_yajat_chrome, open_website_in_yajat_profile, patch.

### tests/test_web_reliability.py

Imports / dependency candidates: actions.fetch_webpage, actions.web_research, actions.web_search, bs4, json, pytest, tests.test_source_grounding, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): answer.call_args.args[1]['results'][0]['url'].endswith, brain.assert_not_called, patch.

### tests/test_web_search.py

Imports / dependency candidates: actions.fetch_webpage, actions.web_search, actions.web_search_providers, core.register_tools, core.tool_registry, pathlib, sys, unittest, unittest.mock.

Fixtures: setUp.

Relevant call sites (may include mocked calls): patch.

### tests/test_web_search_stage2.py

Imports / dependency candidates: actions.web_search, actions.web_search_providers, core.register_tools, os, requests, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): answer.assert_not_called, get.assert_not_called, patch, patch.dict, post.assert_not_called.

### tests/test_whatsapp_delivery.py

Imports / dependency candidates: actions.whatsapp, actions.whatsapp_automation, asyncio, pathlib, sys, unittest, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): _async_whatsapp_send, asyncio.run, patch, whatsapp_send_message.

### tests/test_whatsapp_full_action_automation.py

Imports / dependency candidates: actions.open_app, actions.whatsapp, actions.whatsapp_automation, asyncio, core.intent_router, core.register_tools, core.tool_registry, pathlib, sys, unittest, unittest.mock.

Fixtures: setUp.

Relevant call sites (may include mocked calls): asyncio.run, call_res.get, default_tool_registry.execute_tool, patch, vcall_res.get, whatsapp_make_call, whatsapp_open_chat, whatsapp_send_message.

### tests/test_whatsapp_production_upgrade.py

Imports / dependency candidates: actions.whatsapp, actions.whatsapp_automation, actions.windows_whatsapp_desktop_executor, core.command_pipeline, core.intent_router, core.tool_registry, core.verification, os, re, sys, unittest, unittest.mock.

Fixtures: setUp.

Relevant call sites (may include mocked calls): execute.assert_not_called, parse_whatsapp_command, patch, process_user_command.

### tests/test_whatsapp_upgrade.py

Imports / dependency candidates: actions.send_message, actions.whatsapp, actions.whatsapp_automation, core.intent_router, json, time, unittest, unittest.mock.

Fixtures: setUp, tearDown.

Relevant call sites (may include mocked calls): mock_reply.assert_called_once, mock_reply.assert_not_called, mock_whatsapp.assert_called_once_with, patch, send_message, whatsapp_make_call, whatsapp_send_message.

### tests/test_windows_whatsapp_desktop.py

Imports / dependency candidates: actions.universal_messaging, actions.windows_whatsapp_desktop_executor, core.command_pipeline, os, sys, unittest, unittest.mock.

Fixtures: setUp.

Relevant call sites (may include mocked calls): call_state_machine.transition_to, focus_running_whatsapp, is_whatsapp_user_action_requested, mock_launch.assert_not_called, patch, process_user_command, send_universal_message, send_windows_whatsapp_desktop_message, set_whatsapp_user_action_requested, windows_whatsapp_desktop_executor.detect_incoming_call, windows_whatsapp_desktop_executor.execute_answer_call, windows_whatsapp_desktop_executor.execute_decline_call, windows_whatsapp_desktop_executor.execute_end_call, windows_whatsapp_desktop_executor.execute_send_message, windows_whatsapp_desktop_executor.execute_video_call, windows_whatsapp_desktop_executor.execute_voice_call.

### tests/test_youtube_stage5_intelligence.py

Imports / dependency candidates: actions, actions.youtube_intelligence, actions.youtube_video, asyncio, core.register_tools, types, unittest.mock.

Fixtures: none detected.

Relevant call sites (may include mocked calls): callable, monkeypatch.setattr, patch, request.assert_not_called.

## Exact successful in-memory runner

```powershell
@'
import os,sys
os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD']='1'
sys.dont_write_bytecode=True
import pytest

def guard(event,args):
 if event in ('socket.connect','socket.bind','subprocess.Popen','os.system','ctypes.dlopen','os.remove','os.rename','os.rmdir','os.mkdir'):
  raise PermissionError('PHASE01_DENIED:'+event)
 if event=='open':
  flags=args[2] if len(args)>2 else 0
  if isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
   raise PermissionError('PHASE01_DENIED:file_write')
sys.addaudithook(guard)
raise SystemExit(pytest.main(['-q','--capture=sys','--noconftest','-p','no:cacheprovider','-p','no:logging','tests/test_voice_foundation_stage71.py','tests/test_holographic_ui_replacement.py','tests/test_security.py','tests/test_security_confirmation.py']))
'@ | python -B -
```

Exit 0; 20 passed, 0 failed, 0 skipped, 1 warning, pytest duration 0.58s. No guard file created; guard lifetime ended with child interpreter. Audit hooks are defense in depth for these reviewed pure tests, not a complete OS sandbox for arbitrary native extensions.

Two preliminary startup attempts exited 1 before collection: FD capture attempted tempfile creation (FileNotFoundError); sys capture still attempted logging file creation (PermissionError PHASE01_DENIED:file_write). Disabling cache/logging and automatic plugins plus sys capture allowed execution. These attempts contribute zero tests and are not application regressions.

