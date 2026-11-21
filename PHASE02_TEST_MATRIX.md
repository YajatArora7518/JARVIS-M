# Phase 0.2 execution matrix

All 82 files attempted in disposable copies. Final run only; initial harness run excluded to avoid double counting. Secret/config/memory JSON not copied. Existing assertions unchanged. Guards deny external IO; native dependencies may fail import. Blocked outcomes are not production failures. Counts exclude uncollected cases and partial timeout runs.

| File | Static definitions | Collected | Passed | Failed/unresolved | Guard blocked | Skipped | Exit | Seconds |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| tests/regression/test_baseline_regression.py | 8 | 8 | 6 | 2 | 0 | 0 | 1 | 1.475 |
| tests/test_adaptive_intelligence.py | 9 | 9 | 9 | 0 | 0 | 0 | 0 | 3.727 |
| tests/test_addressing.py | 7 | 7 | 4 | 2 | 1 | 0 | 1 | 9.204 |
| tests/test_android_whatsapp_and_system_fixes.py | 9 | 9 | 7 | 2 | 0 | 0 | 1 | 7.663 |
| tests/test_app_first_whatsapp_routing.py | 9 | 9 | 2 | 2 | 5 | 0 | 1 | 2.459 |
| tests/test_app_registry.py | 16 | 16 | 12 | 4 | 0 | 0 | 1 | 15.528 |
| tests/test_assistant_api_controls.py | 3 | 0 | 0 | 0 | 0 | 0 | 2 | 2.461 |
| tests/test_assistant_controls.py | 17 | 31 | 7 | 2 | 22 | 0 | 1 | 5.513 |
| tests/test_assistant_repair.py | 18 | 44 | 33 | 0 | 11 | 0 | 1 | 11.135 |
| tests/test_browser_frame_capture_stage51.py | 1 | 1 | 0 | 1 | 0 | 0 | 1 | 1.874 |
| tests/test_browser_intelligence_stage4.py | 6 | 9 | 8 | 0 | 1 | 0 | 1 | 2.158 |
| tests/test_camera_access.py | 14 | 18 | 8 | 5 | 5 | 0 | 1 | 3.519 |
| tests/test_chrome_whatsapp_web_search.py | 11 | 11 | 6 | 5 | 0 | 0 | 1 | 2.312 |
| tests/test_communication.py | 3 | 3 | 3 | 0 | 0 | 0 | 0 | 1.652 |
| tests/test_companion_banter.py | 10 | 29 | 20 | 0 | 9 | 0 | 1 | 3.12 |
| tests/test_contextual_adaptive.py | 25 | 25 | 25 | 0 | 0 | 0 | 0 | 9.971 |
| tests/test_conversation_upgrade.py | 10 | 13 | 8 | 0 | 5 | 0 | 1 | 3.755 |
| tests/test_daily_companion.py | 23 | 37 | 31 | 0 | 6 | 0 | 1 | 4.424 |
| tests/test_daily_use_readiness.py | 3 | 0 | 0 | 0 | 0 | 0 | 2 | 1.655 |
| tests/test_dashboard_acceptance.py | 7 | 10 | 4 | 0 | 6 | 0 | 1 | 2.924 |
| tests/test_direct_action_execution_stage51.py | 6 | 6 | 4 | 2 | 0 | 0 | 1 | 1.831 |
| tests/test_extended_assistant_controls.py | 23 | 35 | 21 | 4 | 10 | 0 | 1 | 5.187 |
| tests/test_extended_browser_controls.py | 3 | 4 | 0 | 0 | 4 | 0 | 1 | 1.768 |
| tests/test_final_account_session.py | 6 | 0 | 0 | 0 | 0 | 0 | 2 | 1.723 |
| tests/test_final_integration.py | 3 | 0 | 0 | 0 | 0 | 0 | 2 | 1.777 |
| tests/test_google_chrome_session.py | 6 | 0 | 0 | 0 | 0 | 0 | 2 | 1.905 |
| tests/test_holographic_hud.py | 35 | 35 | 35 | 0 | 0 | 0 | 0 | 1.254 |
| tests/test_holographic_info_hud.py | 15 | 15 | 15 | 0 | 0 | 0 | 0 | 1.182 |
| tests/test_holographic_ui_replacement.py | 10 | 10 | 10 | 0 | 0 | 0 | 0 | 1.319 |
| tests/test_live_search_recovery.py | 14 | 29 | 23 | 0 | 6 | 0 | 1 | 5.223 |
| tests/test_memory_fallback.py | 4 | 4 | 2 | 1 | 1 | 0 | 1 | 2.941 |
| tests/test_model_3d.py | 15 | 32 | 22 | 4 | 6 | 0 | 1 | 3.49 |
| tests/test_model_3d_viewer.py | 1 | 1 | 0 | 1 | 0 | 0 | 1 | 1.576 |
| tests/test_natural_reply_voice.py | 3 | 8 | 1 | 6 | 1 | 0 | 1 | 3.522 |
| tests/test_non3d_recovery.py | 5 | 17 | 9 | 0 | 8 | 0 | 1 | 4.284 |
| tests/test_optimization_repairs.py | 23 | 0 | 0 | 0 | 0 | 0 | None | 25.037 |
| tests/test_package.py | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 1.189 |
| tests/test_predictive_adaptive.py | 30 | 30 | 30 | 0 | 0 | 0 | 0 | 15.802 |
| tests/test_proactive_companion.py | 11 | 0 | 0 | 0 | 0 | 0 | 2 | 1.261 |
| tests/test_real_acceptance_repairs.py | 3 | 4 | 1 | 3 | 0 | 0 | 1 | 1.856 |
| tests/test_real_awareness.py | 23 | 0 | 0 | 0 | 0 | 0 | 2 | 1.214 |
| tests/test_real_startup.py | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 3.441 |
| tests/test_real_voice_pipeline.py | 3 | 0 | 0 | 0 | 0 | 0 | 2 | 1.187 |
| tests/test_reference_upgrade.py | 19 | 41 | 34 | 0 | 7 | 0 | 1 | 5.111 |
| tests/test_runtime_glitches.py | 21 | 39 | 8 | 2 | 29 | 0 | 1 | 11.079 |
| tests/test_runtime_routing_fixes.py | 15 | 0 | 0 | 0 | 0 | 0 | 2 | 1.893 |
| tests/test_sdk.py | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 2.075 |
| tests/test_search_preferences_stage22.py | 13 | 16 | 16 | 0 | 0 | 0 | 0 | 3.435 |
| tests/test_security.py | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 1.021 |
| tests/test_security_confirmation.py | 5 | 5 | 5 | 0 | 0 | 0 | 0 | 0.898 |
| tests/test_server.py | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 2.517 |
| tests/test_session_continuity.py | 8 | 16 | 8 | 0 | 8 | 0 | 1 | 4.849 |
| tests/test_single_execution_guarantee.py | 3 | 3 | 1 | 1 | 1 | 0 | 1 | 2.28 |
| tests/test_social_chat_browser.py | 3 | 5 | 0 | 0 | 5 | 0 | 1 | 2.191 |
| tests/test_source_grounding.py | 16 | 41 | 27 | 0 | 14 | 0 | 1 | 4.708 |
| tests/test_sports_intelligence_stage6.py | 15 | 15 | 15 | 0 | 0 | 0 | 0 | 1.383 |
| tests/test_sports_intelligence_stage611.py | 5 | 5 | 5 | 0 | 0 | 0 | 0 | 0.963 |
| tests/test_stage3_search_intelligence.py | 8 | 11 | 11 | 0 | 0 | 0 | 0 | 1.992 |
| tests/test_stage712_voice_acceptance_runner.py | 2 | 0 | 0 | 0 | 0 | 0 | 2 | 1.428 |
| tests/test_study_media_contacts.py | 39 | 47 | 36 | 1 | 10 | 0 | 1 | 6.785 |
| tests/test_telegram_cdp.py | 4 | 4 | 4 | 0 | 0 | 0 | 0 | 1.262 |
| tests/test_tools.py | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 0.877 |
| tests/test_ultimate_awareness.py | 5 | 0 | 0 | 0 | 0 | 0 | 2 | 1.189 |
| tests/test_universal_app_launcher.py | 6 | 6 | 4 | 2 | 0 | 0 | 1 | 19.793 |
| tests/test_universal_control.py | 41 | 41 | 25 | 14 | 2 | 0 | 1 | 4.363 |
| tests/test_universal_desktop_control.py | 29 | 0 | 0 | 0 | 0 | 0 | 2 | 1.657 |
| tests/test_universal_social_automation.py | 9 | 9 | 6 | 3 | 0 | 0 | 1 | 2.179 |
| tests/test_voice.py | 2 | 2 | 2 | 0 | 0 | 0 | 0 | 1.112 |
| tests/test_voice_call_recovery.py | 7 | 0 | 0 | 0 | 0 | 0 | 2 | 1.576 |
| tests/test_voice_chat_parity.py | 32 | 73 | 36 | 2 | 35 | 0 | 1 | 9.826 |
| tests/test_voice_foundation_stage71.py | 4 | 4 | 4 | 0 | 0 | 0 | 0 | 0.953 |
| tests/test_web_automation.py | 15 | 15 | 8 | 2 | 5 | 0 | 1 | 2.732 |
| tests/test_web_first_master.py | 10 | 10 | 5 | 5 | 0 | 0 | 1 | 2.431 |
| tests/test_web_reliability.py | 10 | 18 | 18 | 0 | 0 | 0 | 0 | 1.609 |
| tests/test_web_search.py | 14 | 14 | 13 | 1 | 0 | 0 | 1 | 8.767 |
| tests/test_web_search_stage2.py | 17 | 17 | 17 | 0 | 0 | 0 | 0 | 1.593 |
| tests/test_whatsapp_delivery.py | 10 | 10 | 0 | 0 | 10 | 0 | 1 | 2.395 |
| tests/test_whatsapp_full_action_automation.py | 9 | 9 | 2 | 1 | 6 | 0 | 1 | 2.871 |
| tests/test_whatsapp_production_upgrade.py | 45 | 45 | 30 | 0 | 15 | 0 | 1 | 3.218 |
| tests/test_whatsapp_upgrade.py | 10 | 10 | 3 | 0 | 7 | 0 | 1 | 2.336 |
| tests/test_windows_whatsapp_desktop.py | 10 | 0 | 0 | 0 | 0 | 0 | 2 | 1.145 |
| tests/test_youtube_stage5_intelligence.py | 8 | 8 | 7 | 0 | 1 | 0 | 1 | 1.706 |

