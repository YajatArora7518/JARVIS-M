"""tests/test_voice_operator_parity.py
Comprehensive parity, normalization, Windows foreground lifecycle,
Notepad writing workflow, and zero-false-success regression tests.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from actions.open_app import open_app, open_app_structured
from actions.windows_system_controller import windows_system_controller
from actions.windows_window_controller import (
    control_application_window,
    write_text_in_notepad,
)
from core.command_pipeline import process_user_command
from core.intent_router import classify_intent, normalize_command_prefix
from core.multilingual_normalizer import normalize_multilingual_command
from core.voice_conversation import natural_action_reply
from core.voice_foundation import BargeInCoordinator, WakeWordDetector


class TestMultilingualVoiceNormalizationAndParity:
    def test_exact_reproduced_failed_transcripts_normalize_and_preserve_raw(self):
        samples = {
            "جارویس کروم کھولو": ("urdu", "jarvis chrome kholo", "WINDOWS_APPLICATION", "OPEN"),
            "کہاں کھولا کروم بھائی کروم کھولنا نیا ونڈو کھول": (
                "urdu",
                "kahan khola chrome bhai chrome kholna naya window khol",
                "WINDOWS_APPLICATION",
                "OPEN_NEW_WINDOW",
            ),
            "बाई, क्रोम को ना मेरे सामने लागिस सब से उपर क्रोम खुलावा दिखे, बैग्राउन में नहीं खोलना है, सामने दिखना जाएं मुझे.": (
                "hindi",
                "",
                "WINDOWS_APPLICATION",
                "OPEN",
            ),
            "گروم کا ونڈو فورگراؤن میں کھول": (
                "urdu",
                "chrome ka window foreground mein khol",
                "WINDOWS_APPLICATION",
                "OPEN",
            ),
            "I want to open Google Chrome in foreground window.": (
                "latin",
                "I want to open Google Chrome in foreground window.",
                "WINDOWS_APPLICATION",
                "OPEN",
            ),
        }
        for raw, (exp_script, exp_norm, exp_intent, exp_act) in samples.items():
            norm_res = normalize_multilingual_command(raw)
            assert norm_res.original == raw
            assert norm_res.script == exp_script
            if exp_norm:
                assert norm_res.normalized == exp_norm
            routed = classify_intent(raw)
            assert routed["query"] == raw
            assert routed["intent"] == exp_intent, f"Failed for {raw}: {routed}"
            assert routed.get("action") == exp_act
            assert str(routed.get("target") or "").lower() in {"chrome", "google chrome"}

    def test_wake_word_and_barge_in_across_scripts(self):
        from core.multilingual_normalizer import normalize_for_routing
        wd = WakeWordDetector()
        bi = BargeInCoordinator()
        for phrase in ("Jarvis, Chrome kholo", "जार्विस, क्रोम खोलो", "جارویس کروم کھولو"):
            m = wd.detect(phrase)
            assert m.matched is True
            assert "chrome" in m.command.lower()
            assert "kholo" in normalize_for_routing(normalize_command_prefix(phrase)).lower()

        for stop_phrase in ("Jarvis ruk", "جارویس رک", "जार्विस रुक", "रुको"):
            assert bi.is_barge_in(stop_phrase) is True

    @pytest.mark.parametrize(
        "variants,exp_intent,exp_target,exp_cap",
        [
            (
                [
                    "open chrome",
                    "Jarvis, Chrome kholo",
                    "जार्विस, क्रोम खोलो",
                    "جارویس کروم کھولو",
                    "Chrome mere samne kholo",
                ],
                "WINDOWS_APPLICATION",
                "chrome",
                "OPEN",
            ),
            (
                ["Chrome ka naya window kholo", "open a new chrome window"],
                "WINDOWS_APPLICATION",
                "chrome",
                "OPEN_NEW_WINDOW",
            ),
            (
                ["Chrome wapas kholo", "Chrome wapas lao", "restore Chrome", "क्रोम वापस लाओ"],
                "WINDOW_CONTROL",
                "chrome",
                "restore_window",
            ),
            (
                ["Chrome minimize karo", "minimize Chrome", "क्रोम मिनिमाइज करो"],
                "WINDOW_CONTROL",
                "chrome",
                "minimize_window",
            ),
            (
                ["Chrome ko mere samne lao", "Chrome foreground mein lao"],
                "WINDOW_CONTROL",
                "chrome",
                "focus_window",
            ),
            (
                ["Notepad kholo", "open notepad", "नोटपैड खोलो", "نوٹ پیڈ کھولو"],
                "WINDOWS_APPLICATION",
                "Notepad",
                None,
            ),
            (
                ["Calculator kholo", "open calculator", "कैलकुलेटर खोलो", "کیلکولیٹر کھولو"],
                "WINDOWS_APPLICATION",
                "Calculator",
                None,
            ),
            (
                ["File Explorer kholo", "open file explorer", "फाइल एक्सप्लोरर खोलो", "فائل ایکسپلورر کھولو"],
                "WINDOW_CONTROL",
                "explorer",
                "open_explorer",
            ),
            (
                ["Downloads folder kholo", "open downloads folder"],
                "WINDOW_CONTROL",
                "downloads",
                "open_explorer",
            ),
            (
                ["Desktop dikhao", "show desktop"],
                "WINDOW_CONTROL",
                "Desktop",
                "show_desktop",
            ),
            (
                ["Is window ko maximize karo", "maximize this window"],
                "WINDOW_CONTROL",
                None,
                "maximize_window",
            ),
            (
                ["Is window ko close karo"],
                "WINDOW_CONTROL",
                "active",
                "close_window",
            ),
            (
                [
                    "Jarvis, Notepad kholo aur mere liye ek formal letter likho",
                    "Jarvis, Notepad kholo aur principal ko leave application likho. Main do din absent rahunga.",
                    "जार्विस, नोटपैड खोलो और औपचारिक पत्र लिखो",
                    "جارویس نوٹ پیڈ کھولو اور فارمل لیٹر لکھو",
                ],
                "NOTEPAD_WRITE",
                "notepad",
                None,
            ),
        ],
    )
    def test_text_and_voice_scripts_map_identically(self, variants, exp_intent, exp_target, exp_cap):
        for text in variants:
            res = classify_intent(text)
            assert res["intent"] == exp_intent, f"Variant failed: {text} -> {res}"
            if exp_target is not None:
                assert str(res.get("target") or "").lower() == exp_target.lower()
            if exp_cap is not None:
                assert (res.get("action") or res.get("capability")) == exp_cap

    def test_questions_about_apps_never_launch_apps(self):
        for q in ("How does Chrome work?", "What is Notepad?", "Chrome kya hai?", "Explain Calculator"):
            r = classify_intent(q)
            assert r["intent"] not in {"WINDOWS_APPLICATION", "WINDOW_CONTROL", "NOTEPAD_WRITE"}


class TestWindowsForegroundAndZeroFalseSuccess:
    def test_chrome_existing_window_focuses_without_duplicate_launch(self):
        existing_win = [{"hwnd": 10101, "pid": 4444, "process_name": "chrome.exe", "title": "Google Chrome", "iconic": False, "foreground": False, "area": 900000}]
        with patch("actions.windows_window_controller.find_usable_app_windows", return_value=existing_win), \
             patch("actions.windows_window_controller.activate_hwnd", return_value=(True, "foreground", 10101)) as act_mock, \
             patch("actions.windows_window_controller._launch_target") as launch_mock:
            res = open_app_structured("Chrome")
        assert res["success"] is True
        assert res["verified"] is True
        assert res["target_window_handle"] == 10101
        assert res["foreground_window_handle"] == 10101
        assert res["observed_window_state"] == "foreground"
        act_mock.assert_called_once_with(10101)
        launch_mock.assert_not_called()

    def test_foreground_restriction_reports_honest_failure_never_false_success(self):
        existing_win = [{"hwnd": 20202, "pid": 5555, "process_name": "chrome.exe", "title": "Google Chrome", "iconic": False, "foreground": False, "area": 800000}]
        with patch("actions.windows_window_controller.find_usable_app_windows", return_value=existing_win), \
             patch("actions.windows_window_controller.activate_hwnd", return_value=(False, "visible_background", 99999)):
            res = open_app({"app_name": "chrome"})
        assert res["success"] is False
        assert res["verified"] is False
        assert res["failure_reason"] == "focus_rejected"
        assert res["observed_window_state"] == "visible_background"
        assert "khol diya" not in res["message"].lower()
        assert "foreground mein nahi aa paya" in res["message"].lower()
        assert natural_action_reply(res, user_text="Jarvis, Chrome kholo.") == res["message"]

    def test_windows_system_controller_accepts_foreground_window_capability(self):
        with patch("actions.windows_window_controller.control_application_window", return_value={
            "success": True, "verified": True, "app": "Google Chrome", "message": "Google Chrome mere saamne foreground mein le aaya.",
            "requested_action": "FOCUS", "normalized_intent": "WINDOW_CONTROL", "target_application": "Google Chrome",
            "tool_dispatched": "windows_system_controller", "execution_success": True, "verification_success": True,
            "target_process_id": 123, "target_window_handle": 456, "foreground_window_handle": 456,
            "observed_window_state": "foreground", "elapsed_ms": 12.0, "failure_reason": None,
        }) as ctrl_mock:
            res = windows_system_controller({"action": "foreground_window", "target": "Google Chrome"})
        assert res["success"] is True
        assert res["verified"] is True
        assert res["verification"] == "PASS"
        ctrl_mock.assert_called_once()

    def test_invented_app_name_is_rejected_honestly(self):
        invented = "ZorblaxQuantumFictionalApp98765"
        res = open_app_structured(invented)
        assert res["success"] is False
        assert res["verified"] is False
        assert res["failure_code"] == "TARGET_NOT_FOUND"
        assert res["failure_reason"] == "TARGET_NOT_FOUND"
        assert res["mode"] == "none"
        assert "opened" not in res["message"].lower()

    def test_conversational_llm_hallucination_blocked_when_no_tool_ran(self):
        fake_ai = SimpleNamespace(
            generate_response=lambda *a, **kw: {
                "success": True,
                "text": "Chrome khol diya, bhai.",
                "model": "gemma3:4b",
                "tier": "TIER_1_OLLAMA",
                "duration_ms": 250,
            }
        )
        with patch("core.command_pipeline.classify_intent", return_value={"intent": "OTHER", "query": "SomeApp kholo", "target": "", "tool": None}), \
             patch("core.command_pipeline.is_ollama_available", return_value=False), \
             patch("core.ai_multitier_engine.get_ai_engine", return_value=fake_ai):
            res_voice = process_user_command("SomeApp kholo", source="voice")
            res_chat = process_user_command("SomeApp kholo", source="chat")

        for r in (res_voice, res_chat):
            assert r["success"] is False
            assert r["verified"] is False
            assert r["status"] == "ACTION_UNVERIFIED"
            assert "khol diya" not in r["message"].lower()

    def test_unavailable_application_returns_verified_false(self):
        res = open_app_structured("NonExistentApp998877")
        assert res["success"] is False
        assert res["verified"] is False

    def test_notepad_write_preserves_existing_document_and_clipboard(self):
        fake_existing = [{"hwnd": 30303, "pid": 7777, "process_name": "notepad.exe", "title": "notes.txt - Notepad", "iconic": False, "foreground": True, "area": 600000}]
        copied = []
        read_calls = iter([
            (True, "Existing important user notes"),
            (True, ""),  # verify new document before the final blank check
            (True, ""),
            (True, "Date: [Date]\n\nDear Principal,\nLeave request."),
        ])
        with patch("actions.windows_window_controller.find_usable_app_windows", return_value=fake_existing), \
             patch("actions.windows_window_controller.control_application_window", return_value={
                 "success": True, "verified": True, "target_window_handle": 30303, "target_process_id": 7777,
                 "foreground_window_handle": 30303, "observed_window_state": "foreground",
             }), \
             patch("actions.windows_window_controller.activate_hwnd", return_value=(True, "foreground", 30303)), \
             patch("actions.windows_window_controller._focus_notepad_editor_control", return_value=True), \
             patch("actions.windows_window_controller._read_notepad_editor_text", side_effect=lambda h: next(read_calls)), \
             patch("actions.windows_window_controller._read_clipboard_text", return_value="original clipboard item"), \
             patch("actions.windows_window_controller._write_clipboard_text", side_effect=lambda t: (copied.append(t), True)[1]), \
             patch("actions.windows_window_controller._u32") as u32_mock, \
             patch("pyautogui.hotkey") as hk_mock:
            u32_mock.return_value.GetForegroundWindow.return_value = 30303
            res = write_text_in_notepad("Date: [Date]\n\nDear Principal,\nLeave request.")

        assert res["success"] is True
        assert res["verified"] is True
        # Opened fresh Ctrl+N doc instead of overwriting existing notes, pasted letter, and restored clipboard!
        assert hk_mock.call_args_list[0][0] == ("ctrl", "n")
        assert hk_mock.call_args_list[1][0] == ("ctrl", "v")
        assert copied[-1] == "original clipboard item"

    def test_notepad_pipeline_routes_and_verifies(self):
        fake_ai = SimpleNamespace(
            generate_response=lambda *a, **kw: {
                "success": True,
                "text": "Date: [Date]\n\nTo,\nThe Principal,\n\nSubject: Leave Application\n\nRespected Sir/Madam,\nI will be absent for two days.\n\nSincerely,\n[Your Name]",
            }
        )
        with patch("core.ai_multitier_engine.get_ai_engine", return_value=fake_ai), \
             patch("actions.windows_window_controller.write_text_in_notepad", return_value={
                 "success": True, "verified": True, "app": "Notepad",
                 "target_window_handle": 9191, "foreground_window_handle": 9191,
                 "observed_window_state": "foreground", "message": "Notepad khol kar poora letter likh diya hai.",
             }) as nw_mock:
            out = process_user_command(
                "Jarvis, Notepad kholo aur principal ko leave application likho. Main do din absent rahunga.",
                source="voice",
            )
        assert out["success"] is True
        assert out["verified"] is True
        assert out["intent"] == "NOTEPAD_WRITE"
        assert out["observed_window_state"] == "foreground"
        nw_mock.assert_called_once()
