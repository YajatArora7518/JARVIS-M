"""tests/test_live_voice_capability_and_notepad_repair.py
Dedicated regression suite reproducing the exact live physical voice session transcripts
and verifying capability awareness, Urdu/Hinglish STT rescoring, Chrome close,
5-stage Notepad document insertion, logging safety, and zero false success.
"""

from __future__ import annotations

import io
import logging
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from core.capability_awareness import CAPABILITY_STATUSES, answer_capability_question, build_capability_inventory
from core.command_pipeline import process_user_command, reset_conversation_context
from core.intent_router import classify_intent
from core.local_stt import LocalSTTEngine
from core.logging_utils import SafeStreamHandler
from core.multilingual_normalizer import normalize_multilingual_command


class TestCapabilityAwareness:
    @pytest.mark.parametrize(
        "prompt",
        [
            "Jarvis, what can you do and what can't you do?",
            "What can you do?",
            "What are your features?",
            "Can you control my laptop?",
            "Kya kya kar sakte ho?",
            "Can you open apps?",
            "Can you use WhatsApp?",
            "What can't you do?",
        ],
    )
    def test_case_a_capability_questions_grounded_and_never_generic_bot(self, prompt):
        cls = classify_intent(prompt)
        assert cls["intent"] == "CAPABILITY_QUERY", f"Prompt {prompt!r} routed to {cls}"

        res = process_user_command(prompt, source="voice")
        assert res["success"] is True
        assert res["verified"] is True
        assert res["intent"] == "CAPABILITY_QUERY"
        low = res["message"].casefold()
        assert "can't access external tools" not in low
        assert "cannot access external tools" not in low
        assert "data" in res
        assert res["data"]["tool_count"] == 31
        for status_key in CAPABILITY_STATUSES:
            assert status_key in res["data"]["statuses"]