## Consolidated final outcomes

{'passed': 721, 'failed': 80, 'collected': 1063, 'collection_error_files': 14, 'timeout_files': 1, 'blocked': 262}

A setup/teardown guard failure counts once per node as blocked. A non-guard failure may still be secondary to isolation or missing fixture data, and must not be labeled a confirmed production defect. Unique attempted nodes are the sum of the four disjoint outcome categories. Total call-phase executions may be lower than collected because setup failed.

## Commands and tracebacks

Parent: python -B tools/phase02_audit.py --final. Per-file child commands, exit codes, stdout/stderr, collected node IDs and exact failure tracebacks are in PHASE02_TEST_EVIDENCE_FINAL.json. One 25-second timeout has partial console output but no complete node ledger. No timeout is counted as passed.

## Static dependency/call inspection

### tests/regression/test_baseline_regression.py

Imports: actions.chrome_profile, actions.college_mode, core.context_engine, core.register_tools, core.security, core.tool_registry, core.verification, json, memory.memory_manager, os, pathlib, sys, unittest

Calls inspected: Path, Path(__file__).resolve, any, college_mode, default_context_engine.to_prompt_string, default_security_manager.classify_risk, default_security_manager.validate_and_authorize, default_tool_registry.list_tools, forg_res.lower, forget, isinstance, len, list_chrome_profiles, p.get, p.get('account_email', '').lower, p.get('account_name', '').lower, p.get('display_name', '').lower, query_memory, reason.lower, remember, res.get, res_mem.lower, self.assertEqual, self.assertFalse, self.assertGreater, self.assertGreaterEqual, self.assertIn, self.assertTrue, str, sys.path.insert, unittest.main, verify_file_exists

### tests/test_adaptive_intelligence.py

Imports: datetime, json, memory.adaptive_intelligence, os, pathlib, shutil, tempfile, unittest

Calls inspected: (datetime.now() - timedelta(days=20)).isoformat, AdaptiveIntelligenceEngine, Path, context.strip, context.strip().split, datetime.now, len, range, redact_secrets, self.assertEqual, self.assertFalse, self.assertGreater, self.assertIn, self.assertIsNone, self.assertIsNotNone, self.assertLess, self.assertLessEqual, self.assertNotIn, self.assertTrue, self.engine.add_or_update_insight, self.engine.apply_decay, self.engine.get_adaptive_context, self.engine.observe_interaction, self.engine.record_tool_reflex, self.engine.save, self.engine.suggest_tool_correction, self.insights_file.exists, self.insights_file.write_text, shutil.rmtree, tempfile.mkdtemp, timedelta, unittest.main

### tests/test_addressing.py

Imports: actions.college_mode, actions.open_app, actions.telegram, actions.whatsapp, core.intent_router, pathlib, re, sys, unittest

Calls inspected: Path, Path(__file__).resolve, bool, classify_intent, college_mode, open_app, re.search, res.get, response_text.lower, self._assert_no_forbidden_addressing, self.assertEqual, self.assertFalse, self.assertNotIn, self.assertRaises, str, sys.path.insert, telegram, unittest.main, whatsapp

### tests/test_android_whatsapp_and_system_fixes.py

Imports: actions.android_whatsapp_executor, actions.web_search, actions.web_search_providers, actions.windows_system_controller, core.command_pipeline, or_client, os, sys, unittest, unittest.mock

Calls inspected: MagicMock, client._call_with_fallback, execute_system_capability, f.read, open, os.path.abspath, os.path.dirname, os.path.exists, os.path.join, patch, patch.dict, process_user_command, res.get, res1.get, res1.get('message', '').lower, res2.get, res2.get('message', '').lower, res3.get, reset_conversation_context, self.assertEqual, self.assertFalse, self.assertIn, self.assertNotIn, self.assertTrue, send_installed_android_whatsapp_message, sys.path.insert, unittest.main, web_search_structured

### tests/test_app_first_whatsapp_routing.py

Imports: actions.app_registry, actions.open_app, actions.whatsapp, actions.whatsapp_automation, core.intent_router, pathlib, sys, unittest, unittest.mock

Calls inspected: Path, Path(__file__).resolve, classify_intent, len, mock_focus.assert_called_once, open_app_structured, parse_whatsapp_command, patch, res.get, resolve_whatsapp_contact, self.assertEqual, self.assertFalse, self.assertGreater, self.assertIn, self.assertTrue, str, sys.path.insert, unittest.main, whatsapp

### tests/test_app_registry.py

Imports: actions.app_registry, actions.open_app, core.security, pathlib, sys, unittest, unittest.mock

Calls inspected: Path, Path(__file__).resolve, default_security_manager.classify_risk, normalize_app_name, open_app_structured, patch, resolve_app, self.assertEqual, self.assertIn, self.assertIsNotNone, self.assertTrue, str, sys.path.insert, unittest.main

### tests/test_assistant_api_controls.py

Imports: fastapi.testclient, jarvis_api.server, pytest, types, unittest.mock

Calls inspected: MagicMock, SimpleNamespace, TestClient, assistant.call_tool.assert_called_once_with, assistant.execute.assert_called_once_with, assistant.execute.assert_not_called, client.get, client.post, client.post('/api/v1/execute', json={'command': 'calculate 3 * 7'}, headers=headers).json, create_fastapi_app

### tests/test_assistant_controls.py

Imports: actions.browser_automation, actions.send_message, actions.universal_calls_sms, actions.whatsapp_automation, actions.whatsapp_desktop_visual, actions.windows_whatsapp_desktop_executor, agent.proactive_engine, asyncio, core.command_pipeline, core.tool_registry, datetime, main, pytest, threading, types, unittest.mock

Calls inspected: (datetime.now() + timedelta(days=when)).isoformat, AsyncMock, BrowserAutomationEngine, JarvisLive.__new__, MagicMock, ProactiveDecisionEngine, Session, SimpleNamespace, ToolResult, WhatsAppObservation.__new__, _SENT_MESSAGES_DEDUP_CACHE.clear, asyncio.CancelledError, asyncio.run, bool, call_state_machine.transition_to, context.new_page.assert_not_awaited, datetime.now, dispatch.assert_not_called, engine._check_service_auth_async, engine._get_cdp_browser.assert_awaited_once_with, engine.evaluate_proactive_speech, engine.get_or_open_page, execute.assert_called_once_with, execute_visual, getattr, getattr(windows_whatsapp_desktop_executor, method), launch.assert_not_called, live._dispatch_voice_to_pipeline.assert_not_called, live._receive_audio, make_call, object, page.bring_to_front.assert_not_awaited, parse_whatsapp_command, paste.assert_not_called, patch, press.assert_not_called, process_user_command, pytest.mark.parametrize, pytest.raises, send_message, state.chat_header_matches, threading.RLock, timedelta, unrelated.bring_to_front.assert_not_awaited, windows_whatsapp_desktop_executor.execute_send_message

### tests/test_assistant_repair.py

Imports: actions.reminder, actions.social_chat, ast, asyncio, config, core.ai_multitier_engine, core.ai_policy, core.command_pipeline, core.intent_router, core.register_tools, core.reminder_parser, core.security, core.tool_registry, datetime, json, main, os, pytest, threading, time, types, unittest.mock, xml.etree

Calls inspected: AttributeError, ET.parse, JarvisLive.__new__, JarvisLive.__new__(JarvisLive)._build_config, MagicMock, MultiTierAIEngine, RuntimeError, SimpleNamespace, Tool, Tool('attempt', '', {}, execute_func=lambda params: {'success': True, 'verified': False, 'message': 'Requested; status unknown'}).execute, Tool('broken', '', {}, execute_func=_lazy_tool('test', 'broken')).execute, Tool('broken', '', {}, execute_func=broken).execute, Tool('fail', '', {}, execute_func=lambda params: {'success': False, 'verified': False, 'message': 'Login required'}).execute, ToolResult, TypeError, _lazy_tool, args.index, ast.parse, asyncio.run, calls.append, classify_intent, count.append, datetime, default_tool_registry.execute_tool, default_tool_registry.has_tool, document.find, engine.generate_response, execute_social_chat, get_api_key, initialize_all_tools, is_cloud_ai_allowed, json.dumps, len, live._execute_tool, live._mic_accepts_audio, live._on_text_command, live.speak.assert_called_once_with, monkeypatch.delenv, monkeypatch.setenv, object, parse_reminder_query, parse_social_command, patch, patch.dict, process.assert_called_once_with, process_user_command, pytest.mark.parametrize, pytest.raises, range, reminder, result.get, result['target'].casefold, run, script.read_text, set, str, target.casefold, threading.RLock, time.monotonic, tmp_path.glob

### tests/test_browser_frame_capture_stage51.py

Imports: actions.browser_intelligence, asyncio, unittest.mock

Calls inspected: AsyncMock, asyncio.run, browser_intelligence, patch

### tests/test_browser_intelligence_stage4.py

Imports: actions, actions.browser_intelligence, actions.fetch_webpage, asyncio, bs4, pytest

Calls inspected: BeautifulSoup, Locator, Page, _execute, _extract_html_tables, _validate_navigation_url, asyncio.run, browser_control.browser_control, browser_intelligence.browser_intelligence, monkeypatch.setattr, pytest.fail, pytest.mark.parametrize, pytest.raises

### tests/test_camera_access.py

Imports: actions.assistant_access, actions.camera_control, actions.screen_processor, agent.awareness.permissions, core.intent_router, io, json, pytest, types, ui, unittest.mock

