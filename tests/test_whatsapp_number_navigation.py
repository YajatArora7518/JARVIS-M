from types import SimpleNamespace
from unittest.mock import patch

import pytest
from actions import whatsapp_number_navigation as nav
from actions.whatsapp_desktop_dom import desktop_action


def panel(*values):
    return SimpleNamespace(width=1000, height=900, lines=[
        {"text": text, "words": [{"x": 710, "y": y}]} for text, y in values])


@pytest.mark.parametrize("text,expected", [("+91 81695 52516", "+918169552516"), ("Vedant", None),
                        ("+91/?msg=hy", None), ("+000000000", None)])
def test_number(text, expected):
    assert nav.international_number(text) == expected


def test_only_independent_panel_number_matches():
    heading = ("Contact info", 70)
    number = ("+91 81695 52516", 155)
    for values, expected in [([heading, number], True), ([number], False),
                             ([heading, ("+91 81695 52517", 155)], False),
                             ([heading, number, number], False)]:
        assert nav.panel_matches(panel(*values), "+918169552516") is expected


@pytest.mark.parametrize("action", ["send", "voice_call"])
def test_unverified_number_blocks_transport(action):
    with patch.object(nav, "verify_number", return_value={"verified": False}) as check:
        assert desktop_action(action, "+91 81695 52516", "hy") == {"verified": False}
        check.assert_called_once_with("+918169552516", action, "hy", 5)


def test_no_cdp_and_no_ocr_still_navigates_without_message():
    with patch("actions.whatsapp_desktop_visual.execute_visual", return_value={"status":"SEARCH_UNAVAILABLE"}), \
         patch("actions.browser_automation.browser_automation_engine.check_service_auth_sync", return_value={"authenticated":False}), \
         patch("actions.windows_whatsapp_desktop_executor.win32_find_whatsapp_hwnd", return_value=0), \
         patch("core.execution_control.execution_cancelled", return_value=False), \
         patch.dict(nav.os.environ, {"JARVIS_WHATSAPP_DEDICATED_PROFILE":"0"}), \
         patch.object(nav.time,"sleep"), patch.object(nav.webbrowser, "open") as navigate:
        assert nav.verify_number("+918169552516")["status"] == "CONTACT_INFO_REQUIRED"
        navigate.assert_called_once_with("https://wa.me/918169552516")

def test_shortcut_requires_focused_named_edit():
    from unittest.mock import MagicMock
    window = MagicMock()
    edit = window.descendants.return_value = [MagicMock()]
    edit[0].window_text.return_value = "Search or start a new chat"
    edit[0].has_keyboard_focus.return_value = True
    with patch("pywinauto.Desktop") as desktop, patch("pyautogui.hotkey") as keyboard, \
         patch("win32gui.GetForegroundWindow", return_value=17), patch("core.execution_control.execution_cancelled", return_value=False):
        desktop.return_value.window.return_value = window
        assert nav.native_search(17, shortcut=True)
        keyboard.assert_called_once_with("ctrl", "alt", "/")
        edit[0].window_text.return_value = "Type a message"
        with patch.object(nav.time, "monotonic", side_effect=[0, .1, 2]), patch.object(nav.time, "sleep"):
            assert not nav.native_search(17, shortcut=True)


def test_cancel_before_click_to_chat():
    with patch("core.execution_control.execution_cancelled", return_value=True), patch.object(nav.webbrowser, "open") as browser:
        assert nav.verify_number("+918169552516")["status"] == "CANCELLED"
        browser.assert_not_called()