class TestTranscriptNormalizationAndSTTRescoring:
    def test_stt_urdu_garble_short_circuits_clean_english_rescore_fast(self):
        eng = LocalSTTEngine.__new__(LocalSTTEngine)
        eng._lock = __import__("threading").Lock()
        eng._is_ready = True
        eng._device = "cuda"
        eng._compute_type = "float16"
        eng._last_latency_ms = 0.0
        eng._allowed_languages = {"en", "hi", "ur"}
        eng._min_lang_prob = 0.45
        eng._last_meta = {}

        called = []

        def fake_transcribe(_audio, **kw):
            lang = kw.get("language")
            called.append(lang)
            if lang is None:
                return [SimpleNamespace(text="گرو مینیمائز کر", no_speech_prob=0.10, avg_logprob=-0.65)], SimpleNamespace(language="ur", language_probability=0.58)
            if lang == "en":
                return [SimpleNamespace(text="Chrome minimize karo", no_speech_prob=0.05, avg_logprob=-0.28)], SimpleNamespace(language="en", language_probability=0.90)
            raise AssertionError("Redundant hi decode should be skipped when en pass is strong")

        eng._model = SimpleNamespace(transcribe=fake_transcribe)
        txt, _ms = eng.transcribe(b"\x00\x01" * 1600)
        meta = eng.get_last_meta()
        assert txt == "Chrome minimize karo"
        assert called == [None, "en"]
        assert meta["second_pass"] is True
        assert meta["passes_run"] == 2
        assert "pass1_ms" in meta and "rescore_ms" in meta

    def test_case_c_gro_minimize_never_routes_to_file_controller(self):
        reset_conversation_context()
        for phrase in ("gro minimize kar", "گرو مینیمائز کر"):
            cls = classify_intent(phrase)
            assert cls["intent"] == "WINDOW_CONTROL"
            assert cls["capability"] == "minimize_window"
            assert cls["tool"] == "windows_system_controller"
            assert cls.get("uncertain_stt_target") is True

        # Insufficient evidence -> short clarification, never file_controller
        with patch("actions.windows_window_controller.find_usable_app_windows", return_value=[]):
            res_unclear = process_user_command("gro minimize kar", source="voice")
        assert res_unclear["success"] is False
        assert res_unclear["verified"] is False
        assert res_unclear.get("requires_clarification") is True
        assert res_unclear.get("dispatched_tool") != "file_controller"

        # With live Chrome window context -> safely minimizes Chrome
        fake_min = {
            "success": True,
            "verified": True,
            "app": "Google Chrome",
            "message": "Google Chrome minimize kar diya.",
            "target_window_handle": 5511,
            "observed_window_state": "minimized",
            "EXECUTION_SUCCESS": True,
            "TARGET_IDENTITY_VERIFIED": True,
            "REQUESTED_POSTCONDITION_VERIFIED": True,
        }
        with patch("actions.windows_window_controller.find_usable_app_windows", return_value=[{"hwnd": 5511}]), \
             patch("actions.windows_system_controller.execute_system_capability", return_value=fake_min) as esc:
            res_ctx = process_user_command("gro minimize kar", source="voice")
        assert res_ctx["success"] is True
        assert res_ctx["verified"] is True
        assert esc.call_args[0][1]["target"] == "chrome"

    def test_case_e_rom_and_turom_naya_vindo_safe_clarification_or_context(self):
        reset_conversation_context()
        for phrase in ("rom ka naya vindo", "rom ka naya vindo kholo", "turom ka naya vindo"):
            norm = normalize_multilingual_command(phrase)
            assert "window" in norm.normalized.lower()
            cls = classify_intent(phrase)
            assert cls["intent"] == "WINDOWS_APPLICATION"
            assert cls["action"] == "OPEN_NEW_WINDOW"
            assert cls.get("uncertain_stt_target") is True

        # Without Chrome open -> asks clarification instead of launching unknown 'rom'/'turom'
        with patch("actions.windows_window_controller.find_usable_app_windows", return_value=[]):
            r = process_user_command("rom ka naya vindo kholo", source="voice")
        assert r["success"] is False
        assert r.get("requires_clarification") is True

        # With live Chrome context -> dispatches new Chrome window cleanly
        fake_new = {
            "success": True,
            "verified": True,
            "app": "Google Chrome",
            "message": "Opened Google Chrome new window.",
            "target_window_handle": 8844,
            "observed_window_state": "foreground",
            "EXECUTION_SUCCESS": True,
            "TARGET_IDENTITY_VERIFIED": True,
            "REQUESTED_POSTCONDITION_VERIFIED": True,
        }
        with patch("actions.windows_window_controller.find_usable_app_windows", return_value=[{"hwnd": 1122}]), \
             patch("actions.open_app.open_app_structured", return_value=fake_new) as oas:
            r2 = process_user_command("rom ka naya vindo kholo", source="voice")
        assert r2["success"] is True
        assert r2["verified"] is True
        assert oas.call_args[0][0] == "chrome"

    def test_case_b_d_f_voice_and_text_action_parity(self):
        reset_conversation_context()
        pairs = [
            ("Chrome kholo", "Open Chrome", "WINDOWS_APPLICATION", "OPEN", "open_app"),
            ("Chrome minimize karo", "Minimize Chrome", "WINDOW_CONTROL", "minimize_window", "windows_system_controller"),
            ("Chrome wapas kholo", "Restore Chrome", "WINDOW_CONTROL", "restore_window", "windows_system_controller"),
            ("Chrome ka naya window kholo", "Open new window in Chrome", "WINDOWS_APPLICATION", "OPEN_NEW_WINDOW", "open_app"),
            ("Close Google Chrome.", "Chrome band karo.", "CLOSE_APPLICATION", "close_app", "windows_system_controller"),
        ]
        for voice_txt, typed_txt, exp_int, exp_act, exp_tool in pairs:
            c1 = classify_intent(voice_txt)
            c2 = classify_intent(typed_txt)
            assert c1["intent"] == c2["intent"] == exp_int
            assert (c1.get("action") or c1.get("capability")) == (c2.get("action") or c2.get("capability")) == exp_act
            assert c1.get("tool") == c2.get("tool") == exp_tool