Calls inspected: (tmp_path / 'runtime.json').exists, MagicMock, MainWindow._act_camera, MainWindow._act_hand_tracking, RuntimeError, SimpleNamespace, _capture_camera, _get_camera_index, analyze_screen_vision, assistant_access, camera_control, cap.release.assert_called_once, capture.assert_called_once, capture.assert_not_called, classify_intent, cloud.assert_not_called, continuous.assert_not_called, credentials.read_text, credentials.write_text, disable.assert_called_once, grant.assert_not_called, io.BytesIO, io.TextIOWrapper, json.loads, manager.is_granted, manager.set_permission, module.PermissionManager, monkeypatch.setattr, patch, patch.object, path.read_text, path.write_text, permissions[0].is_granted, pytest.mark.parametrize, pytest.raises, runtime.read_text, runtime.write_text, ui._dispatch_command.assert_called_once_with, ui._hand_worker.stop.assert_called_once, ui._start_hand_tracker.assert_called_once, ui._start_hand_tracker.assert_not_called, ui.set_camera_active.assert_called_once_with

### tests/test_chrome_whatsapp_web_search.py

Imports: actions.chrome_profile, actions.open_app, actions.web_search, actions.whatsapp, core.intent_router, json, os, pathlib, sys, tempfile, unittest, unittest.mock

Calls inspected: Path, Path(__file__).resolve, Path(res['path']).is_dir, classify_intent, cmd_args[0].lower, data.get, detect_web_search_intent, failed.get, len, mock_popen.assert_called_once, open_app_structured, open_url_in_chrome_profile, open_whatsapp_web_in_yajat_profile, patch, patch.dict, redact_secrets, res.get, res.get('display_name', '').lower, res.get('message', '').lower, res_khol.get, resolve_chrome_profile, self.assertEqual, self.assertFalse, self.assertIn, self.assertNotEqual, self.assertNotIn, self.assertTrue, str, sys.path.insert, unittest.main, web.assert_called_once, web.assert_not_called, web_search_structured

### tests/test_communication.py

Imports: actions.chrome_profile, actions.discord, actions.whatsapp, pathlib, sys

Calls inspected: Path, Path(__file__).resolve, chrome_profile, discord, len, print, res.get, res_amb.get, res_call.get, res_send.get, res_vc.get, run_communication_tests, str, sys.path.insert, test_chrome_profile_tool, test_discord_tool, test_whatsapp_tool, whatsapp

### tests/test_companion_banter.py

Imports: actions.screen_processor, agent.emotional_context, asyncio, core, core.command_pipeline, core.intent_router, json, main, pytest, threading, types, unittest.mock

Calls inspected: EmotionalContext, JarvisLive.__new__, MagicMock, SimpleNamespace, analyze_screen_vision, asyncio.run, capture.assert_not_called, classify_intent, cloud.assert_not_called, emotional.detect_state, emotional.get_response_modifier, execute.assert_not_called, json.dumps, json.loads, live._build_config, live._execute_tool, live._voice_requires_pipeline, monkeypatch.setattr, patch, preferences.exists, preferences.read_text, preferences.write_text, process_user_command, pytest.mark.parametrize, style.get_banter_mode, style.get_conversation_style, style.handle_banter_command, threading.RLock

### tests/test_contextual_adaptive.py

Imports: datetime, json, memory.adaptive_intelligence, pathlib, shutil, tempfile, threading, unittest

Calls inspected: (datetime.now() - timedelta(days=20)).isoformat, AdaptiveIntelligenceEngine, ContextDetector.detect_context, ContextDetector.get_time_bucket, Path, PreferenceHierarchyResolver.resolve_preference, ctx_str.lower, datetime, datetime.now, len, range, redact_secrets, self.assertEqual, self.assertFalse, self.assertGreater, self.assertIn, self.assertIsNone, self.assertIsNotNone, self.assertLess, self.assertNotIn, self.assertTrue, self.engine.add_or_update_insight, self.engine.apply_decay, self.engine.forget_insight, self.engine.get_adaptive_context, self.engine.insights_data.get, self.engine.observe_interaction, self.engine.record_tool_reflex, self.engine.reset_learning, self.engine.save, self.engine.sequence_engine.get_proactive_suggestion, self.engine.sequence_engine.record_sequence, self.engine.suggest_tool_correction, self.engine.workflow_graph.add_or_update_edge, self.insights_file.write_text, shutil.rmtree, t.join, t.start, tempfile.mkdtemp, threading.Thread, timedelta, unittest.main

### tests/test_conversation_upgrade.py

Imports: asyncio, base64, collections, core.command_sequence, core.memory_commands, core.tts_engine, core.voice_conversation, main, memory.memory_manager, pytest, tests.test_runtime_glitches, threading, types, unittest.mock

Calls inspected: AsyncMock, JarvisLive.__new__, MagicMock, OrderedDict, UniversalTTSEngine.__new__, _update_memory_async, any, base64.b64encode, base64.b64encode(b'\x01\x00' * 120).decode, client.post.assert_awaited_once, engine._on_notice_cb.assert_called_once, engine._sapi_voice.Speak.assert_not_called, engine._speak_natural, engine._speech_queue.put, engine._worker_loop, execute.assert_not_called, execute.reset_mock, execute_sequence, extract.assert_not_called, handle_memory_command, len, live._apply_conversation_control, live._record_conversation_turn, live._request_voice_followup, live._voice_is_addressed, live.audio_in_queue.qsize, live_fixture, memory.load_memory, memory.load_memory().get, natural_action_reply, packet, patch, patch.object, pytest.mark.parametrize, run_packets, speech_fixture, split_sequence, threading.Event

### tests/test_daily_companion.py

Imports: agent.ambient_orchestrator, agent.daily_planner, agent.emotional_context, agent.proactive_engine, agent.task_manager, asyncio, core.command_pipeline, core.conversation_style, datetime, json, main, pytest, threading, types, unittest.mock

Calls inspected: (later - timedelta(minutes=2)).timestamp, (now - timedelta(days=1)).timestamp, (now - timedelta(days=2)).timestamp, (now - timedelta(hours=1)).timestamp, (now - timedelta(minutes=2)).timestamp, AmbientOrchestrator, DailyPlanner, DailyPlanner(planner.path, planner.tasks)._day, EmotionalContext, JarvisLive.__new__, JarvisLive.__new__(JarvisLive)._build_config, MagicMock, ProactiveDecisionEngine, Session, SimpleNamespace, UnifiedTaskManager, active, asyncio.CancelledError, asyncio.Queue, asyncio.run, call.kwargs.get, context.detect_state, context.get_response_modifier, datetime, event['message'].endswith, event['message'].lower, execute.assert_not_called, len, live._deliver_check_in, live._observe_companion_turn.assert_called_once_with, live._observe_companion_turn.assert_not_called, live._receive_audio, live._voice_is_addressed, live.set_speaking, live.ui.write_log.assert_called_once_with, now.timestamp, other.handle_command, other.next_check_in, other.start_session, other.tasks._load_tasks, parse_timetable, patch, patch.object, path.read_text, path.write_text, planner._day, planner._goals, planner.handle_command, planner.mark_delivered, planner.next_check_in, planner.start_session, planner.tasks._load_tasks, planner.tasks.add_task, process_user_command, pytest.mark.parametrize, pytest.raises, reload.assert_called_once, reset_conversation_context, runner.tick, save.assert_not_called, threading.Lock, timedelta

### tests/test_daily_use_readiness.py

Imports: actions.browser_automation, actions.chrome_profile, agent.awareness.calendar_provider, agent.awareness.camera_provider, agent.awareness.email_provider, agent.awareness.instagram_provider, agent.awareness.permissions, agent.awareness.screen_provider, agent.awareness.status_model, agent.awareness.whatsapp_provider, agent.context_engine, agent.proactive_engine, core.intent_router, unittest, unittest.mock

Calls inspected: _get_intent, classify_intent, context_engine.get_current_context, ctx.get, ctx_res.get, isinstance, permission_manager.set_permission, privacy_mode_manager.enable_privacy_mode, privacy_mode_manager.resume_awareness, proactive_engine.evaluate_proactive_speech, res.get, self.assertEqual, self.assertIn, self.assertIsNone, self.assertNotEqual, self.assertNotIn, status_registry.get_summary_string, str, unittest.main

### tests/test_dashboard_acceptance.py

Imports: actions.application_launch_executor, actions.chrome_profile, actions.open_app, asyncio, json, os, pathlib, playwright.async_api, pytest, subprocess, sys, types, ui, unittest.mock

Calls inspected: (ROOT / 'assets' / 'jarvis_holographic_ui.html').read_text, (ROOT / 'scratch' / 'dashboard_bridge_check.json').read_text, ApplicationLaunchExecutor, ApplicationLaunchExecutor()._try_focus_existing, MagicMock, MainWindow._refresh_memory_stats, Path, Path(__file__).resolve, SimpleNamespace, async_playwright, asyncio.run, browser.close, browser.new_page, callback, executor.launch_application, get_chrome_executable, html.index, json.loads, memory_path.write_text, open_app, open_app_structured, page.add_script_tag, page.evaluate, page.locator, page.locator('#chat-display > *').count, page.locator('#chat-display > *').last.inner_text, page.locator('#chat-display').inner_text, page.locator('#console-logs > *').count, page.locator('#event-stream > *').count, page.locator('.timeline-desc').inner_text, page.locator('img').count, page.set_content, patch, patch.object, playwright.chromium.launch, pytest.mark.parametrize, pytest.mark.skipif, run, subprocess.run

### tests/test_direct_action_execution_stage51.py

Imports: actions.computer_settings, core.intent_router, unittest.mock

Calls inspected: adjust_brightness, classify_intent, computer_settings, patch, setter.assert_called_once_with, setter.assert_not_called

### tests/test_extended_assistant_controls.py

Imports: PIL, actions, actions.browser_automation, actions.discord_automation, actions.notification_engine, actions.reminder, actions.service_discovery, actions.social_actions, actions.universal_app_resolver, actions.universal_calls_sms, actions.whatsapp, actions.whatsapp_desktop_accessibility, actions.whatsapp_desktop_dom, actions.whatsapp_desktop_icons, actions.windows_whatsapp_desktop_executor, asyncio, concurrent.futures, core.command_pipeline, core.register_tools, core.security, core.tool_registry, main, pathlib, pytest, shlex, sys, types, unittest.mock

