import json
import pytest
from types import SimpleNamespace
from unittest.mock import MagicMock


def test_background_work_requires_commit_and_physical_headroom():
    from core.smart_model_router import defer_background_load
    normal = dict(ram_pct=55, avail_gb=6, commit_free_bytes=8 * 1024**3)
    assert not defer_background_load(normal)
    for key, value in (("ram_pct", 97), ("avail_gb", 1), ("commit_free_bytes", 1024**3)):
        assert defer_background_load({**normal, key: value})


@pytest.mark.parametrize("fail_setup", [False, True])
def test_stream_slot_released_on_close_and_failed_setup(monkeypatch, fail_setup):
    from core import ollama_provider as op, smart_model_router as models
    router = MagicMock()
    router.select_model.return_value = {"model": "llama3.1:8b"}
    router.acquire_slot.return_value = True
    if fail_setup:
        router.prepare_residency_for_switch.side_effect = OSError("setup")
    monkeypatch.setattr(models, "get_smart_model_router", lambda: router)
    monkeypatch.setattr(op, "get_available_ollama_models", lambda *_: ["llama3.1:8b"])
    response = MagicMock()
    response.__enter__.return_value = [b'{"response":"one"}', b'{"done":true}']
    monkeypatch.setattr(op, "open_local_inference", lambda *_: response)
    provider = SimpleNamespace(base_url="http://127.0.0.1:11434")
    stream = op.OllamaProvider.chat_stream(provider, "hello")
    if fail_setup:
        with pytest.raises(RuntimeError):
            next(stream)
        router.finish_request.assert_not_called()
    else:
        assert next(stream) == "one"
        stream.close()
        router.finish_request.assert_called_once_with("llama3.1:8b", success=False, error="CANCELLED")
    router.release_slot.assert_called_once_with()


def test_whatsapp_focused_edit_requires_owner_and_search_identity(monkeypatch):
    import win32gui
    from actions.whatsapp_number_navigation import _focused_search
    root = object()
    edit = SimpleNamespace(CurrentControlType=50004, CurrentHasKeyboardFocus=True,
                           CurrentIsOffscreen=False, CurrentIsEnabled=True, CurrentName="Search",
                           CurrentBoundingRectangle=SimpleNamespace(left=40, right=220, top=50, bottom=95))
    api = SimpleNamespace(GetFocusedElement=lambda: edit, ElementFromHandle=lambda _: root,
                          CompareElements=lambda a,b: a is b,
                          RawViewWalker=SimpleNamespace(GetParentElement=lambda _: root))
    monkeypatch.setattr(win32gui, "GetForegroundWindow", lambda: 42)
    monkeypatch.setattr(win32gui, "GetWindowRect", lambda _: (0,0,900,700))
    monkeypatch.setattr(win32gui, "WindowFromPoint", lambda _: 42)
    assert _focused_search(api, 42)
    edit.CurrentControlType = 50033
    assert not _focused_search(api, 42)
    edit.CurrentControlType = 50004
    edit.CurrentName = "Type a message"
    assert not _focused_search(api, 42, (100,70))
    edit.CurrentName = ""
    assert not _focused_search(api, 42)
    assert _focused_search(api, 42, (100,70))
    api.RawViewWalker.GetParentElement = lambda _: None
    assert not _focused_search(api, 42, (100,70))


@pytest.mark.parametrize("alias", [False, True])
def test_failed_identity_check_never_returns_resolved(monkeypatch,alias):
    from actions import windows_whatsapp_desktop_executor as desktop, whatsapp_automation, contact_directory
    monkeypatch.setattr(whatsapp_automation,"KNOWN_CONTACTS",[])
    config={"important_contacts":["Example"],"contact_aliases":{"example":{"display_name":"Example"}} if alias else {}}
    monkeypatch.setattr(desktop,"_load_contact_config",lambda:config)
    def unavailable(*args):
        raise OSError("private detail")
    monkeypatch.setattr(contact_directory,"resolve_saved_contact",unavailable)
    result=desktop.resolve_contact_ambiguity("Example",exact=True)
    assert result["status"]=="CONTACT_CHECK_UNAVAILABLE"
    assert "private detail" not in str(result)


def test_even_one_fuzzy_candidate_needs_confirmation(monkeypatch):
    from actions import windows_whatsapp_desktop_executor as desktop, whatsapp_automation, contact_directory
    monkeypatch.setattr(whatsapp_automation,"KNOWN_CONTACTS",[])
    monkeypatch.setattr(desktop,"_load_contact_config",lambda:{})
    suggestion={"status":"AMBIGUOUS_CONTACT","matches":["Example Smith"],"requires_clarification":True}
    monkeypatch.setattr(contact_directory,"resolve_saved_contact",lambda _:suggestion)
    assert desktop.resolve_contact_ambiguity("Example",exact=True)==suggestion


def test_ocr_fallback_is_labelled_and_privacy_checked():
    from core.local_view import ocr_fallback
    assert "OCR only" in ocr_fallback(json.dumps({"observed_text":"Example"}))
    for text in ("", "OTP 123456","secret key"):
        assert not ocr_fallback(json.dumps({"observed_text":text}))
    assert not ocr_fallback("invalid")
