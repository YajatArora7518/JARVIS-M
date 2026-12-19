import json
from unittest.mock import Mock
import pytest


@pytest.fixture
def replies(tmp_path, monkeypatch):
    from actions import whatsapp_automation as wa
    monkeypatch.setattr(wa, "_autoreply_config_path", lambda: tmp_path / "cfg.json")
    monkeypatch.setattr(wa, "_autoreply_state_path", lambda: tmp_path / "state.json")
    contact = "Fixture Red"
    monkeypatch.setattr(wa, "resolve_contact", lambda name: {"status":"exact","contact":{"name":contact}})
    assert wa.whatsapp_set_auto_reply(True, contact, "away")["success"]
    row = dict(contact=contact, unread=True, last_message="fixture secret", time="09:00", direction="incoming")
    monkeypatch.setattr(wa, "whatsapp_read_messages", Mock(return_value=dict(success=True, chats=[row])))
    send = Mock(return_value=dict(success=True, verified=True, status="SENT_VERIFIED"))
    monkeypatch.setattr(wa, "whatsapp_reply", send)
    return wa, row, send


@pytest.mark.parametrize("override", [
    {"contact":"Fixture Red Junior"}, {"direction":"unknown"}, {"direction":"outgoing"},
    {"unread":False}, {"contact":None}, {"last_message":None},
])
def test_wrong_target_and_unknown_direction(replies, override):
    wa, row, send = replies
    row.update(override)
    assert not wa.whatsapp_check_auto_reply()["replied"]
    send.assert_not_called()


def test_ambiguous_target(replies, monkeypatch):
    wa, _, send = replies
    monkeypatch.setattr(wa, "resolve_contact", lambda name: {"status":"AMBIGUOUS_CONTACT"})
    assert not wa.whatsapp_set_auto_reply(True, "red")["success"]
    assert not wa.whatsapp_check_auto_reply()["success"]
    send.assert_not_called()


@pytest.mark.parametrize("uncertain", [TimeoutError(), {"success":True}, {"success":False}, None])
def test_reply_unknown_is_not_retried(replies, uncertain):
    wa, _, send = replies
    if isinstance(uncertain, Exception):
        send.side_effect = uncertain
    else:
        send.return_value = uncertain
    assert wa.whatsapp_check_auto_reply()["status"] == "REPLY_UNVERIFIED"
    assert wa.load_autoreply_state()["pending"]
    assert wa.whatsapp_check_auto_reply()["status"] == "PREVIOUS_REPLY_UNVERIFIED"
    assert send.call_count == 1


def test_confirmed_saved_once(replies):
    wa, _, send = replies
    assert wa.whatsapp_check_auto_reply()["replied"]
    assert not wa.whatsapp_check_auto_reply()["replied"]
    assert send.call_count == 1
    assert "fixture secret" not in wa._autoreply_state_path().read_text()


def test_blocked_state_write(replies, monkeypatch):
    wa, _, send = replies
    monkeypatch.setattr(wa, "save_autoreply_state", Mock(side_effect=PermissionError()))
    assert not wa.whatsapp_check_auto_reply()["success"]
    send.assert_not_called()


def test_damaged_state(replies):
    wa, _, send = replies
    wa._autoreply_state_path().write_bytes(b"{")
    assert not wa.whatsapp_check_auto_reply()["success"]
    assert wa._autoreply_state_path().read_bytes() == b"{"
    send.assert_not_called()


def test_adaptive_replace_denied_preserves_original(tmp_path, monkeypatch):
    from memory.adaptive_intelligence import AdaptiveIntelligenceEngine
    from core import storage_security as ss
    path = tmp_path / "insights.json"
    engine = AdaptiveIntelligenceEngine(path)
    assert engine.save()
    before = path.read_bytes()
    original = ss._atomic_replace_path
    def deny(src, dst):
        if dst == path:
            raise PermissionError()
        original(src, dst)
    monkeypatch.setattr(ss, "_atomic_replace_path", deny)
    assert not engine.save()
    assert path.read_bytes() == before


def test_adaptive_corrupt_preserved(tmp_path):
    from memory.adaptive_intelligence import AdaptiveIntelligenceEngine
    path = tmp_path / "insights.json"
    path.write_bytes(b"{")
    assert not AdaptiveIntelligenceEngine(path).save()
    assert path.read_bytes() == b"{"


def test_long_term_save_error_is_visible(tmp_path, monkeypatch):
    from memory import memory_manager as mm
    from core import storage_security as ss
    path = tmp_path / "fixture.json"
    monkeypatch.setattr(mm, "active_memory_path", lambda: path)
    mm.save_memory({"notes":{}})
    before = path.read_bytes()
    monkeypatch.setattr(ss, "_write_timestamped_backup", Mock(side_effect=PermissionError()))
    with pytest.raises(OSError):
        mm.save_memory({"notes":{}, "other":{}})
    assert path.read_bytes() == before