Calls inspected: (answer if action == 'answer' else end).invoke.assert_called_once, AsyncMock, BrowserAutomationEngine, ConnectionError, Image.new, Image.open, ImageDraw.Draw, JarvisLive.__new__, MagicMock, NotificationAggregator, Path, Path(__file__).resolve, RuntimeError, SimpleNamespace, ThreadPoolExecutor, UniversalServiceRegistry, UniversalServiceRegistry().discover_services, aggregator.add_notification, aggregator.fetch_recent_notifications, aggregator.get_summary, any, asyncio.Queue, asyncio.run, asyncio.wait_for, bool, call.assert_called_once_with, click.assert_called_once_with, click.assert_not_called, collect, color_call_button, compile, connect.assert_awaited_once, default_tool_registry.get_tool, desktop_action, discord_provider.call, draw.rounded_rectangle, engine._get_cdp_browser, exec, execute_accessible_call, execute_call_control, execute_icon_call, execute_social_action, fallback.assert_not_called, find_voice_icon, getattr, getattr(universal_calls_sms, method), id, image.paste, initialize_all_tools, len, list, live._send_realtime, live.out_queue.put_nowait, live.out_queue.qsize, live.session.send_realtime_input.assert_awaited_once, monkeypatch.setattr, next, patch, patch.dict, patch.object, pool.map, process_user_command, pytest.mark.parametrize, pytest.raises, range, read.assert_not_called, read_sms_messages, reminder, run, script.exists, script.read_text, send.assert_called_once_with, send_sms_message, services.values, shell.Popup.assert_called_once_with, shlex.split, str, tmp_path.glob, tool.execute, voice.Speak.assert_called_once_with, whatsapp, whatsapp_reply_tool

### tests/test_extended_browser_controls.py

Imports: actions.chrome_profile, actions.social_actions, actions.whatsapp_desktop_dom, asyncio, playwright.async_api, pytest

Calls inspected: async_playwright, asyncio.run, browser.close, browser.new_context, callback, context.new_page, context.route, execute_desktop_page, execute_social_page, get_chrome_executable, isolated_page, page.evaluate, page.goto, page.locator, page.locator('#side input').input_value, page.locator('[contenteditable]').fill, page.locator('[contenteditable]').inner_text, page.locator('video').evaluate, page.set_content, playwright.chromium.launch, pytest.mark.parametrize, range, route.fulfill

### tests/test_final_account_session.py

Imports: actions.browser_automation, actions.chrome_profile, agent.awareness.calendar_provider, agent.awareness.camera_provider, agent.awareness.email_provider, agent.awareness.instagram_provider, agent.awareness.permissions, agent.awareness.screen_provider, agent.awareness.status_model, agent.awareness.whatsapp_provider, agent.context_engine, agent.proactive_engine, unittest, unittest.mock

Calls inspected: calendar_provider.check_events, camera_provider.enable, context_engine.get_current_context, ctx.get, email_provider.check_inbox, get_chrome_executable, instagram_provider.check_activity, patch, patch.object, permission_manager.set_permission, privacy_mode_manager.enable_privacy_mode, privacy_mode_manager.resume_awareness, prof_info.get, resolve_chrome_profile, screen_provider.enable, self.assertEqual, self.assertIn, self.assertIsNotNone, self.assertNotIn, self.assertTrue, status_registry.get_status, status_registry.get_summary_string, unittest.main

### tests/test_final_integration.py

Imports: actions.browser_automation, actions.chrome_profile, agent.awareness.calendar_provider, agent.awareness.camera_provider, agent.awareness.email_provider, agent.awareness.instagram_provider, agent.awareness.permissions, agent.awareness.screen_provider, agent.awareness.status_model, agent.awareness.whatsapp_provider, agent.context_engine, agent.proactive_engine, core.intent_router, unittest, unittest.mock

Calls inspected: _get_intent, classify_intent, context_engine.get_current_context, ctx_priv.get, ctx_res.get, isinstance, permission_manager.set_permission, privacy_mode_manager.enable_privacy_mode, privacy_mode_manager.resume_awareness, res.get, self.assertEqual, self.assertIn, self.assertNotEqual, self.assertNotIn, status_registry.get_summary_string, str, unittest.main

### tests/test_google_chrome_session.py

Imports: actions.browser_automation, actions.chrome_profile, agent.awareness.calendar_provider, agent.awareness.email_provider, agent.awareness.instagram_provider, agent.awareness.permissions, agent.awareness.status_model, agent.awareness.whatsapp_provider, agent.context_engine, unittest, unittest.mock

Calls inspected: calendar_provider.check_events, chrome_bin.endswith, context_engine.get_current_context, email_provider.check_inbox, get_chrome_executable, instagram_provider.check_activity, patch, patch.object, permission_manager.set_permission, privacy_mode_manager.enable_privacy_mode, privacy_mode_manager.resume_awareness, prof_info.get, res.get, resolve_chrome_profile, self.assertEqual, self.assertIn, self.assertIsNotNone, self.assertTrue, status_registry.get_status, unittest.main, whatsapp_provider.check_unread

### tests/test_holographic_hud.py

Imports: os, pathlib, re, sys, unittest

Calls inspected: (BASE_DIR / 'ui.py').read_text, HOLOGRAPHIC_HTML.exists, HOLOGRAPHIC_HTML.read_text, ORIGINAL_HTML.exists, ORIGINAL_HTML.read_text, Path, Path(__file__).resolve, self.assertIn, self.assertTrue, str, sys.path.insert, unittest.main

### tests/test_holographic_info_hud.py

Imports: os, pathlib, sys, unittest

Calls inspected: (BASE_DIR / 'ui.py').read_text, HOLOGRAPHIC_HTML.read_text, ORIGINAL_HTML.exists, ORIGINAL_HTML.read_text, Path, Path(__file__).resolve, self.assertIn, self.assertTrue, str, sys.path.insert, unittest.main

### tests/test_holographic_ui_replacement.py

Imports: os, pathlib, sys, unittest

Calls inspected: (BASE_DIR / 'ui.py').read_text, FULL_HOLOGRAPHIC_UI_HTML.exists, FULL_HOLOGRAPHIC_UI_HTML.read_text, HOLOGRAPHIC_HUD_HTML.exists, HOLOGRAPHIC_HUD_HTML.read_text, ORIGINAL_HTML.exists, ORIGINAL_HTML.read_text, Path, Path(__file__).resolve, self.assertIn, self.assertTrue, str, sys.path.insert, unittest.main

### tests/test_live_search_recovery.py

Imports: actions.web_search, actions.web_search_providers, asyncio, base64, core.command_pipeline, core.intent_router, core.register_tools, main, pytest, tests.test_runtime_glitches, time, types, unittest.mock

Calls inspected: AsyncMock, ConnectionError, MagicMock, RuntimeError, Session, SimpleNamespace, _relevant_results, _search_cache._cache.clear, _search_cache.get, _search_cache.set, any, asyncio.CancelledError, asyncio.run, asyncio.wait_for, base64.urlsafe_b64encode, base64.urlsafe_b64encode(b'https://docs.python.org/3/').decode, base64.urlsafe_b64encode(b'https://docs.python.org/3/').decode().rstrip, classify_intent, classify_intent(query).get, initialize_all_tools, len, live._build_config, live._execute_tool.assert_awaited_once, live._receive_audio, live.run, live.speak.assert_not_called, live_fixture, packet, patch, patch.dict, process_user_command, pytest.mark.parametrize, pytest.raises, reset_conversation_context, result, run_packets, str, time.time, web_search_structured

### tests/test_memory_fallback.py

Imports: memory.memory_manager, unittest, unittest.mock

Calls inspected: MagicMock, client.assert_not_called, extract_memory, mock_g_client.models.generate_content.assert_called_once, mock_genai.Client.assert_not_called, patch, provider.chat.assert_called_once, self.assertEqual, self.assertTrue, should_extract_memory, unittest.main

### tests/test_model_3d.py

Imports: actions.model_3d, core.command_pipeline, core.intent_router, core.study_documents, core.tool_registry, json, pytest, struct, unittest.mock, urllib.error, urllib.request

Calls inspected: (studio.STORE / 'studio.json').read_text, (studio.STORE / 'studio.json').write_text, (studio.STORE / (first['id'] + '.glb')).read_bytes, ToolResult, classify_intent, classify_intent(text).get, document.update, execute.assert_called_once_with, file.write_bytes, glb, handle_attachment_command, isinstance, json.dumps, json.dumps(data).encode, json.dumps(document).encode, json.load, json.loads, len, mod._server.server_close, mod._server.shutdown, monkeypatch.setattr, opened.assert_called_once_with, patch, patch.object, process_user_command, pytest.mark.parametrize, pytest.raises, request, request_headers.update, response.read, str, struct.pack, studio.STORE.exists, studio.STORE.mkdir, studio._state.update, studio.import_glb, studio.model_3d, studio.studio_url, studio.validate_glb, urllib.request.Request, urllib.request.urlopen

### tests/test_model_3d_viewer.py

Imports: actions.model_3d, pathlib, playwright.sync_api, pytest

Calls inspected: Path, Path(__file__).resolve, browser.close, browser.new_page, errors.append, expect, expect(page.locator('#status')).to_have_text, mod._server.server_close, mod._server.shutdown, monkeypatch.setattr, page.add_init_script, page.evaluate, page.goto, page.locator, page.locator('#animation').select_option, page.locator('#canvas').bounding_box, page.locator('#canvas').screenshot, page.locator('#empty').is_visible, page.locator('#file').set_input_files, page.locator('#holo').click, page.locator('#model-label').inner_text, page.locator('#play').click, page.locator('#play').inner_text, page.locator('#real').click, page.locator('#reset').click, page.locator('#reset').is_disabled, page.locator('#rotate').click, page.locator('#rotate').inner_text, page.locator('#stats').inner_text, page.locator('#status').inner_text, page.locator('#subject').inner_text, page.locator('#tools').bounding_box, page.locator('#tripo').inner_text, page.locator('[data-axis=y][data-step="1"]').click, page.mouse.down, page.mouse.move, page.mouse.up, page.mouse.wheel, page.on, page.screenshot, page.wait_for_timeout, playwright.chromium.launch, range, sample.is_file, str, studio._state.update, studio.studio_url, sync_playwright

### tests/test_natural_reply_voice.py

Imports: core.tts_engine, pytest, threading, types, unittest.mock

