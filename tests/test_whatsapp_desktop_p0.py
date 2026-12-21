import pytest
from unittest.mock import patch
from core.tool_registry import ToolResult
from core.command_pipeline import process_user_command, reset_conversation_context
from actions import windows_whatsapp_desktop_executor as wa


@pytest.mark.parametrize("text,action,target", [
    ("Open WhatsApp and call Mumma","voice_call","Mumma"),
    ("Open WhatsApp and call Mumma.","voice_call","Mumma"),
    ("WhatsApp kholo aur Mumma ko call karo","voice_call","Mumma"),
    ("Make a WhatsApp voice call to Test Person","voice_call","Test Person"),
    ("WhatsApp pe Mumma ko call karo","voice_call","Mumma"),
    ("Mumma ko phone lagao WhatsApp par","voice_call","Mumma"),
    ("Open WhatsApp and video call Example Person","video_call","Example Person"),
    ("व्हाट्सएप खोलो और मम्मा को कॉल करो","voice_call","मम्मा"),
    ("Open Mumma's WhatsApp chat","open_chat","Mumma"),
    ("Open Mumma's chat","open_chat","Mumma"),
])
@pytest.mark.parametrize("source",["voice","workspace"])
def test_one_gate(text,action,target,source):
    reset_conversation_context()
    with patch.object(wa,"resolve_contact_ambiguity",return_value={"status":"RESOLVED","contact":target}), patch(
        "core.command_pipeline.default_tool_registry.execute_tool",
        return_value=ToolResult(False,"whatsapp","Blocked",status="BLOCKED")) as gate:
        result = process_user_command(text,source=source)
        if action in ("voice_call", "video_call"):
            assert result["status"] == "CONFIRMATION_REQUIRED" and result["requires_confirmation"] is True
            assert gate.call_count == 0
            result = process_user_command("Yes",source=source)
    assert not result["success"]
    assert gate.call_count==1
    name,args=gate.call_args.args
    assert name=="whatsapp" and args["action"]==action and args["contact"]==target


def test_no_negative_cache(monkeypatch):
    monkeypatch.setattr(wa,"_REGISTRATION",None)
    with patch.object(wa,"_registered_target",side_effect=[None,"registered"]) as lookup:
        assert wa._launch_target() is None
        assert wa._launch_target()==wa._launch_target()=="registered"
        assert lookup.call_count==2


def test_cancel_before_launch(monkeypatch):
    monkeypatch.setattr(wa,"_WHATSAPP_USER_ACTION_REQUESTED",True)
    with patch.object(wa,"find_running_whatsapp",return_value=None), patch.object(wa,"_launch_target",return_value="shell:fixture"), patch("core.execution_control.execution_cancelled",return_value=True), patch.object(wa.subprocess,"Popen") as launch:
        assert not wa.launch_whatsapp()[0]
        launch.assert_not_called()


@pytest.mark.parametrize("query",["WhatsApp call failed","call nahi lagi status check karo","व्हाट्सएप कॉल नहीं लगी"])
def test_no_redial(query):
    from core.command_pipeline import _whatsapp_call_request
    with patch("core.command_pipeline.default_tool_registry.execute_tool") as gate:
        assert not _whatsapp_call_request(query).get("new_call_attempted",False)
        gate.assert_not_called()


@pytest.mark.parametrize("phase,expected", [("Ringing...", "RINGING"), ("Calling...", "INITIATING_CALL"),
                                             ("00:11", "CONNECTED"), ("No answer","UNANSWERED"), ("Busy","BUSY")])
