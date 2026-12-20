from types import SimpleNamespace
from unittest.mock import patch

import pytest
from actions import whatsapp_number_navigation as nav
from actions.whatsapp_desktop_dom import desktop_action


def panel(*values):
    return SimpleNamespace(width=1000, height=900, lines=[
        {"text": text, "words": [{"x": 710, "y": y}]} for text, y in values])


@pytest.mark.parametrize("text,expected", [("+91 90000 12345", "+919000012345"), ("Vedant", None),
                        ("+91/?msg=hy", None), ("+000000000", None)])
def test_number(text, expected):
    assert nav.international_number(text) == expected


def test_only_independent_panel_number_matches():
    heading = ("Contact info", 70)
    number = ("+91 90000 12345", 155)
    for values, expected in [([heading, number], True), ([number], False),
                             ([heading, ("+91 90000 12346", 155)], False),
                             ([heading, number, number], False)]:
        assert nav.panel_matches(panel(*values), "+919000012345") is expected


def test_numeric_action_requires_the_panel_to_stay_visible():
    expected = "+919000012345"
    observation = panel(("Contact info", 70), ("+91 90000 12345", 155))
    observation.chat_header_matches = lambda _: True
    assert nav.recipient_matches(observation, expected, current_only=True)
    observation.lines.pop(0)
    assert not nav.recipient_matches(observation, expected, current_only=True)


def test_windows_ocr_search_label_suffix_is_position_bound():
    from actions.whatsapp_desktop_visual import WhatsAppObservation

    observation = WhatsAppObservation.__new__(WhatsAppObservation)
    observation.chat_left = 430
    observed = {"text": "Q bearch or start a new chat", "words": [{"x": 100, "y": 122}]}
    observation.lines = [observed]
    assert observation.search_control() is observed
    observed["words"][0]["y"] = 290
    assert observation.search_control() is None


def test_wrap_in_native_outgoing_bubble_with_contact_panel_open():
    from PIL import Image
    from actions.whatsapp_desktop_visual import WhatsAppObservation

    def ocr(text, x, y, width=180):
        return {"text": text, "words": [
            {"text": text, "x": x, "y": y, "width": width, "height": 12}]}

    state = WhatsAppObservation.__new__(WhatsAppObservation)
    state.width, state.height, state.chat_left = 1426, 746, 429
    state.image = Image.new("RGB", (state.width, state.height), "white")
    state.image.paste((218, 249, 210), (655, 480, 932, 555))
    wrapped = ocr("Please reply to confirm", 671, 510)
    wrapped["text"] = "@ " + wrapped["text"]
    wrapped["words"].insert(0, ocr("@", 631, 507, 17)["words"][0])
    state.lines = [ocr("Contact info", 1055, 70), ocr("Integration test.", 671, 490),
                   wrapped, ocr("delivery. 4:09 am ✓✓", 671, 530)]

    assert state.matching_outgoing("Integration test. Please reply to confirm delivery.") == [state.lines[1]]
    assert state.matching_outgoing("Integration test. Please reply to confirm reading.") == []
    state.image.paste((252, 252, 252), (655, 503, 932, 509))
    assert state.matching_outgoing("Integration test. Please reply to confirm delivery.") == []
    state.image.paste((252, 252, 252), (655, 480, 932, 555))
    assert state.matching_outgoing("Integration test. Please reply to confirm delivery.") == []