Calls inspected: AsyncMock, MagicMock, OSError, Session, SimpleNamespace, UniversalTTSEngine.__new__, __import__, __import__('queue').Queue, client.aio.aclose.assert_awaited_once, client.aio.live.connect.assert_not_called, client.assert_not_called, engine._cloud_speech_loop.call_soon_threadsafe.assert_called_once_with, engine._speak_natural, engine._stop_requested.set, engine.stop, output.assert_not_called, output.return_value.__enter__.return_value.write.assert_called_once_with, output.return_value.__enter__.return_value.write.assert_not_called, patch, pytest.mark.parametrize, threading.Event, threading.Lock

### tests/test_non3d_recovery.py

Imports: actions.fetch_webpage, actions.web_research, asyncio, json, pytest, requests, tests.test_runtime_glitches, tests.test_source_grounding, types, unittest.mock

Calls inspected: AsyncMock, MagicMock, OSError, RuntimeError, Session, SimpleNamespace, answer_from_pages, any, asyncio.CancelledError, asyncio.run, audit_ok, c.kwargs.get, engine._speech_queue.put, engine._worker_loop, engine.is_playing, engine.is_speaking, engine.speak, fetch_webpage, json.dumps, live._execute_tool.assert_awaited_once_with, live._receive_audio, live.speak.assert_called_once_with, live.speak.assert_not_called, live_fixture, model_claim, packet, page, patch, pytest.mark.parametrize, pytest.raises, requests.HTTPError, response.close.assert_called_once, search_data, speech_fixture

### tests/test_optimization_repairs.py

Imports: actions.browser_automation, actions.browser_search, actions.contact_directory, actions.web_search, actions.youtube_browser, asyncio, concurrent.futures, core.study_documents, json, main, pytest, threading, types, unittest.mock

Calls inspected: AsyncMock, BrowserAutomationEngine, JarvisLive.__new__, MagicMock, RuntimeError, SimpleNamespace, ThreadPoolExecutor, _QueryCache, _search, any, asyncio.run, asyncio.sleep, cache.get, cache.set, client.write_text, directory.DIRECTORY.read_bytes, directory.DIRECTORY.read_text, directory._selected_csv_path, directory.import_contacts, directory.import_csv, directory.resolve_saved_contact, directory.select_csv, engine._loop.call_soon_threadsafe, engine._loop.close, engine._loop.is_closed, engine._loop.is_running, engine._ready.is_set, engine._thread.join, engine.run, entries.append, enumerate, execute.assert_not_called, file.write_bytes, file.write_text, job.result, json.dumps, json.loads, len, live._execute_tool, lookup.result, monkeypatch.setattr, parse_youtube_request, patch, patch.object, pool.submit, pytest.mark.parametrize, pytest.raises, range, release.set, release.wait, started.set, started.wait, str, study.attachment_request, study.extract_document, study.handle_attachment_command, study.study_document, sum, sync.result, threading.Event, video_id

### tests/test_package.py

Imports: jarvis_api, pathlib, sys

Calls inspected: Path, Path(__file__).resolve, print, str, sys.path.insert, test_package_exports

### tests/test_predictive_adaptive.py

Imports: datetime, json, memory.adaptive_intelligence, pathlib, shutil, tempfile, threading, unittest

Calls inspected: (datetime.now() - timedelta(days=20)).isoformat, AdaptiveIntelligenceEngine, ContextDetector.detect_context, MemoryConsolidationEngine.consolidate, Path, PreferenceHierarchyResolver.resolve_preference, datetime.now, len, list, range, redact_secrets, self.assertEqual, self.assertFalse, self.assertGreater, self.assertGreaterEqual, self.assertIn, self.assertIsNotNone, self.assertLess, self.assertLessEqual, self.assertNotEqual, self.assertNotIn, self.assertTrue, self.engine.add_or_update_insight, self.engine.apply_decay, self.engine.get_adaptive_context, self.engine.handle_voice_query, self.engine.insights_data.get, self.engine.insights_data.get('insights', {}).values, self.engine.insights_data.setdefault, self.engine.intent_engine.predict_intent, self.engine.observe_interaction, self.engine.outcome_engine.evaluate_prediction_outcome, self.engine.predictive_data.get, self.engine.project_engine.data.get, self.engine.project_engine.get_last_session_summary, self.engine.project_engine.update_project_context, self.engine.reset_learning, self.engine.routine_engine.predict_routine, self.engine.routine_engine.record_routine_observation, self.engine.save, self.engine.sequence_engine.get_proactive_suggestion, self.engine.sequence_engine.predict_next_action, self.engine.sequence_engine.record_sequence, self.engine.sequence_engine.record_suggestion_feedback, self.fail, self.insights_file.write_text, shutil.rmtree, t.join, t.start, tempfile.mkdtemp, threading.Thread, timedelta, unittest.main

### tests/test_proactive_companion.py

Imports: agent.ambient_orchestrator, agent.awareness.calendar_provider, agent.awareness.camera_provider, agent.awareness.email_provider, agent.awareness.instagram_provider, agent.awareness.permissions, agent.awareness.screen_provider, agent.awareness.whatsapp_provider, agent.context_engine, agent.proactive_engine, time, unittest

Calls inspected: ambient_orchestrator.start, ambient_orchestrator.stop, calendar_provider.check_events, camera_provider.disable, camera_provider.enable, camera_provider.is_camera_active, camera_provider.sample_context, context_engine.get_current_context, email_provider.check_inbox, instagram_provider.check_activity, permission_manager.is_granted, permission_manager.set_permission, privacy_mode_manager.is_privacy_mode_active, privacy_mode_manager.pause_all_awareness, privacy_mode_manager.set_privacy_mode, proactive_decision_engine.evaluate_proactive_speech, proactive_decision_engine.set_system_state, screen_provider.classify_context, screen_provider.disable, screen_provider.enable, screen_provider.is_enabled, self.assertEqual, self.assertFalse, self.assertIn, self.assertIsInstance, self.assertIsNone, self.assertTrue, time.strftime, time.time, unified_analyzer.summarize, unittest.main, whatsapp_provider.check_unread

### tests/test_real_acceptance_repairs.py

Imports: actions.google_contacts_browser, actions.whatsapp_desktop_accessibility, actions.whatsapp_desktop_visual, pytest, threading, time, unittest.mock

Calls inspected: MagicMock, ValueError, _execute_visual, calls.append, coro.close, module._inventory, module._inventory_thread.join, monkeypatch.setattr, patch, patch.object, press.assert_called_once_with, press.assert_not_called, pytest.mark.parametrize, release.set, release.wait, started.is_set, started.set, sync_contacts_in_browser, threading.Event, time.monotonic, verify.assert_called_once_with

### tests/test_real_awareness.py

Imports: agent.ambient_orchestrator, agent.awareness.calendar_provider, agent.awareness.camera_provider, agent.awareness.email_provider, agent.awareness.instagram_provider, agent.awareness.permissions, agent.awareness.screen_provider, agent.awareness.whatsapp_provider, agent.context_engine, agent.proactive_engine, time, unittest

Calls inspected: ambient_orchestrator.start, ambient_orchestrator.stop, calendar_provider.check_events, camera_provider.disable, camera_provider.enable, camera_provider.is_camera_active, camera_provider.sample_context, context_engine.get_current_context, email_provider.check_inbox, hasattr, instagram_provider.check_activity, permission_manager.set_permission, privacy_mode_manager.is_privacy_mode_active, privacy_mode_manager.pause_all_awareness, privacy_mode_manager.resume_awareness, proactive_decision_engine.evaluate_proactive_speech, proactive_decision_engine.score_event, proactive_decision_engine.set_system_state, res.get, screen_provider.classify_context, screen_provider.disable, screen_provider.enable, self.assertEqual, self.assertFalse, self.assertGreater, self.assertIn, self.assertIsNone, self.assertTrue, self.fail, time.strftime, time.time, unittest.main, whatsapp_provider.check_unread, whatsapp_provider.process_incoming_message

### tests/test_real_startup.py

Imports: PyQt6.QtCore, PyQt6.QtWidgets, os, sys, ui, unittest

Calls inspected: MainWindow, QApplication, QApplication.instance, QTimer.singleShot, app.exec, app.processEvents, app.quit, hasattr, os._exit, self.assertIsNotNone, self.assertTrue, unittest.main, win._log_sig.emit, win.close, win.deleteLater

### tests/test_real_voice_pipeline.py

Imports: agent.awareness.permissions, core.intent_router, sounddevice, unittest, unittest.mock

Calls inspected: classify_intent, isinstance, len, privacy_mode_manager.enable_privacy_mode, privacy_mode_manager.is_privacy_mode_active, privacy_mode_manager.resume_awareness, res1.get, res2.get, sd.query_devices, self.assertEqual, self.assertFalse, self.assertGreater, self.assertIsNotNone, self.assertTrue, str, unittest.main

### tests/test_reference_upgrade.py

Imports: actions.chrome_profile, actions.computer_settings, agent.task_manager, agent.task_planner, asyncio, core, core.ai_multitier_engine, core.command_pipeline, core.intent_router, core.security, core.tool_registry, main, os, pathlib, playwright.async_api, pytest, types, ui, unittest.mock

Calls inspected: (ROOT / 'assets/jarvis_holographic_ui.html').read_text, HoloBridge, HoloBridge(window).listenNow, JarvisLive.__new__, MagicMock, MultiTierAIEngine, Path, Path(__file__).resolve, PlanStep, RuntimeError, SecurityManager, SimpleNamespace, TaskPlanner, ToolResult, UnifiedTaskManager, UnifiedTaskManager(manager.store_path)._load_tasks, _handle_power_request, _parse_power_request, _remember_social_target, _resolve_social_follow_up, _run_power_action, async_playwright, asyncio.run, brain.generate_response, browser.close, browser.new_page, callback.assert_called_once, classify_intent, execute.assert_called_once_with, execute.assert_not_called, get_chrome_executable, html.index, len, live._apply_conversation_control, live._check_barge_in, live._voice_is_addressed, manager._load_tasks, manager.add_task, manager.handle_natural_command, normalize_command_prefix, page.add_script_tag, page.evaluate, page.locator, page.locator('#task-board').inner_text, page.locator('.task-row').count, page.locator('img').count, page.set_content, patch, patch.dict, patch.object, pipeline._handle_power_request, pipeline.reset_conversation_context, planner._dispatch_action, planner._verify_action, playwright.chromium.launch, power.assert_not_called, process_user_command, pytest.fixture, pytest.mark.parametrize, run, security.set_confirmation_callback, security.validate_and_authorize

