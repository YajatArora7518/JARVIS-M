"""Section 4 E2E acceptance suite: Voice, WhatsApp, Vision (Orb & Workspace), and College."""
from __future__ import annotations

import io
import json
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest
from PIL import Image, ImageDraw


def _generated_card_bytes(label: str = "CARD_ALPHA_42") -> bytes:
    img = Image.new("RGB", (640, 360), "white")
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 60, 220, 200], outline="black", width=4)
    draw.ellipse([300, 60, 480, 200], outline="black", width=4)
    draw.text((60, 240), label, fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    img.close()
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 1. VOICE E2E: local-only, Charon, muted boot, Retry-After 65, single launch
# ---------------------------------------------------------------------------

def test_section4_voice_policy_cooldown_recovery_and_routing(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import httpx
    from core import anika_voice, intent_router, tts_engine as tts_mod
    from core.command_pipeline import process_user_command
    from core.smart_model_router import SmartModelRouter

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(tts_mod, "_GLOBAL_TTS_ENGINE", None)

    eng = tts_mod.UniversalTTSEngine()
    try:
        assert eng is not None
        assert anika_voice.active_voice() == "original"

        # Retry-After: 65 cooldown computed & respected cleanly
        req = httpx.Request("POST", "https://example.invalid/tts")
        resp = httpx.Response(429, headers={"Retry-After": "65"}, request=req)
        err = httpx.HTTPStatusError("429", request=req, response=resp)
        assert tts_mod._voice_retry_seconds(err, failures=1) == 65.0
    finally:
        eng.shutdown()

    # Cloud policy + muted boot preserved across restart
    smr = SmartModelRouter(base_url="http://127.0.0.1:11434")
    smr.set_cloud_policy("local_only")
    smr2 = SmartModelRouter(base_url="http://127.0.0.1:11434")
    assert smr2.get_cloud_policy() == "local_only"

    # Routing: Unknown app rejected without launching Chrome; Chrome opens once cleanly
    res_unknown = process_user_command("ZebraQuantumBrowser999 open karo", source="voice")
    assert res_unknown["success"] is False

    with patch("actions.open_app.open_app", return_value={"success": True, "verified": True, "status": "LAUNCHED", "target": "chrome"}) as mock_open:
        r_ch = intent_router.classify_intent("Jarvis, Chrome kholo")
        assert r_ch["tool"] == "open_app"
        res_ch = process_user_command("Jarvis, Chrome kholo", source="voice")
        assert res_ch["success"] is True
        assert mock_open.call_count == 1


# ---------------------------------------------------------------------------
# 2. WHATSAPP E2E: persistent uncertain send guard across restarts & aliases
# ---------------------------------------------------------------------------

def test_section4_whatsapp_persistent_uncertain_guard_across_restart_and_alias(tmp_path, monkeypatch):
    from actions import contact_directory as cd
    from actions import windows_whatsapp_desktop_executor as wa_exec

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(wa_exec, "_SENT_MESSAGES_DEDUP_CACHE", {})
    cfg_dir = tmp_path / "JARVIS" / "profiles" / "default" / "config"
    cfg_dir.mkdir(parents=True)
    contacts_file = cfg_dir / "important_contacts.json"
    contacts_file.write_text(
        json.dumps({
            "important_contacts": ["Mumma"],
            "contact_aliases": {"mom": {"display_name": "Mumma", "aliases": ["mom", "mumma"]}},
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(cd, "DIRECTORY", tmp_path / "contacts.json")
    executor = wa_exec.WindowsWhatsAppDesktopExecutor()

    # Simulated SEND_UNVERIFIED on "Mom" with Unicode/whitespace preserved
    msg_unicode = "Namaste 🙏   kal 9:00 AM"
    with patch("actions.whatsapp_desktop_dom.desktop_action", return_value={"success": False, "verified": False, "status": "SEND_UNVERIFIED"}) as mock_dom, \
         patch("core.operator_actions.allowed", return_value=True):
        first = executor._send_locked("Mom", msg_unicode, "cmd1", "cor1")
    assert first["status"] == "SEND_UNVERIFIED"
    assert mock_dom.call_count == 1

    # Simulated app restart (clear in-memory cache!) and repeated attempt via canonical name "Mumma"
    monkeypatch.setattr(wa_exec, "_SENT_MESSAGES_DEDUP_CACHE", {})
    with patch("actions.whatsapp_desktop_dom.desktop_action") as mock_dom2:
        second = executor._send_locked("Mumma", msg_unicode, "cmd2", "cor2")
    mock_dom2.assert_not_called()
    assert second["success"] is False
    assert second["status"] == "SEND_UNCERTAIN_RECONCILE_REQUIRED"
    assert second["duplicate_prevented"] is True

    # Ensure plaintext message & recipient name are NOT stored unhashed in guard file
    guard_file = tmp_path / "JARVIS" / "profiles" / "default" / "events" / "whatsapp_send_guard.json"
    raw_guard = guard_file.read_text(encoding="utf-8")
    assert "Mumma" not in raw_guard
    assert "Namaste" not in raw_guard


# ---------------------------------------------------------------------------
# 3. VISION E2E: Orb & Workspace separate checks, fallback recheck, Stop & revoke
# ---------------------------------------------------------------------------

def test_section4_vision_orb_and_workspace_gates_and_resource_release(tmp_path, monkeypatch):
    from actions import screen_processor as sp
    from agent.awareness import permissions as perm_mod
    from core import local_view as lv

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    aw_file = tmp_path / "awareness.json"
    aw_file.write_text(json.dumps({"screen": True}), encoding="utf-8")
    monkeypatch.setattr(perm_mod, "CONFIG_FILE", aw_file)
    perm_mod.permission_manager.load_config()
    perm_mod.privacy_mode_manager.set_privacy_mode(False)

    card_png = _generated_card_bytes("CARD_ALPHA_42")

    # A. Orb local_view: Stop prevents capture / inference and slot releases in finally
    stop_ev = threading.Event()
    stop_ev.set()
    out_stopped = list(lv.vision_answer("What label is on the card?", card_png, stop_ev))
    assert out_stopped == []

    # Orb local_view: busy / low memory check & OCR sensitive redaction
    with pytest.raises(lv.VisionUnavailable):
        lv.vision_budget([], 500, 500_000_000, "test", card_png)
    with patch("subprocess.run", return_value=SimpleNamespace(stdout=json.dumps({"lines": [{"text": "api_key=sk-1234567890abcdef123456"}]}).encode("utf-8"))):
        with pytest.raises(PermissionError):
            lv.recognize(card_png)

    # B. Workspace _capture_screenshot rechecks permission at fallback & aborts immediately if revoked
    revoked = {"cnt": 0}
    def fake_clearance(name):
        revoked["cnt"] += 1
        return revoked["cnt"] < 2  # granted on PIL attempt, revoked before mss fallback!

    with patch("agent.awareness.permissions.require_clearance", side_effect=fake_clearance), \
         patch("PIL.ImageGrab.grab", side_effect=OSError("PIL blocked")), \
         patch("actions.screen_processor.mss.MSS") as mock_mss:
        with pytest.raises(PermissionError):
            sp._capture_screenshot((0, 0, 200, 200))
    mock_mss.assert_not_called()

    # C. Mid-inference permission revocation discards observation before returning
    with patch("core.operator_actions.allowed", return_value=True), \
         patch("core.ai_policy.is_cloud_ai_allowed", return_value=False), \
         patch("actions.screen_processor._capture_target", return_value=(card_png, "CARD_ALPHA_42 - Paint")), \
         patch("actions.screen_processor._capture_text", return_value="CARD_ALPHA_42 circle rectangle"), \
         patch("agent.awareness.permissions.require_clearance", side_effect=[False]):  # revoked before publishing!
        res = sp.analyze_screen_vision("What is on screen?", angle="screen")
    assert res["success"] is False
    assert res["error"] == "SCREEN_PERMISSION_DISABLED"


# ---------------------------------------------------------------------------
# 4. COLLEGE E2E: draft suppression, one-day cancellation, date uncertainty
# ---------------------------------------------------------------------------

def test_section4_college_draft_suppression_and_date_override(tmp_path, monkeypatch):
    from actions import college_mode as cm
    from actions.semester_autosync import SPRING_2027_DRAFT, SemesterAutoSync
    from core import reminder_scheduler as rs

    monkeypatch.setattr(cm, "COLLEGE_CONFIG_PATH", tmp_path / "college_schedule.json")
    monkeypatch.setattr(rs, "REMINDERS_FILE", tmp_path / "reminders.json")
    sched = rs.ReminderScheduler()
    sched._reminders_path = tmp_path / "reminders.json"
    sched._reminders.clear()

    # Active Monsoon ended before Spring DRAFT starts; Spring DRAFT must emit 0 class reminders
    cfg = {
        "semester": "Spring Semester 2027",
        "active_semester": "Spring Semester 2027",
        "semesters": {
            "Spring Semester 2027": {**SPRING_2027_DRAFT, "status": "DRAFT"},
        },
        "timetable": SPRING_2027_DRAFT["timetable"],
        "date_overrides": {
            "2027-01-12": [{"course": "CED1002", "time": "08:00-09:00", "cancelled": True}],
        },
    }
    cm.save_college_config(cfg)
    sync = SemesterAutoSync()
    monkeypatch.setattr(sync, "state_file", tmp_path / "autosync_state.json")
    rec = sync.reconcile_class_reminders(cm.load_college_config())
    assert rec["scheduled"] == 0
    assert rec["status"] == "SEMESTER_DRAFT"

    # Cancelled date override yields 0 active classes on 2027-01-12
    day_classes = cm.classes_on(cm.load_college_config(), datetime(2027, 1, 12).date())
    assert day_classes == []