@pytest.mark.parametrize("existing,popup_windows,popup_text,expected", [
    ([], [84], ["Short name", "Ringing..."], "CALL_UI_ACTIVE"),
    ([], [84], ["Short name", "00:10"], "CALL_UNVERIFIED"),
    ([], [84, 85], ["Short name", "Ringing..."], "CALL_UNVERIFIED"),
    ([], [85], ["Short name", "Ringing..."], "CALL_UNVERIFIED"),
    ([84], [84], ["Short name", "Ringing..."], "CALL_ALREADY_ACTIVE"),
])
def test_numeric_call_receipt_uses_only_a_new_unique_outbound_popup(existing, popup_windows, popup_text, expected):
    from itertools import chain, repeat
    from actions.whatsapp_desktop_icons import _execute_icon_call

    state = panel(("Contact info", 70), ("+91 90000 12345", 155))
    state.rect = (0, 0, 1000, 900)
    with patch("actions.whatsapp_desktop_visual.execute_visual", return_value={"success": True, "verified": True}), \
         patch("actions.whatsapp_desktop_visual.WhatsAppObservation", return_value=state), \
         patch("actions.windows_whatsapp_desktop_executor.win32_find_whatsapp_hwnd", return_value=42), \
         patch("actions.whatsapp_desktop_icons.find_voice_icon", return_value={"x": 600, "y": 70}), \
         patch("actions.whatsapp_desktop_icons._native_voice_windows", side_effect=chain([existing], repeat(popup_windows))), \
         patch("actions.whatsapp_desktop_icons._call_text", return_value=popup_text), \
         patch("win32gui.GetForegroundWindow", side_effect=chain([42], repeat(84))), \
         patch("win32gui.GetWindowRect", return_value=state.rect), \
         patch("actions.whatsapp_desktop_icons.time.sleep"), patch("pyautogui.click") as click:
        result = _execute_icon_call("voice_call", "+919000012345", current_only=True)
    assert result["status"] == expected
    if existing:
        click.assert_not_called()
    else:
        click.assert_called_once_with(600, 70)
    if expected == "CALL_UI_ACTIVE":
        assert result["call_phase"] == "RINGING"
        assert not result["peer_connected"]


def test_unverified_outgoing_call_remains_unverified_in_status():
    from actions.windows_whatsapp_desktop_executor import WindowsWhatsAppDesktopExecutor, WhatsAppCallStateMachine

    executor = WindowsWhatsAppDesktopExecutor()
    with patch("actions.whatsapp_desktop_dom.desktop_action",
               return_value={"success": False, "verified": False, "status": "CALL_UNVERIFIED"}) as action, \
         patch("actions.windows_whatsapp_desktop_executor.resolve_contact_ambiguity", return_value={}), \
         patch("actions.windows_whatsapp_desktop_executor.call_state_machine", WhatsAppCallStateMachine()):
        result = executor.execute_voice_call("+919000012345")
        assert result["call_state"]["phase"] == "UNVERIFIED"
        assert executor.execute_voice_call("+919000012345")["status"] == "CALL_OUTCOME_PENDING"
        action.assert_called_once_with("voice_call", "+919000012345")


@pytest.mark.parametrize("action", ["send", "voice_call"])
def test_unverified_number_blocks_transport(action):
    with patch.object(nav, "verify_number", return_value={"verified": False}) as check:
        assert desktop_action(action, "+91 90000 12345", "hy") == {"verified": False}
        check.assert_called_once_with("+919000012345", action, "hy", 5)


def test_no_cdp_and_no_ocr_still_navigates_without_message():
    with patch("actions.whatsapp_desktop_visual.execute_visual", return_value={"status":"SEARCH_UNAVAILABLE"}), \
         patch("actions.browser_automation.browser_automation_engine.check_service_auth_sync", return_value={"authenticated":False}), \
         patch("actions.windows_whatsapp_desktop_executor.win32_find_whatsapp_hwnd", return_value=0), \
         patch("core.execution_control.execution_cancelled", return_value=False), \
         patch.dict(nav.os.environ, {"JARVIS_WHATSAPP_DEDICATED_PROFILE":"0"}), \
         patch.object(nav.time,"sleep"), patch.object(nav.webbrowser, "open") as navigate:
        assert nav.verify_number("+919000012345")["status"] == "CONTACT_INFO_REQUIRED"
        navigate.assert_called_once_with("https://wa.me/919000012345")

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


def test_visual_search_accepts_focused_edit_only_at_observed_point():
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    edit = MagicMock()
    edit.window_text.return_value = ""
    edit.rectangle.return_value = SimpleNamespace(left=100, top=90, right=300, bottom=125)
    with patch("pywinauto.Desktop") as desktop, patch("win32gui.GetForegroundWindow", return_value=17), \
         patch("core.execution_control.execution_cancelled", return_value=False):
        desktop.return_value.window.return_value.descendants.return_value = [edit]
        assert nav.native_search(17, observed_point=(150, 100))
        with patch.object(nav.time, "monotonic", side_effect=[0, .1, 2]), patch.object(nav.time, "sleep"):
            assert not nav.native_search(17, observed_point=(400, 100))
        edit.set_focus.assert_not_called()


def test_cancel_before_click_to_chat():
    with patch("core.execution_control.execution_cancelled", return_value=True), patch.object(nav.webbrowser, "open") as browser:
        assert nav.verify_number("+919000012345")["status"] == "CANCELLED"
        browser.assert_not_called()