### tests/test_runtime_glitches.py

Imports: actions.application_launch_executor, asyncio, collections, core.ollama_health_manager, core.tts_engine, main, pytest, queue, threading, types, ui, unittest.mock

Calls inspected: ApplicationLaunchExecutor, AsyncMock, AudioQueue, JarvisLive.__new__, JarvisLive.set_speaking, MagicMock, MainWindow._on_log_received, OSError, OllamaHealthManager.__new__, OrderedDict, RuntimeError, Session, SimpleNamespace, UniversalTTSEngine.__new__, all, any, asyncio.CancelledError, asyncio.Queue, asyncio.run, call.kwargs.get, cb, engine._on_start_cb.assert_not_called, engine._sapi_voice.Speak.assert_not_called, engine._speak_natural, engine._speak_natural.assert_not_called, engine._speech_queue.get_nowait, engine._speech_queue.put, engine._worker_loop, engine.speak, engine.stop, executor._try_focus_existing, executor._verify_application_launched, executor.launch_application, factory.assert_called_once, factory.assert_not_called, focus.assert_not_called, health_fixture, launch.assert_called_once, len, live._execute_tool.assert_awaited_once_with, live._local_stt_loop.assert_awaited_once, live._play_audio, live._receive_audio, live._show_ready_voice_state, live._voice_requires_pipeline.assert_called_once_with, live._voice_watchdog_tick, live.audio_in_queue.empty, live.audio_in_queue.get_nowait, live.audio_in_queue.put_nowait, live.run, live.set_speaking.assert_called_once_with, live.set_speaking.assert_not_called, live.speak.assert_called_once_with, live.speak.assert_not_called, live.ui.set_state.assert_called_once_with, live_fixture, manager._run_check, manager._trigger_recovery, manager.get_hud_status, manager.is_healthy, packet, patch, patch.object, pytest.mark.parametrize, pytest.raises, queue.Queue, run_packets, setattr, sleep.assert_not_called, speech_fixture, str, threading.Event, threading.Lock, window.chat_panel.append_message.assert_called_once_with, window.hud.appendChat.assert_called_once_with, window.hud.setResponse.assert_not_called, worker.assert_called_once, worker.call_args.kwargs['target']

### tests/test_runtime_routing_fixes.py

Imports: actions.computer_control, actions.open_app, actions.screen_processor, actions.windows_whatsapp_desktop_executor, core.command_pipeline, core.intent_router, core.register_tools, core.safe_calculator, core.tool_registry, unittest, unittest.mock

Calls inspected: MagicMock, analyze_screen_vision, calculate, callable, classify_intent, clf.get, clf.get('target', '').lower, computer_control, default_tool_registry.execute_tool, default_tool_registry.list_tools, get_conversation_context, get_conversation_context().get, getattr, hasattr, initialize_all_tools, len, open_app, open_app_structured, patch, patch.object, process_user_command, res.get, res1.get, res2.get, reset_conversation_context, self.assertEqual, self.assertFalse, self.assertIn, self.assertIsNone, self.assertIsNotNone, self.assertTrue, unittest.main

### tests/test_sdk.py

Imports: jarvis_api, pathlib, sys

Calls inspected: JarvisAPI, Path, Path(__file__).resolve, jarvis.call_tool, jarvis.delete_memory, jarvis.get_memory, jarvis.get_status, jarvis.list_tools, jarvis.remember, print, str, sys.path.insert, test_sdk_methods

### tests/test_search_preferences_stage22.py

Imports: actions, actions.web_search, core.intent_router, core.register_tools, inspect, json, pytest

Calls inspected: _store, all, browser_search.search_in_browser, callable, calls.append, classify_intent, default_tool_registry.get_tool, default_tool_registry.list_tools, inspect.signature, isinstance, json.dumps, json.loads, len, list, monkeypatch.setattr, prefs._CONFIG.exists, prefs._CONFIG.read_text, prefs._CONFIG.with_suffix, prefs._CONFIG.with_suffix('.json.corrupt').read_text, prefs._CONFIG.write_text, prefs.build_search_url, prefs.get_search_preferences, prefs.reset_browser_to_global, prefs.resolve_search_engine, prefs.update_search_preferences, prefs.validate_search_url_template, pytest.fail, pytest.mark.parametrize, pytest.raises, tool.parameters.get, web_search.web_search_tool, web_search_tool

### tests/test_security.py

Imports: core.security, core.tool_registry, pathlib, sys

Calls inspected: Path, Path(__file__).resolve, SecurityManager, Tool, ToolRegistry, default_security_manager.check_permission, default_security_manager.classify_risk, denied.message.lower, print, registry.execute_tool, registry.register, str, sys.path.insert, test_security_classification

### tests/test_security_confirmation.py

Imports: core.security, unittest, unittest.mock

Calls inspected: MagicMock, SecurityManager, mock_cb.assert_called_once, mock_cb.assert_not_called, self.assertEqual, self.assertFalse, self.assertIn, self.assertIsNone, self.assertRaises, self.assertTrue, self.security.check_permission, self.security.classify_risk, self.security.set_confirmation_callback, self.security.validate_and_authorize, unittest.main

### tests/test_server.py

Imports: jarvis_api.client, jarvis_api.server, pathlib, sys

Calls inspected: Path, Path(__file__).resolve, create_fastapi_app, len, print, str, sys.path.insert, test_rest_server_app

### tests/test_session_continuity.py

Imports: asyncio, base64, core.command_pipeline, main, pytest, tests.test_runtime_glitches, threading, types, unittest.mock

Calls inspected: AsyncMock, JarvisLive.__new__, MagicMock, SimpleNamespace, any, asyncio.run, base64.b64encode, base64.b64encode(b'\x01\x00' * 240).decode, c.kwargs.get, device.return_value.__enter__.return_value.write.assert_called_once, engine._speak_generated, engine.is_playing, get_conversation_context, len, live._apply_conversation_control, live._execute_tool, live._mic_accepts_audio, live._record_conversation_turn, live._voice_requires_pipeline, live.audio_in_queue.empty, live.tts_engine.stop.assert_not_called, live_fixture, packet, patch, pipeline.assert_called_once_with, power.assert_called_once_with, power.assert_not_called, process_user_command, pytest.fixture, pytest.mark.parametrize, reset_conversation_context, result.get, run_packets, s.get, setattr, speech_fixture, threading.RLock, tts.stop.assert_called_once

### tests/test_single_execution_guarantee.py

Imports: core.command_pipeline, pathlib, sys, unittest

Calls inspected: Path, Path(__file__).resolve, metrics.get, process_user_command, result.get, result.get('details', {}).get, self.assertEqual, self.assertLessEqual, self.assertTrue, str, sys.path.insert, unittest.main

### tests/test_social_chat_browser.py

Imports: actions.chrome_profile, actions.discord_automation, actions.social_chat, actions.whatsapp_desktop_dom, asyncio, playwright.async_api, pytest

Calls inspected: async_playwright, asyncio.run, browser.close, browser.new_context, context.close, context.new_page, context.route, execute, execute_desktop_page, execute_discord_control, execute_social_chat, get_chrome_executable, page.evaluate, page.get_by_role, page.get_by_role('button', name='Deafen', exact=True).count, page.get_by_role('button', name='Disconnect').count, page.goto, page.locator, page.locator('#composer').fill, page.locator('#composer').inner_text, playwright.chromium.launch, pytest.mark.parametrize, route.fulfill, run

### tests/test_source_grounding.py

Imports: actions.fetch_webpage, actions.screen_processor, actions.web_research, actions.web_search, actions.web_search_providers, asyncio, core.intent_router, core.tool_registry, datetime, json, main, pytest, tests.test_runtime_glitches, threading, types, ui, unittest.mock

Calls inspected: (datetime.now(timezone.utc) + timedelta(days=2)).isoformat, (datetime.now(timezone.utc) - timedelta(days=age)).isoformat, AsyncMock, JarvisLive._execute_tool, MagicMock, MainWindow._capture_analysis_frame, RuntimeError, SimpleNamespace, ToolResult, ValueError, _relevant_results, analyze_screen_vision, answer_from_pages, any, asyncio.run, audit_ok, bool, brain.generate_response.assert_not_called, classify_intent, client.models.generate_content.assert_not_called, datetime.now, fetch.assert_called_once, fetch_webpage, fn, get.assert_called_once, json.dumps, len, live._dispatch_voice_to_pipeline.assert_not_called, live.audio_in_queue.empty, live.speak.assert_called_once_with, live_fixture, model_claim, packet, page, patch, pytest.mark.parametrize, request.get, request['event'].is_set, run_packets, search_data, str, threading.Event, timedelta, type, vision_fixture, web_search_tool, window.hide.assert_called_once, window.showMaximized.assert_called_once

### tests/test_sports_intelligence_stage6.py

Imports: actions.sports_intelligence, core.intent_router

Calls inspected: ' '.join, _page, _parse_cricbuzz_score, _parse_ffws_overall, _parse_ffws_sportsdunia, _parse_indian_express_score, _parse_tsg_sportskeeda, _parse_tsg_talkesport, all, any, build_sports_queries, classify_intent, classify_sports_query, extract_structured_sports_data, len, query.casefold, rank_evidence, url.split

### tests/test_sports_intelligence_stage611.py

Imports: actions.sports_intelligence

Calls inspected: _source_page, extract_structured_sports_data, url.split

### tests/test_stage3_search_intelligence.py

Imports: actions, actions.fetch_webpage, actions.web_research, actions.web_search, actions.web_search_providers, bs4, core.intent_router, pytest, unittest.mock

Calls inspected: BeautifulSoup, Response, TimeoutError, _extract_html_tables, _freshness_metadata, _normalize_search_results, classify_intent, fetch_webpage.fetch_webpage, google.assert_not_called, len, metadata['published_date'].startswith, metadata['updated_date'].startswith, monkeypatch.setattr, patch, patch.dict, prefs.update_search_preferences, pytest.fail, pytest.mark.parametrize, range, serper.assert_not_called, web_search._provider_search, web_search._search_cache._cache.clear, web_search.get_search_provider_health, web_search.web_search_structured