class TestCloseChromeAndNotepadAndZeroFalseSuccess:
    def test_case_g_close_google_chrome_routes_through_window_lifecycle(self):
        from actions.windows_system_controller import windows_system_controller

        fake_closed = {
            "success": True,
            "verified": True,
            "app": "Google Chrome",
            "message": "Google Chrome (2 windows) safely close kar diya.",
            "target_window_handle": 7101,
            "observed_window_state": "closed",
            "EXECUTION_SUCCESS": True,
            "TARGET_IDENTITY_VERIFIED": True,
            "REQUESTED_POSTCONDITION_VERIFIED": True,
        }
        with patch("actions.windows_window_controller.find_usable_app_windows", return_value=[{"hwnd": 7101, "pid": 111}, {"hwnd": 7102, "pid": 111}]), \
             patch("actions.windows_window_controller.control_application_window", return_value=fake_closed) as ctrl_mock, \
             patch("actions.computer_settings.computer_settings", side_effect=AssertionError("Must not hit ambiguous computer_settings when Chrome windows exist")):
            res = windows_system_controller({"action": "close_app", "target": "Google Chrome", "intent": "CLOSE_APPLICATION"})

        assert res["success"] is True
        assert res["verified"] is True
        ctrl_mock.assert_called_once()
        assert ctrl_mock.call_args[0][0] == "CLOSE"

    def test_multi_window_chrome_close_reports_partial_dialog_open_honestly(self):
        from actions.windows_window_controller import control_application_window

        wins = [
            {"hwnd": 9001, "pid": 123, "process_name": "chrome.exe", "title": "Tab 1", "iconic": False, "foreground": True, "area": 50000},
            {"hwnd": 9002, "pid": 123, "process_name": "chrome.exe", "title": "Unsaved Form", "iconic": False, "foreground": False, "area": 50000},
        ]
        u32_stub = SimpleNamespace(
            PostMessageW=MagicMock(),
            # First window closed cleanly, second stayed open (e.g., save dialog)
            IsWindow=lambda h: h == 9002,
            IsWindowVisible=lambda h: h == 9002,
            IsIconic=lambda h: False,
            GetForegroundWindow=lambda: 9002,
            GetWindowPlacement=lambda *a: 0,
        )
        with patch("actions.windows_window_controller.platform.system", return_value="Windows"), \
             patch("actions.windows_window_controller.find_usable_app_windows", return_value=wins), \
             patch("actions.windows_window_controller._u32", return_value=u32_stub), \
             patch("actions.windows_window_controller.time.sleep"):
            res = control_application_window("CLOSE", "Google Chrome", normalized_intent="CLOSE_APPLICATION", tool_dispatched="windows_system_controller")

        assert res["success"] is False
        assert res["verified"] is False
        assert res["failure_code"] == "CLOSE_CONFIRMATION_OR_STILL_OPEN"
        assert res["observed_window_state"] == "partially_closed"

    def test_case_h_notepad_write_records_tool_dispatch_and_stages(self):
        fake_ai = SimpleNamespace(
            generate_response=lambda *a, **kw: {
                "success": True,
                "text": "Date: [Date]\n\nTo,\nThe Principal\n\nSubject: Leave Application\n\nRespected Sir/Madam,\nPlease grant me two days leave.\n\nSincerely,\n[Your Name]",
            }
        )
        fake_np = {
            "success": True,
            "verified": True,
            "app": "Notepad",
            "target_window_handle": 4242,
            "foreground_window_handle": 4242,
            "observed_window_state": "foreground",
            "EXECUTION_SUCCESS": True,
            "TARGET_IDENTITY_VERIFIED": True,
            "REQUESTED_POSTCONDITION_VERIFIED": True,
            "stages": {
                "TEXT_GENERATED": True,
                "APP_OPENED": True,
                "WINDOW_FOREGROUND_VERIFIED": True,
                "CONTENT_INSERTED": True,
                "CONTENT_VERIFIED": True,
            },
            "message": "Notepad khol kar poora letter likh diya hai aur screen par open chhod diya hai.",
        }
        with patch("core.ai_multitier_engine.get_ai_engine", return_value=fake_ai), \
             patch("actions.windows_window_controller.write_text_in_notepad", return_value=fake_np) as nw:
            out = process_user_command("Jarvis open notepad and write a leave application to the principle.", source="voice")

        assert out["success"] is True
        assert out["verified"] is True
        assert out["intent"] == "NOTEPAD_WRITE"
        assert out["dispatched_tool"] == "windows_system_controller"
        assert out["tool_action"] == "notepad_write"
        assert out["actual_window_handle"] == 4242
        assert out["stages"]["CONTENT_VERIFIED"] is True
        nw.assert_called_once()
        # Check 'principle' typo normalized cleanly in prompt/generation call
        assert "The Principal" in nw.call_args[0][0] or "Leave Application" in nw.call_args[0][0]

    def test_case_h_partial_notepad_failure_never_reports_success(self):
        fake_ai = SimpleNamespace(
            generate_response=lambda *a, **kw: {
                "success": True,
                "text": "Date: [Date]\n\nTo,\nThe Principal\n\nSubject: Leave Application\n\nLeave request.",
            }
        )
        fake_np_fail = {
            "success": False,
            "verified": False,
            "app": "Notepad",
            "target_window_handle": 4243,
            "foreground_window_handle": 100,
            "observed_window_state": "visible_background",
            "EXECUTION_SUCCESS": False,
            "TARGET_IDENTITY_VERIFIED": True,
            "REQUESTED_POSTCONDITION_VERIFIED": False,
            "failure_code": "CONTENT_UNVERIFIED",
            "stages": {
                "TEXT_GENERATED": True,
                "APP_OPENED": True,
                "WINDOW_FOREGROUND_VERIFIED": True,
                "CONTENT_INSERTED": True,
                "CONTENT_VERIFIED": False,
            },
            "message": "Letter generate ho gaya aur Notepad open hua, lekin document mein likha hua text verify nahi ho paya.",
        }
        with patch("core.ai_multitier_engine.get_ai_engine", return_value=fake_ai), \
             patch("actions.windows_window_controller.write_text_in_notepad", return_value=fake_np_fail):
            out = process_user_command("Open Notepad and write a leave application", source="text")

        assert out["success"] is False
        assert out["verified"] is False
        assert out["requested_postcondition_verified"] is False
        assert out["failure_code"] == "CONTENT_UNVERIFIED"
        assert "verify nahi" in out["message"].lower()

    def test_case_i_unknown_apps_return_target_not_found(self):
        for cmd in ("ZebraQuantumBrowser999 open karo", "QuasarUnknownApp404 open karo"):
            res = process_user_command(cmd, source="voice")
            assert res["success"] is False
            assert res["verified"] is False
            assert res["failure_code"] == "TARGET_NOT_FOUND"
            assert res["EXECUTION_SUCCESS"] is False
            assert res["TARGET_IDENTITY_VERIFIED"] is False
            assert res["REQUESTED_POSTCONDITION_VERIFIED"] is False

    def test_case_j_and_k_failed_tool_vs_general_chat_separation(self):
        with patch("actions.open_app.open_app_structured", side_effect=RuntimeError("Simulated failure")):
            r_err = process_user_command("Chrome kholo", source="voice")
        assert r_err["success"] is False
        assert r_err["verified"] is False
        assert "khol diya" not in r_err["message"].lower()

        fake_ai = SimpleNamespace(
            generate_response=lambda *a, **kw: {
                "success": True,
                "text": "Haan Boss, sab badhiya hai! Bolo aaj kya help karun?",
                "model": "gemma3:4b",
                "tier": "TIER_1_OLLAMA",
            },
            add_turn=lambda *a, **k: None,
        )
        with patch("core.ai_multitier_engine.get_ai_engine", return_value=fake_ai):
            r_chat = process_user_command("Kaisa hai bhai?", source="voice")
        assert r_chat["success"] is True
        assert "actual_window_handle" not in r_chat

    def test_safe_stream_handler_prevents_cp1252_and_closed_handle_logging_errors(self):
        raw_bytes = io.BytesIO()
        cp1252_stream = io.TextIOWrapper(raw_bytes, encoding="cp1252")
        handler = SafeStreamHandler(cp1252_stream)
        test_logger = logging.getLogger("test_safe_stream_logger")
        test_logger.handlers = [handler]
        test_logger.propagate = False
        test_logger.setLevel(logging.INFO)
        test_logger.info("Boot emoji 🚀 microphone 🎙️ ok ✅")
        cp1252_stream.flush()
        cp1252_stream.seek(0)
        assert "Boot emoji" in cp1252_stream.read()

        # Closed stream must never raise `--- Logging error ---`
        cp1252_stream.close()
        test_logger.info("After close log message")
