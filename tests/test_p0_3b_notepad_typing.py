"""P0-3.b tests: typing prefix handling, Notepad focus/readback, wrong-focus, existing-tab, cancellation."""
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


def test_intent_router_strips_unquoted_command_prefixes_only():
    from core.intent_router import classify_intent

    assert classify_intent("type exactly RC7 BLUE 42")["text"] == "RC7 BLUE 42"
    assert len(classify_intent("type exactly RC7 BLUE 42")["text"]) == 11
    assert classify_intent("type just RC7 BLUE 42")["text"] == "RC7 BLUE 42"
    assert classify_intent("type the text RC7 BLUE 42")["text"] == "RC7 BLUE 42"
    assert classify_intent("type the following RC7 BLUE 42")["text"] == "RC7 BLUE 42"
    assert classify_intent("type write RC7 BLUE 42")["text"] == "RC7 BLUE 42"
    assert classify_intent('type "exactly RC7 BLUE 42"')["text"] == "exactly RC7 BLUE 42"
    assert len(classify_intent('type "exactly RC7 BLUE 42"')["text"]) == 19
    assert classify_intent("type 'the text RC7 BLUE 42'")["text"] == "the text RC7 BLUE 42"


def test_notepad_mismatch_reports_expected_vs_actual_and_rejects_partial():
    from actions import windows_window_controller as wwc

    fake_existing = [
        {"hwnd": 50505, "pid": 9001, "process_name": "notepad.exe", "title": "Untitled - Notepad", "iconic": False, "foreground": True, "area": 400000}
    ]
    reads = iter([
        (True, ""),  # initial state
        (True, ""),  # verified blank before insertion
        (True, "Completely unrelated leftover text that happens to exceed forty characters easily."),
        (True, "Completely unrelated leftover text that happens to exceed forty characters easily."),
    ])
    with patch("actions.windows_window_controller.find_usable_app_windows", return_value=fake_existing), patch(
        "actions.windows_window_controller.control_application_window",
        return_value={"success": True, "verified": True, "target_window_handle": 50505, "target_process_id": 9001, "foreground_window_handle": 50505, "observed_window_state": "foreground"},
    ), patch("actions.windows_window_controller.activate_hwnd", return_value=(True, "foreground", 50505)), patch(
        "actions.windows_window_controller._focus_notepad_editor_control", return_value=True
    ), patch(
        "actions.windows_window_controller._read_notepad_editor_text", side_effect=lambda _h: next(reads, (True, "Completely unrelated leftover text that happens to exceed forty characters easily."))
    ), patch("actions.windows_window_controller._read_clipboard_text", return_value="orig"), patch(
        "actions.windows_window_controller._write_clipboard_text", return_value=True
    ), patch("actions.windows_window_controller._u32") as u32_mock, patch("pyautogui.hotkey"):
        u32_mock.return_value.GetForegroundWindow.return_value = 50505
        res = wwc.write_text_in_notepad("This is the exact target letter line one.\nAnd this is exact target line two.")

    assert res["success"] is False
    assert res["verified"] is False
    assert res["expected_chars"] > 40
    assert res["actual_chars"] > 40
    assert "expected" in res["message"] and "found" in res["message"]


def test_open_notepad_and_write_w3_smoke_42_plan_and_cancel():
    from agent.task_planner import TaskPlanner

    planner = TaskPlanner()
    plan = planner.create_plan("open notepad and write W3 SMOKE 42")
    assert any(s.action_type == "SAFE_WRITE_FILE" and s.parameters.get("target_app") == "notepad" and s.parameters.get("content") == "W3 SMOKE 42" for s in plan.steps)

    # Cancelled plan reports VERIFIED_FAILURE in effect_receipt
    cancel = threading.Event()
    cancel.set()
    cancelled_plan = planner.execute_plan(plan, cancel_flag=cancel, auto_confirm_medium=True)
    assert cancelled_plan.status == "CANCELLED"
    assert cancelled_plan.effect_receipt["status"] == "VERIFIED_FAILURE"
    assert cancelled_plan.effect_receipt["verified"] is False

    # Successful execution reads back Notepad receipt
    plan_ok = planner.create_plan("open notepad and write W3 SMOKE 42")
    with patch("actions.app_registry.resolve_app", return_value={"name": "Notepad"}), patch(
        "actions.open_app.open_app", return_value={"success": True, "verified": True}
    ), patch("agent.task_planner.verify_app_launched", return_value={"verified": True}), patch(
        "actions.windows_window_controller.write_text_in_notepad",
        return_value={"success": True, "verified": True, "expected_chars": 11, "inserted_chars": 11, "message": "ok"},
    ):
        done_plan = planner.execute_plan(plan_ok, auto_confirm_medium=True)
    assert done_plan.status == "COMPLETED"
    assert done_plan.effect_receipt["status"] == "VERIFIED_SUCCESS"
    assert done_plan.effect_receipt["verified"] is True