### tests/test_stage712_voice_acceptance_runner.py

Imports: tools.stage7_1_2_voice_acceptance

Calls inspected: AssertionError, _resolve_device, monkeypatch.setattr

### tests/test_study_media_contacts.py

Imports: actions.browser_automation, actions.browser_search, actions.contact_directory, actions.google_contacts_browser, actions.web_search, actions.windows_whatsapp_desktop_executor, actions.youtube_browser, actions.youtube_video, asyncio, core.command_pipeline, core.command_sequence, core.important_contact_watcher, core.intent_router, core.study_documents, json, main, pptx, pptx.util, pytest, threading, types, unittest.mock

Calls inspected: AsyncMock, BrowserAutomationEngine.__new__, Inches, JarvisLive.__new__, MagicMock, Presentation, RuntimeError, SimpleNamespace, TimeoutError, _export_contacts, _search, all, analyze.assert_not_called, asyncio.run, attachment._public_topic, attachment.analyze_document, attachment.extract_document, attachment.find_resources, attachment.handle_attachment_command, attachment.study_document, b''.join, browser.assert_called_once, classify_intent, deck.save, deck.slides.add_slide, directory.CLIENT.write_text, directory.DIRECTORY.exists, directory.DIRECTORY.read_text, directory.contact_directory, directory.import_contacts, directory.resolve_saved_contact, directory.sync_google, engine.run, enumerate, execute.assert_not_called, f'{n:010d} 00000 n \n'.encode, file.read_text, file.write_bytes, file.write_text, future.cancel.assert_called_once, handle_attachment_command, json.dumps, json.loads, len, live._on_text_command, live._show_ready_voice_state, live.ui.set_state.assert_called_once_with, module.ImportantContactWatcher, module._get_transcript, module.search_videos, monkeypatch.setattr, object, offsets.append, page.get_by_role.assert_not_called, patch, patch.dict, patch.object, playback_verified, process_user_command, pytest.mark.parametrize, pytest.raises, read.call_args.args[0]['file_path'].endswith, reset_conversation_context, resolve_contact_ambiguity, result[0]['url'].endswith, review_candidates, slide.shapes.add_table, split_sequence, str, str(i).encode, str(len(stream)).encode, str(xref).encode, study.assert_called_once, table.cell, threading.RLock, video_id, watcher.add_important_contact, web_search_structured

### tests/test_telegram_cdp.py

Imports: actions.telegram_automation, unittest, unittest.mock

Calls inspected: len, mock_chrome.assert_called_once, patch, resolve_telegram_contact, self.assertEqual, self.assertFalse, self.assertIn, self.assertTrue, telegram_read_messages, unittest.main

### tests/test_tools.py

Imports: core.security, core.tool_registry, pathlib, sys

Calls inspected: Path, Path(__file__).resolve, Tool, ToolRegistry, args.get, print, reg.execute_tool, reg.get_tool, reg.list_tools, reg.register, str, sys.path.insert, test_tool_registry_unit

### tests/test_ultimate_awareness.py

Imports: agent.awareness.calendar_provider, agent.awareness.camera_provider, agent.awareness.email_provider, agent.awareness.instagram_provider, agent.awareness.permissions, agent.awareness.screen_provider, agent.awareness.status_model, agent.awareness.whatsapp_provider, agent.context_engine, agent.proactive_engine, unittest, unittest.mock

Calls inspected: camera_provider.enable, context_engine.get_current_context, ctx.get, permission_manager.set_permission, privacy_mode_manager.enable_privacy_mode, privacy_mode_manager.resume_awareness, proactive_engine.evaluate_proactive_speech, proactive_engine.score_event, proactive_engine.set_system_state, screen_provider.enable, self.assertEqual, self.assertIn, self.assertIsNone, status_registry.get_summary_string, status_registry.update_status, unittest.main

### tests/test_universal_app_launcher.py

Imports: actions.application_launch_executor, actions.open_app, actions.universal_app_resolver, core.command_pipeline, core.intent_router, os, pathlib, sys, unittest

Calls inspected: ApplicationLaunchExecutor, Path, Path(__file__).resolve, UniversalApplicationResolver, classify_intent, desc_chrome.normalized_name.lower, desc_edge.normalized_name.lower, desc_notepad.display_name.lower, desc_vscode.display_name.lower, desc_vscode.normalized_name.lower, len, open_app_structured, print, process_user_command, res['message'].lower, res_calc.get, res_fail.get, res_fail['message'].lower, res_multi.get, res_note.get, self.assertEqual, self.assertFalse, self.assertGreater, self.assertIn, self.assertIsNone, self.assertIsNotNone, self.assertTrue, self.resolver.catalog.get_catalog, self.resolver.resolve_application, str, sys.path.insert, unittest.main

### tests/test_universal_control.py

Imports: actions.app_first_routing, actions.app_registry, actions.discord_automation, actions.mic_control, actions.social_platform_resolver, core.command_pipeline, core.important_contact_watcher, core.intent_router, core.ollama_provider, core.register_tools, core.security, core.tool_registry, main, os, pathlib, sys, time, unittest, unittest.mock

Calls inspected: (assets_dir / 'jarvis_3d_core.html').exists, (assets_dir / 'jarvis_3d_core_holographic.html').exists, (assets_dir / 'jarvis_holographic_ui.html').exists, Exception, JarvisLive, MagicMock, Path, Path(__file__).resolve, any, auto_start_ollama, check_ollama_health, classify_intent, default_important_watcher.add_important_contact, default_important_watcher.is_important_contact, default_important_watcher.process_incoming_message, default_important_watcher.remove_important_contact, default_security_manager.classify_risk, default_tool_registry.list_tools, discord_provider.deafen, discord_provider.disconnect_voice, discord_provider.join_voice, discord_provider.mute, discord_provider.read_messages, discord_provider.send_message, ensure_ollama_ready, generate_ollama_response, get_conversation_context, handle_mic_command, hasattr, initialize_all_tools, is_ollama_available, live.set_speaking, patch, process_user_command, provider.join_voice, reset_conversation_context, resolve_app, resolve_app_or_web_target, resolve_social_platform, self.assertEqual, self.assertFalse, self.assertIn, self.assertIsNone, self.assertIsNotNone, self.assertLess, self.assertTrue, set_pending_disambiguation, set_pending_important_message, str, sys.path.insert, time.time, unittest.main

### tests/test_universal_desktop_control.py

Imports: actions.app_registry, actions.mic_control, actions.system_telemetry, core.command_pipeline, pathlib, time, typing, ui, unittest

Calls inspected: HoloBridge, MockHUD, MockUI, Path, Path(__file__).resolve, get_active_windows_info, get_audio_devices_info, get_battery_info, get_cpu_info, get_disk_info, get_gpu_info, get_installed_apps_info, get_jarvis_mic_enabled, get_memory_info, get_mic_states, get_network_info, get_process_info, handle_mic_command, hasattr, html_path.read_text, is_app_installed, len, process_user_command, res.get, res1.get, res2.get, resolve_app, self.assertEqual, self.assertFalse, self.assertGreater, self.assertGreaterEqual, self.assertIn, self.assertIsInstance, self.assertIsNotNone, self.assertTrue, self.hud.setMicState, self.logs.append, self.mock_ui.set_muted, set_jarvis_mic_enabled, text_res.get, unittest.main, voice_res.get

### tests/test_universal_social_automation.py

Imports: actions.mobile_pc_gateway, actions.notification_engine, actions.service_discovery, actions.social_actions, actions.universal_calls_sms, actions.universal_messaging, core.intent_router, core.register_tools, core.tool_registry, pathlib, sys, unittest

Calls inspected: ImportanceFilter.classify, Path, Path(__file__).resolve, classify_intent, default_tool_registry._tools.keys, discover_communication_services, execute_social_action, get_unified_connection_status, initialize_all_tools, intent_1.get, intent_2.get, intent_3.get, len, list, mobile_pc_gateway.is_android_online, mobile_pc_gateway.route_cross_device_action, notification_aggregator.add_notification, notification_aggregator.get_summary, res.get, res.get('message').lower, res_send.get, res_yt.get, resolve_recipient_contact, self.assertEqual, self.assertFalse, self.assertGreater, self.assertIn, self.assertTrue, send_universal_message, str, summary.get, summary_res.get, sys.path.insert, unittest.main, universal_service_registry.discover_services

### tests/test_voice.py

Imports: actions.desktop_shortcut, main, pathlib, sys, threading, time

Calls inspected: JarvisLive, MockUI, Path, Path(__file__).resolve, jarvis.set_speaking, print, res.get, self.logs.append, setup_desktop_shortcut, str, sys.path.insert, test_desktop_shortcut, test_voice_pipeline_state_machine, time.sleep, time.time

### tests/test_voice_call_recovery.py

Imports: actions.whatsapp_desktop_icons, actions.youtube_browser, asyncio, core.tts_engine, datetime, email.utils, httpx, pytest, tests.test_runtime_glitches, types, unittest.mock

Calls inspected: AsyncMock, MagicMock, OSError, Session, SimpleNamespace, __import__, __import__('time').monotonic, _voice_retry_seconds, asyncio.run, click.assert_called_once_with, client.post.assert_awaited_once, datetime.now, engine._sapi_voice.Speak.assert_not_called, engine._speak_natural, engine._speech_queue.put, engine._worker_loop, engine.speak, execute_icon_call, factory.assert_called_once, factory.assert_not_called, format_datetime, httpx.HTTPStatusError, httpx.Request, httpx.Response, iter, len, next, patch, patch.object, primary.assert_called_once, primary.assert_not_called, pytest.mark.parametrize, quota_error, search_videos, speech_fixture, timedelta

### tests/test_voice_chat_parity.py

Imports: actions.chrome_profile, actions.social_chat, actions.whatsapp_desktop_visual, asyncio, core, core.command_pipeline, core.intent_router, core.tool_registry, json, main, pathlib, playwright.async_api, pytest, threading, types, unittest.mock

