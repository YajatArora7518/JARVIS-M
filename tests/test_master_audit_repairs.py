"""
Regression suite verifying Batch 1-4 repairs, concurrency/vision hardening,
and previously unexercised canonical tool contracts from the master audit.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


def test_local_ai_provider_zero_arg_get_ollama_provider():
    from core.local_ai_provider import LocalAIProvider

    provider = LocalAIProvider()
    assert provider._provider is not None


def test_smart_model_router_canonical_and_single_gpu_slot(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    from core.smart_model_router import SmartModelRouter, canonical_key_for

    assert canonical_key_for("gemma4:12b") != "gemma3:4b"
    router = SmartModelRouter()
    assert router.acquire_slot(timeout=0.05) is True
    try:
        # 8 GB VRAM serialization prevents two concurrent different heavy models
        assert router.acquire_slot(timeout=0.05) is False
    finally:
        router.release_slot()

    from core.ollama_provider import _adaptive_ctx_and_gpu
    fake_router_tight = SimpleNamespace(read_gpu_vram=lambda force=False: {"total_mb": 8151, "used_mb": 2500})
    ctx_tight, ngpu_tight = _adaptive_ctx_and_gpu("llama3.1:8b", 1024, fake_router_tight)
    assert ctx_tight == 2048
    assert ngpu_tight == 99
    fake_router_free = SimpleNamespace(read_gpu_vram=lambda force=False: {"total_mb": 8151, "used_mb": 0})
    ctx_free, _ = _adaptive_ctx_and_gpu("llama3.1:8b", 1024, fake_router_free)
    assert ctx_free == 4096


def test_generate_ollama_response_releases_slot_on_inference_error(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    from core import ollama_provider
    from core.smart_model_router import SmartModelRouter

    router = SmartModelRouter()
    monkeypatch.setattr("core.smart_model_router.get_smart_model_router", lambda *a, **k: router)
    monkeypatch.setattr(ollama_provider, "ensure_ollama_ready", lambda *a, **k: {"ready": True, "models": ["gemma3:4b"]})
    monkeypatch.setattr(router, "select_model", lambda *a, **k: {"model": "gemma3:4b", "canonical": "gemma3:4b", "reason": "test", "switching": False})
    monkeypatch.setattr(router, "prepare_residency_for_switch", lambda *a, **k: [])
    monkeypatch.setattr(ollama_provider, "open_local_inference", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("network boom")))

    res = ollama_provider.generate_ollama_response("ping", model="gemma3:4b")
    assert res["success"] is False
    # Semaphore slot MUST be free after failure
    assert router.acquire_slot(timeout=0.05) is True
    router.release_slot()


def test_ollama_health_manager_uses_p95_and_bounded_35s_cap(monkeypatch):
    from core.ollama_health_manager import (
        MAX_BOUNDED_TIMEOUT_SEC,
        STATUS_DEGRADED,
        STATUS_ONLINE,
        OllamaHealthManager,
    )

    assert MAX_BOUNDED_TIMEOUT_SEC == 35.0
    mgr = OllamaHealthManager()
    try:
        monkeypatch.setattr("core.ollama_health_manager.check_ollama_health", lambda *a, **k: {"ready": True, "models": ["gemma3:4b"]})
        with mgr._lock:
            mgr._latencies = [200.0] * 19 + [9500.0]
        mgr._run_check()
        # 19/20 fast + 1 outlier => p95 is 200ms (< 8000ms), NOT DEGRADED
        assert mgr.get_status() == STATUS_ONLINE

        with mgr._lock:
            mgr._latencies = [200.0] * 17 + [9500.0] * 3
        mgr._run_check()
        assert mgr.get_status() == STATUS_DEGRADED
        assert mgr.get_bounded_timeout(60.0) <= 35.0
    finally:
        mgr.stop()


def test_barge_in_distinguishes_commands_from_stop_phrases():
    from core.voice_foundation import BargeInCoordinator

    coord = BargeInCoordinator()
    assert coord.is_barge_in("Jarvis ruk") is True
    assert coord.is_barge_in("stop") is True
    assert coord.is_barge_in("Jarvis, stop Spotify") is False
    assert coord.is_barge_in("Jarvis, cancel my 5pm reminder") is False


def test_live_devices_disambiguates_duplicate_labels():
    from core import live_devices

    fake_devs = [
        {"name": "Speakers (Realtek Audio)", "max_input_channels": 0, "max_output_channels": 2, "hostapi": 0},
        {"name": "Speakers (Realtek Audio)", "max_input_channels": 0, "max_output_channels": 2, "hostapi": 0},
    ]
    fake_sd = SimpleNamespace(
        query_devices=lambda: fake_devs,
        query_hostapis=lambda idx: {"name": "MME"},
        default=SimpleNamespace(device=(None, 0)),
    )
    cat = live_devices.catalog(fake_sd, "output")
    labels = list(cat.keys())
    assert len(labels) == 2
    assert any("#0" in lbl for lbl in labels)
    assert any("#1" in lbl for lbl in labels)


def test_intent_routing_ki_chat_and_incoming_call_check():
    from core.intent_router import classify_intent

    r_chat = classify_intent("Jarvis, Ki ki chat kholo.")
    assert r_chat["intent"] == "WHATSAPP_OPEN_CHAT"
    assert r_chat.get("contact", "").lower() == "ki"

    r_check = classify_intent("Jarvis, incoming WhatsApp call check karo.")
    assert r_check["intent"] == "WHATSAPP_CALL_CHECK"
    assert r_check.get("action") == "check_calls"


def test_whatsapp_unverified_ki_fallback_not_in_directory_and_not_cached(monkeypatch):
    from actions import windows_whatsapp_desktop_executor as wde

    monkeypatch.setattr("actions.contact_directory.resolve_saved_contact", lambda *a, **k: None)
    res = wde.resolve_contact_ambiguity("Ki")
    assert res["status"] == "RESOLVED"
    assert res.get("in_directory") is False

    wde._SENT_MESSAGES_DEDUP_CACHE.clear()
    with patch("core.operator_actions.allowed", return_value=True), \
         patch.object(wde, "resolve_contact_ambiguity", return_value={"status": "RESOLVED", "contact": "Ki", "in_directory": False}), \
         patch("actions.whatsapp_desktop_dom.desktop_action", return_value={"success": False, "status": "SEND_ERROR", "message": "send failed"}):
        out = wde.send_windows_whatsapp_desktop_message("Ki", "hello", force_send=True)
        assert out["success"] is False
        assert len(wde._SENT_MESSAGES_DEDUP_CACHE) == 0


def test_context_engine_word_boundary_preserves_weather():
    from core.context_engine import ConversationState

    st = ConversationState()
    st.update(last_contact="Rahul")
    resolved = st.resolve_reference("check weather and tell her")
    sub = resolved.get("substituted_text", "")
    assert "weather" in sub.lower()
    assert "Rahul" in sub


def test_security_file_controller_medium_and_local_view_errors(monkeypatch):
    from core.security import RiskLevel, SecurityManager

    sec = SecurityManager()
    assert sec.classify_risk("file_controller", {"action": "move_file"}) == RiskLevel.MEDIUM

    from core import local_view

    stop = threading.Event()
    monkeypatch.setattr("core.ollama_provider.get_ollama_provider", lambda: SimpleNamespace(base_url="http://127.0.0.1:11434"))
    monkeypatch.setattr("core.ollama_provider.get_available_ollama_models", lambda *a, **k: ["gemma3:4b"])

    class _FakeReply:
        def __init__(self, payload):
            self._p = json.dumps(payload).encode()
        def read(self):
            return self._p
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    def fake_open(base, req, timeout):
        url = req.full_url
        if url.endswith("/api/show"):
            return _FakeReply({"capabilities": ["completion", "vision"]})
        if url.endswith("/api/ps"):
            return _FakeReply({"models": []})
        raise AssertionError(url)

    monkeypatch.setattr("core.ollama_provider.open_local_inference", fake_open)
    with patch("subprocess.check_output", side_effect=FileNotFoundError("no nvidia-smi")):
        with pytest.raises(local_view.VisionUnavailable, match="nvidia-smi unavailable"):
            list(local_view.vision_answer("what is on screen", b"PNG", stop))


def test_outlook_and_college_fixes(tmp_path, monkeypatch):
    from core.connectors.microsoft_outlook_connector import MicrosoftOutlookConnector
    from core.connectors.base import ConnectionState

    conn = MicrosoftOutlookConnector(
        account=SimpleNamespace(
            is_configured=lambda: True,
            is_connected=lambda: True,
            configured_email=lambda: "student@example.invalid",
            fetch_messages=lambda limit=5: [{"id": "m1", "subject": "Notice"}],
            get_status=lambda: ConnectionState.CONNECTED,
        )
    )
    res = conn.sync()
    assert res["success"] is True
    assert len(res["messages"]) == 1

    from actions import college_mode

    monkeypatch.setattr(college_mode, "COLLEGE_CONFIG_PATH", tmp_path / "college_schedule.json")
    cfg = college_mode.load_college_config()
    cfg["attendance"] = {"CED1002": {"attended": 1, "total": 1, "min_pct": 75}}
    college_mode.save_college_config(cfg)
    out = college_mode.college_mode({"action": "mark_attendance", "course": "CED1002", "status": "present"})
    assert out["success"] is True
    reloaded = college_mode.load_college_config()
    assert reloaded["attendance_official"] is False
    assert reloaded["attendance_source"] == "USER_REPORTED"

    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "prof"))
    alias_res = college_mode.college_mode({"action": "course_room_lookup", "query": "MED 1001 room"})
    assert alias_res["success"] is True
    assert "D217" in alias_res["message"]

    from actions import college_erp

    parsed = college_erp.SNUErpSync().parse_attendance_table("PHY 1011 8 / 10 (80%)", official=False)
    assert parsed["PHY 1011"]["provenance"] == "USER_REPORTED"

    from actions.college_intelligence import CollegeIntelligence

    ci = CollegeIntelligence()
    captured_dt = {}

    class _FakeSched:
        def list_reminders(self, status=None):
            return []

        def schedule_reminder(self, *, message, target_dt, timezone="Asia/Kolkata"):
            captured_dt["target_dt"] = target_dt
            captured_dt["tz"] = timezone
            return SimpleNamespace(reminder_id="rem_1")

    monkeypatch.setattr(ci, "config", lambda: {"timezone": "Asia/Kolkata", "notification_categories": {"announcements": True}})
    monkeypatch.setattr(ci, "state", lambda: {
        "notices": {
            "n1": {
                "id": "n1",
                "event_date": "2099-01-12",
                "start": "2099-01-12T04:30:00+00:00",  # 10:00 IST -> -1h = 09:00 IST
                "title": "Quiz",
            }
        }
    })
    monkeypatch.setattr("core.reminder_scheduler.get_reminder_scheduler", lambda: _FakeSched())
    scheduled_ids = ci.schedule_academic_reminders()
    assert scheduled_ids == ["rem_1"]
    assert captured_dt["target_dt"] == datetime(2099, 1, 12, 9, 0)


def test_blindspot_canonical_tools_and_speech_formatter(tmp_path, monkeypatch):
    from core.register_tools import CANONICAL_TOOL_NAMES, _register_all_tools_unlocked
    from core.tool_registry import default_tool_registry
    from actions.script_executor import create_script
    from actions.visual_agent import visual_agent
    from actions.windows_services import get_service_status
    from actions.dev_agent import dev_agent
    from memory import personal_profile
    from core.speech_formatter import format_speech_summary

    _register_all_tools_unlocked()
    assert len(CANONICAL_TOOL_NAMES) == 31
    for name in ("windows_service_control", "create_script", "visual_agent", "dev_agent", "personal_profile"):
        assert default_tool_registry.get_tool(name) is not None

    sc = create_script("print('ok')", "py", filename="probe_test", target_dir=str(tmp_path))
    assert sc["success"] is True
    assert (tmp_path / "probe_test.py").exists()

    svc = get_service_status("Spooler")
    assert isinstance(svc, dict)

    va = visual_agent({"action": "status"})
    assert isinstance(va, dict)

    assert "describe the project" in dev_agent({"description": ""}).lower()

    monkeypatch.setattr(personal_profile, "PROFILE_FILE", tmp_path / "profile.json")
    personal_profile._profile_instance = None
    assert personal_profile.personal_profile_tool({"action": "set", "key": "nickname", "value": "Boss"})["success"] is True
    got = personal_profile.personal_profile_tool({"action": "get", "key": "nickname"})
    assert got["success"] is True and "Boss" in got["message"]

    spoken = format_speech_summary({"spoken_summary": "Token is AIzaSy" + "A" * 33})
    assert "AIzaSy" not in spoken
    assert "[REDACTED]" in spoken