def test_verified_windows_type_rejects_wrong_focus_and_normalizes_newlines():
    from actions import computer_control as cc

    fake_editor = MagicMock()
    fake_editor.element_info.control_type = "Document"
    fake_editor.iface_text.DocumentRange.GetText.side_effect = ["", "line1\r\nline2", "line1\r\nline2"]

    fake_focus = MagicMock()
    fake_focus.CurrentIsPassword = False
    fake_focus.CurrentIsKeyboardFocusable = True

    fake_iuia = MagicMock()
    fake_iuia.GetFocusedElement.return_value = fake_focus
    fake_iuia.CompareElements.side_effect = [True, True, False]  # focus lost on 3rd char!

    fake_uia_mod = SimpleNamespace(IUIA=lambda: SimpleNamespace(iuia=fake_iuia))
    fake_elem_mod = SimpleNamespace(UIAElementInfo=lambda _f: SimpleNamespace())
    fake_wrap_mod = SimpleNamespace(UIAWrapper=lambda _i: fake_editor)
    fake_kb_mod = SimpleNamespace(KeyAction=lambda ch: SimpleNamespace(run=lambda: None))
    fake_desktop_mod = SimpleNamespace(Desktop=lambda backend="uia": SimpleNamespace(windows=lambda: [SimpleNamespace(handle=1234, class_name=lambda: "Notepad", window_text=lambda: "Untitled - Notepad")]))

    with patch.dict(
        "sys.modules",
        {
            "pywinauto": fake_desktop_mod,
            "pywinauto.controls.uiawrapper": fake_wrap_mod,
            "pywinauto.keyboard": fake_kb_mod,
            "pywinauto.uia_defines": fake_uia_mod,
            "pywinauto.uia_element_info": fake_elem_mod,
        },
    ), patch("ctypes.windll.user32.GetForegroundWindow", return_value=1234):
        res_focus_lost = cc._verified_windows_type_impl("abcd", "notepad")
    assert res_focus_lost["verified"] is False
    assert res_focus_lost["status"] == "TYPING_UNVERIFIED"
    assert "active field changed" in res_focus_lost["message"].lower()

    # Now focus holds: \r\n readback equals normalized \n input -> VERIFIED!
    fake_iuia_ok = MagicMock()
    fake_iuia_ok.GetFocusedElement.return_value = fake_focus
    fake_iuia_ok.CompareElements.return_value = True
    fake_editor.iface_text.DocumentRange.GetText.side_effect = ["", "line1\r\nline2", "line1\r\nline2"]
    with patch.dict(
        "sys.modules",
        {
            "pywinauto": fake_desktop_mod,
            "pywinauto.controls.uiawrapper": fake_wrap_mod,
            "pywinauto.keyboard": fake_kb_mod,
            "pywinauto.uia_defines": SimpleNamespace(IUIA=lambda: SimpleNamespace(iuia=fake_iuia_ok)),
            "pywinauto.uia_element_info": fake_elem_mod,
        },
    ), patch("ctypes.windll.user32.GetForegroundWindow", return_value=1234):
        res_ok = cc._verified_windows_type_impl("line1\nline2", "notepad")
    assert res_ok["verified"] is True
    assert res_ok["status"] == "TYPING_VERIFIED"


def test_en_hi_hinglish_exact_typing_and_notepad_extraction():
    from core.intent_router import classify_intent
    from agent.task_planner import TaskPlanner

    planner = TaskPlanner()
    for q in (
        "Open Notepad and type exactly RC7 BLUE 42",
        "Notepad kholo aur exactly RC7 BLUE 42 likho",
        "नोटपैड खोलो और बिल्कुल RC7 BLUE 42 लिखो",
    ):
        plan = planner.create_plan(q)
        step4 = next(s for s in plan.steps if s.action_type == "SAFE_WRITE_FILE")
        assert step4.parameters["content"] == "RC7 BLUE 42", q
        assert len(step4.parameters["content"]) == 11

    for q in (
        'type "exactly RC7 BLUE 42"',
        '"exactly RC7 BLUE 42" likho',
        '"exactly RC7 BLUE 42" टाइप करो',
    ):
        clf = classify_intent(q)
        assert clf["intent"] == "TYPING", (q, clf)
        assert clf["text"] == "exactly RC7 BLUE 42", (q, clf)
        assert len(clf["text"]) == 19