def test_single_attempt_receipt(monkeypatch,phase,expected):
    from unittest.mock import MagicMock
    from actions import whatsapp_desktop_accessibility as acc, whatsapp_desktop_icons as icons
    import win32gui
    ui=MagicMock()
    monkeypatch.setattr(acc,"_invoke_interface",lambda _:ui.iface_invoke)
    monkeypatch.setattr(wa,"win32_find_whatsapp_hwnd",lambda:10)
    monkeypatch.setattr(acc,"header_control",lambda *args:object())
    monkeypatch.setattr(win32gui,"GetForegroundWindow",lambda:20 if ui.iface_invoke.Invoke.called else 10)
    monkeypatch.setattr(icons,"_native_voice_windows",lambda h:[20] if ui.iface_invoke.Invoke.called else [])
    monkeypatch.setattr(icons,"_call_text",lambda h:["Fixture Name",phase])
    r=acc._header_call("voice_call","Fixture Name")
    ui.iface_invoke.Invoke.assert_called_once()
    assert r["call_phase"]==expected and r["attempted"]
    assert r["peer_connected"]==(expected=="CONNECTED")
    ui.iface_invoke.Invoke.reset_mock()
    ui.iface_invoke.Invoke.side_effect=RuntimeError("unknown")
    assert acc._header_call("voice_call","Fixture Name")["status"]=="CALL_UNVERIFIED"
    ui.iface_invoke.Invoke.assert_called_once()


def test_bound_app_steps():
    from core.command_sequence import split_sequence
    from core.intent_router import classify_intent
    from core.safe_calculator import calculate
    for app, task in [("Chrome","search for Python tutorials"), ("Notepad","write a short note"),
                      ("Gmail","draft an email"), ("File Explorer","navigate to Downloads"),
                      ("WhatsApp","prepare a message")]:
        assert len(split_sequence(f"Open {app} and {task}"))==2
    assert classify_intent(split_sequence("Open Calendar and show today's schedule")[1])["intent"]=="CALENDAR_READ"
    math=split_sequence("Open Calculator and calculate 25 multiplied by 48")[1]
    assert classify_intent(math)["intent"]=="COMPUTATION"
    assert calculate(math)["result"]==1200


def test_slow_read_only_probe_preserves_parent_cancel():
    import threading
    from core.execution_control import bounded_call
    from actions.whatsapp_desktop_visual import _header_matches_quickly
    stop=threading.Event()
    with patch("actions.whatsapp_desktop_accessibility.header_control",side_effect=lambda *a: stop.wait(.18)):
        assert not bounded_call(lambda: _header_matches_quickly(1,"Fixture",.04),1,stop)
        assert not stop.is_set()
    with patch("actions.whatsapp_desktop_accessibility.header_control") as probe:
        stop.set()
        from core.execution_control import ExecutionStopped
        with pytest.raises(ExecutionStopped):
            bounded_call(lambda: _header_matches_quickly(1,"Fixture"),1,stop)
        probe.assert_not_called()


def test_single_inventory_on_unavailable_control():
    from actions import whatsapp_desktop_accessibility as acc
    with patch.object(acc, "_inventory", return_value=[{"buttons":[]}]) as scan:
        assert acc.execute_accessible_call("end_call")["status"] == "ACCESSIBILITY_CONTROL_UNAVAILABLE"
        scan.assert_called_once()


@pytest.mark.parametrize("foreground,status", [(10, "CHAT_OPENED"), (11, "CANCELLED")])
def test_selected_header_fast_path(monkeypatch, foreground, status):
    import win32gui
    import pyautogui
    from unittest.mock import Mock
    from actions import whatsapp_desktop_visual as visual, whatsapp_number_navigation as navigation
    monkeypatch.setattr(wa, "focus_installed_whatsapp_desktop", lambda: (True, ""))
    monkeypatch.setattr(wa, "win32_find_whatsapp_hwnd", lambda: 10)
    monkeypatch.setattr(win32gui, "GetForegroundWindow", Mock(side_effect=[10,10,foreground]))
    monkeypatch.setattr(pyautogui, "hotkey", Mock())
    monkeypatch.setattr(navigation, "recipient_matches", lambda *a, **kw: False)
    monkeypatch.setattr(navigation, "native_search", lambda *a: True)
    monkeypatch.setattr(visual, "_paste", Mock())
    monkeypatch.setattr(visual, "_search_query_matches", lambda *a: True)
    monkeypatch.setattr(visual, "_header_matches_quickly", Mock(side_effect=[False,True]))
    state = Mock(chat_left=500, lines=[{"text":"Fixture","words":[{"x":110,"y":210}]}])
    observation = Mock(side_effect=[Mock(lines=[]), state])
    monkeypatch.setattr(visual, "WhatsAppObservation", observation)
    result = visual._execute_visual("open_chat","Fixture")
    assert result["status"] == status
    assert observation.call_count == 2
    state.click_line.assert_called_once()