Calls inspected: (Path(__file__).resolve().parent.parent / 'assets' / 'jarvis_holographic_ui.html').read_text, AsyncMock, JarvisLive.__new__, JarvisLive.__new__(JarvisLive)._voice_is_addressed, MagicMock, Path, Path(__file__).resolve, RuntimeError, Session, SimpleNamespace, ToolResult, WhatsAppObservation.__new__, __import__, __import__('time').monotonic, _execute_visual, _remember_social_target, _resolve_social_follow_up, _search_query_matches, all, any, async_playwright, asyncio.CancelledError, asyncio.Queue, asyncio.run, browser.close, browser.new_context, browser.new_page, call, call.assert_called_once_with, classify_intent, command_pipeline._collect_send_details, context.new_page, context.route, execute.assert_called_once_with, execute.assert_not_called, execute_social_chat, execute_visual, get_chrome_executable, html.index, initialize.assert_called_once, json.loads, len, line, live._apply_conversation_control, live._dispatch_voice_to_pipeline.assert_not_called, live._ensure_windows_mic_unmuted, live._execute_text_command, live._execute_tool, live._execute_tool.assert_awaited_once_with, live._on_text_command, live._publish_voice_health, live._receive_audio, live._send_realtime, live._voice_is_addressed, live.audio_in_queue.empty, live.audio_in_queue.put_nowait, live.audio_in_queue.put_nowait.assert_called_once_with, live.out_queue.put, live.speak.assert_called_once_with, live.tts_engine.barge_in_stop.assert_called_once, live.ui.set_state.assert_called_once_with, live.ui.write_log.assert_called_once_with, object, packet, page.add_script_tag, page.evaluate, page.goto, page.locator, page.locator('#' + input_id).fill, page.locator('#' + input_id).input_value, page.locator('#resp-text').inner_text, page.set_content, parse_social_command, patch, path.read_text, path.with_suffix, path.with_suffix('.tmp').exists, playwright.chromium.launch, press.assert_not_called, process_user_command, pytest.fixture, pytest.mark.parametrize, pytest.raises, range, reset_conversation_context, route.fulfill, run, search_results.click_line.assert_called_once_with, sent[0]['payload'].endswith, set, state.lines.append, state.search_control, str, threading.RLock

### tests/test_voice_foundation_stage71.py

Imports: core.voice_foundation

Calls inspected: 1000 .to_bytes, ConversationState, WakeWordDetector, WakeWordDetector().detect, audio_rms_int16, detector.detect, state.activate, state.expired, state.pause, state.refresh

### tests/test_web_automation.py

Imports: actions.chrome_profile, actions.college_schedule, actions.instagram_automation, actions.telegram_automation, actions.web_search, actions.whatsapp_automation, core.intent_router, datetime, unittest, unittest.mock

Calls inspected: ScheduleQueryEngine, classify_intent, detect_web_search_intent, engine.get_today_schedule, engine.query_schedule_natural, instagram_create_post, patch, res.get, res.get('message', '').lower, resolve_chrome_profile, resolve_contact, resolve_telegram_contact, sanitize_web_url, self.assertEqual, self.assertFalse, self.assertIn, self.assertIsNone, self.assertTrue, unittest.main, whatsapp_make_call, whatsapp_read_messages, whatsapp_send_message

### tests/test_web_first_master.py

Imports: actions.chrome_profile, actions.open_app, actions.telegram, actions.web_registry, actions.web_search, actions.whatsapp, core.intent_router, json, os, pathlib, sys, unittest, unittest.mock

Calls inspected: Path, Path(__file__).resolve, Path(res['path']).is_dir, classify_intent, cmd_args[0].lower, detect_web_search_intent, mock_popen.assert_called_once, open_app_structured, open_url_in_yajat_chrome, open_website_in_yajat_profile, patch, redact_secrets, res.get, res.get('display_name', '').lower, resolve_chrome_profile, resolve_website_url, sanitize_web_url, self.assertEqual, self.assertFalse, self.assertIn, self.assertIsNone, self.assertIsNotNone, self.assertNotEqual, self.assertNotIn, self.assertTrue, str, sys.path.insert, unittest.main

### tests/test_web_reliability.py

Imports: actions.fetch_webpage, actions.web_research, actions.web_search, bs4, json, pytest, tests.test_source_grounding, unittest.mock

Calls inspected: BeautifulSoup, MagicMock, _page_dates, _prepare_search_query, _requires_fresh_sources, answer.call_args.args[1]['results'][0]['url'].endswith, answer_from_pages, audit_ok, brain.assert_not_called, json.dumps, model_claim, page, patch, pytest.mark.parametrize, search_data, web_search_tool

### tests/test_web_search.py

Imports: actions.fetch_webpage, actions.web_search, actions.web_search_providers, core.register_tools, core.tool_registry, pathlib, sys, unittest, unittest.mock

Calls inspected: MagicMock, Path, Path(__file__).resolve, _sanitize_untrusted_text, _search_cache.get, _search_cache.set, detect_web_search_intent, fetch_webpage, format_search_results_with_sources, init_search_providers, initialize_all_tools, len, patch, raw_html.encode, search_duckduckgo, search_google_custom, self.assertEqual, self.assertFalse, self.assertIn, self.assertIsInstance, self.assertIsNone, self.assertIsNotNone, self.assertNotIn, self.assertTrue, str, sys.path.insert, unittest.main, web_search, web_search_structured

### tests/test_web_search_stage2.py

Imports: actions.web_search, actions.web_search_providers, core.register_tools, os, requests, unittest.mock

Calls inspected: MagicMock, ValueError, _get_env_key, _response, _search_cache._cache.clear, answer.assert_not_called, default_tool_registry.get_tool, default_tool_registry.list_tools, get.assert_not_called, len, patch, patch.dict, post.assert_not_called, search_duckduckgo, search_google_custom, search_serper, set, set(('title', 'url', 'snippet', 'source', 'date')).issubset, web_search_structured, web_search_tool

### tests/test_whatsapp_delivery.py

Imports: actions.whatsapp, actions.whatsapp_automation, asyncio, pathlib, sys, unittest, unittest.mock

Calls inspected: AsyncMock, MagicMock, Path, Path(__file__).resolve, _async_whatsapp_send, asyncio.run, patch, resolve_contact, self.assertEqual, self.assertFalse, self.assertIn, self.assertTrue, str, sys.path.insert, unittest.main, whatsapp_send_message

### tests/test_whatsapp_full_action_automation.py

Imports: actions.open_app, actions.whatsapp, actions.whatsapp_automation, asyncio, core.intent_router, core.register_tools, core.tool_registry, pathlib, sys, unittest, unittest.mock

Calls inspected: AsyncMock, MagicMock, Path, Path(__file__).resolve, asyncio.run, asyncio.sleep, call_res.get, classify_intent, core.register_tools.initialize_all_tools, default_tool_registry.execute_tool, default_tool_registry.list_tools, msg_res.get, patch, res.get, res['message'].lower, resolve_whatsapp_contact, self.assertEqual, self.assertFalse, self.assertIn, self.assertTrue, str, sys.path.insert, unittest.main, vcall_res.get, whatsapp_make_call, whatsapp_open_chat, whatsapp_send_message

### tests/test_whatsapp_production_upgrade.py

Imports: actions.whatsapp, actions.whatsapp_automation, actions.windows_whatsapp_desktop_executor, core.command_pipeline, core.intent_router, core.tool_registry, core.verification, os, re, sys, unittest, unittest.mock

Calls inspected: ToolResult, classify_intent, desktop.start, execute.assert_not_called, os.path.abspath, os.path.dirname, parse_whatsapp_command, patch, process_user_command, res.get, reset_conversation_context, resolve_contact_ambiguity, self.addCleanup, self.assertEqual, self.assertIn, self.assertNotEqual, self.assertNotIn, self.assertTrue, str, sys.path.insert, unittest.main, verify_whatsapp_launched, whatsapp

### tests/test_whatsapp_upgrade.py

Imports: actions.send_message, actions.whatsapp, actions.whatsapp_automation, core.intent_router, json, time, unittest, unittest.mock

Calls inspected: classify_intent, load_autoreply_config, load_autoreply_state, mock_reply.assert_called_once, mock_reply.assert_not_called, mock_reply.reset_mock, mock_whatsapp.assert_called_once_with, patch, resolve_contact, save_autoreply_config, save_autoreply_state, self.assertEqual, self.assertFalse, self.assertIn, self.assertTrue, send_message, unittest.main, whatsapp_check_auto_reply, whatsapp_make_call, whatsapp_read_messages, whatsapp_send_message, whatsapp_set_auto_reply

### tests/test_windows_whatsapp_desktop.py

Imports: actions.universal_messaging, actions.windows_whatsapp_desktop_executor, core.command_pipeline, os, sys, unittest, unittest.mock

Calls inspected: amb.get, call_state_machine.transition_to, det1.get, det2.get, focus_installed_whatsapp_desktop, focus_running_whatsapp, is_whatsapp_user_action_requested, mock_launch.assert_not_called, os.path.abspath, os.path.dirname, os.path.join, patch, process_user_command, res.get, res1.get, res2.get, res_ans.get, res_dec.get, res_end.get, res_v.get, res_v.get('message').lower, res_vid.get, res_vid.get('message').lower, resolve_contact_ambiguity, self.assertEqual, self.assertFalse, self.assertIn, self.assertNotEqual, self.assertRaises, self.assertTrue, send_universal_message, send_windows_whatsapp_desktop_message, set_whatsapp_user_action_requested, sys.path.insert, unittest.main, windows_whatsapp_desktop_executor.detect_incoming_call, windows_whatsapp_desktop_executor.execute_answer_call, windows_whatsapp_desktop_executor.execute_decline_call, windows_whatsapp_desktop_executor.execute_end_call, windows_whatsapp_desktop_executor.execute_send_message, windows_whatsapp_desktop_executor.execute_video_call, windows_whatsapp_desktop_executor.execute_voice_call

### tests/test_youtube_stage5_intelligence.py

Imports: actions, actions.youtube_intelligence, actions.youtube_video, asyncio, core.register_tools, types, unittest.mock

Calls inspected: API, Listing, SimpleNamespace, Transcript, all, callable, default_tool_registry.list_tools, extract_description_chapters, extract_native_chapters, fetch_video_metadata, len, module.fetch_transcript, module.search_video_metadata, module.transcript_at, monkeypatch.setattr, patch, request.assert_not_called, result['timestamp_url'].endswith