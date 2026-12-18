"""Failing-first regressions for Section 2 P0 critical risks (Dec 18 acceptance repair)."""
from __future__ import annotations

import asyncio
import hashlib
import importlib
import json
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest


# ---------------------------------------------------------------------------
# P0-1: core/storage_security.py — corrupt JSON preservation & recovery
# ---------------------------------------------------------------------------

def test_p0_1_malformed_json_no_backup_failed_quarantine_preserves_bytes_and_blocks_autosave(tmp_path):
    from core import storage_security as ss

    target = tmp_path / "important_state.json"
    bad_bytes = b'{"broken": [1, 2, '
    target.write_bytes(bad_bytes)
    orig_hash = hashlib.sha256(bad_bytes).hexdigest()

    # Force quarantine copy failure with no .bak present
    with patch("core.storage_security.shutil.copy2", side_effect=PermissionError("quarantine denied")):
        res = ss.safe_read_json(target, default={"clean": True})

    # Must preserve original malformed bytes and path untouched
    assert target.exists()
    assert target.read_bytes() == bad_bytes
    assert hashlib.sha256(target.read_bytes()).hexdigest() == orig_hash

    # Explicit recovery error must be exposed and autosave must refuse overwrite
    err = ss.get_recovery_error(target)
    assert err is not None and err.get("recovery_error") is True
    assert err.get("preserved") is True
    assert (isinstance(res, dict) and res.get("recovery_error")) or getattr(res, "recovery_error", False)

    # Later autosave must not overwrite corrupt file with defaults (even after simulated restart)
    ss._RECOVERY_ERRORS.clear()  # simulate fresh process restart
    with pytest.raises(ss.StorageRecoveryError):
        ss.atomic_write_json(target, {"autosave": "defaults"})
    assert hashlib.sha256(target.read_bytes()).hexdigest() == orig_hash


def test_p0_1_invalid_backup_or_write_faults_and_verified_restore(tmp_path):
    from core import storage_security as ss

    target = tmp_path / "prefs.json"
    assert ss.atomic_write_json(target, {"step": 1}, create_backup=True)
    bak = target.with_suffix(".json.bak")
    assert bak.exists()

    # Second write creates verified .bak from {"step": 1} before mutating target to {"step": 2}
    assert ss.atomic_write_json(target, {"step": 2}, create_backup=True)
    assert json.loads(bak.read_text(encoding="utf-8")) == {"step": 1}

    # Exercise legacy-only files separately. A healthy rolling snapshot now
    # recovers even when the compatibility .bak is damaged.
    target = tmp_path / "legacy.json"
    bak = target.with_suffix(".json.bak")
    # Corrupt .bak must fail recovery and preserve primary corrupt bytes
    corrupt_primary = b"{corrupt primary"
    target.write_bytes(corrupt_primary)
    bak.write_bytes(b"{corrupt backup")
    _ = ss.safe_read_json(target, default={"fallback": True})
    assert target.read_bytes() == corrupt_primary
    assert ss.get_recovery_error(target) is not None

    # Valid .bak with verified quarantine successfully restores and clears block
    valid_bak_data = {"step": 1, "restored": True}
    bak.write_text(json.dumps(valid_bak_data), encoding="utf-8")
    restored = ss.safe_read_json(target, default={})
    assert restored == valid_bak_data
    assert json.loads(target.read_text(encoding="utf-8")) == valid_bak_data
    assert ss.get_recovery_error(target) is None

    # Inject disk full on atomic_write_json -> prior valid bytes remain intact
    prior_hash = hashlib.sha256(target.read_bytes()).hexdigest()
    with patch("builtins.open", side_effect=OSError(28, "No space left on device")):
        with pytest.raises(OSError):
            ss.atomic_write_json(target, {"step": 3}, create_backup=True)
    assert hashlib.sha256(target.read_bytes()).hexdigest() == prior_hash


# ---------------------------------------------------------------------------
# P0-2: actions/instagram_automation.py — Share timeout must not claim success
# ---------------------------------------------------------------------------

def test_p0_2_instagram_share_timeout_uncertain_stale_delayed_and_no_duplicate(tmp_path, monkeypatch):
    from actions import instagram_automation as ig

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    media = tmp_path / "photo.jpg"
    media.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg-data")
    caption = "Unique test caption dec18"

    # Simulated page with one stale existing post from before this submission
    page = MagicMock()
    page.click = AsyncMock(side_effect=[None, None, None, None, TimeoutError("Share button timeout")])
    page.fill = AsyncMock()
    chooser = MagicMock()
    chooser.set_files = AsyncMock()

    class _FC:
        async def __aenter__(self):
            return SimpleNamespace(value=asyncio.sleep(0, result=chooser))
        async def __aexit__(self, *a):
            return False

    page.expect_file_chooser = MagicMock(return_value=_FC())
    stale_post = {"id": "post_old_1", "caption": caption}
    page.evaluate = AsyncMock(side_effect=[
        [stale_post],  # baseline before Share click
        [stale_post],  # post-timeout check sees ONLY stale post -> no new post!
    ])

    with patch.object(ig, "is_cdp_active", return_value=True), \
         patch.object(ig.browser_automation_engine, "get_or_open_page", AsyncMock(return_value=page)), \
         patch.object(ig.browser_automation_engine, "run", side_effect=lambda coro, **kw: asyncio.run(coro)):
        first = ig.instagram_create_post(str(media), caption=caption, force_publish=True)

    assert first["success"] is False
    assert first["verified"] is False
    assert first.get("status") == "PUBLISH_UNCERTAIN"

    # Repeated request while previous attempt is PUBLISH_UNCERTAIN:
    # must reconcile FIRST instead of clicking Share again; if delayed post now appears (new id), reconcile as published!
    page2 = MagicMock()
    page2.click = AsyncMock()
    page2.evaluate = AsyncMock(return_value=[stale_post, {"id": "post_new_2", "caption": caption}])

    with patch.object(ig, "is_cdp_active", return_value=True), \
         patch.object(ig.browser_automation_engine, "get_or_open_page", AsyncMock(return_value=page2)), \
         patch.object(ig.browser_automation_engine, "run", side_effect=lambda coro, **kw: asyncio.run(coro)):
        second = ig.instagram_create_post(str(media), caption=caption, force_publish=True)

    page2.click.assert_not_awaited()
    assert second["verified"] is True
    assert second.get("duplicate_prevented") is True
    assert second.get("reconciled") is True


# ---------------------------------------------------------------------------
# P0-3: actions/college_mode.py — Exam validation, separate outcomes, reconcile
# ---------------------------------------------------------------------------

def test_p0_3_college_exam_invalid_date_partial_failure_and_reconcile(tmp_path, monkeypatch):
    from actions import college_mode as cm
    from core import reminder_scheduler as rs

    monkeypatch.setattr(cm, "COLLEGE_CONFIG_PATH", tmp_path / "college_schedule.json")
    monkeypatch.setattr(rs, "REMINDERS_FILE", tmp_path / "reminders.json")
    sched = rs.ReminderScheduler()
    sched._reminders_path = tmp_path / "reminders.json"
    sched._reminders.clear()

    # 1. Invalid calendar date must fail cleanly without saving
    bad = cm.college_mode({"action": "add_exam", "course": "CS101", "title": "Quiz", "date": "2027-02-30"})
    assert bad["success"] is False
    assert bad.get("exam_save", {}).get("success") is False
    assert len(cm.load_college_config().get("exams", [])) == 0

    # 2. Forced scheduling failure on 3-day reminder must NOT claim success or scheduled reminders
    future_date = (datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(days=10)).strftime("%Y-%m-%d")
    orig_sched = rs.ReminderScheduler.schedule_reminder
    calls = {"n": 0}

    def fail_first(self, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("Task Scheduler DB locked")
        return orig_sched(self, *args, **kwargs)

    with patch.object(rs.ReminderScheduler, "schedule_reminder", fail_first):
        partial = cm.college_mode({
            "action": "add_exam",
            "course": "MAT1004",
            "title": "Midterm",
            "date": future_date,
            "room": "B315",
        })

    assert partial["exam_save"]["success"] is True
    assert partial["three_day_reminder"]["success"] is False
    assert partial["one_day_reminder"]["success"] is True
    assert partial["verified"] is False
    assert partial["success"] is False
    assert "scheduled" not in partial["message"].lower() or "not scheduled" in partial["message"].lower() or "failed" in partial["message"].lower()

    # 3. Reconcile schedules ONLY the missing 3-day reminder using stable IDs without duplicating 1-day
    rec = cm.college_mode({"action": "reconcile_exam_reminders"})
    assert rec["success"] is True
    assert rec["created_count"] == 1
    assert len(sched.list_reminders(status=None)) == 2


# ---------------------------------------------------------------------------
# P0-4: _smart_click & semantic_click — unique target & stop on timeout
# ---------------------------------------------------------------------------

def test_p0_4_smart_click_and_semantic_click_zero_ambiguous_and_single_timeout():
    import actions.browser_intelligence as bi
    from actions.browser_control import _BrowserThread, browser_control

    page = MagicMock(url="https://example.com")

    # Case A: Missing element -> 0 click attempts
    loc_zero = MagicMock()
    loc_zero.count = AsyncMock(return_value=0)
    loc_zero.first.click = AsyncMock()
    for fn in ("get_by_role", "get_by_placeholder", "get_by_text", "get_by_label"):
        getattr(page, fn).return_value = loc_zero
    obj = MagicMock(_get_page=AsyncMock(return_value=page))
    res_missing = asyncio.run(_BrowserThread._smart_click(obj, "MissingBtn", "button"))
    assert "could not find" in res_missing.lower()
    assert loc_zero.first.click.await_count == 0

    # Case B: Ambiguous element (count == 2) -> 0 click attempts
    loc_ambig = MagicMock()
    loc_ambig.count = AsyncMock(return_value=2)
    loc_ambig.first.click = AsyncMock()
    for fn in ("get_by_role", "get_by_placeholder", "get_by_text", "get_by_label"):
        getattr(page, fn).return_value = loc_ambig
    with patch.object(bi.browser_automation_engine, "get_existing_page", AsyncMock(return_value=page)):
        res_ambig = asyncio.run(bi._execute("semantic_click", {"description": "Save", "role": "button"}))
    assert res_ambig["success"] is False
    assert res_ambig["status"] == "AMBIGUOUS_TARGET"
    assert loc_ambig.first.click.await_count == 0

    # Case C: Single unique target that times out on click -> EXACTLY 1 click attempt across full chain!
    loc_timeout = MagicMock()
    loc_timeout.count = AsyncMock(return_value=1)
    loc_timeout.first.click = AsyncMock(side_effect=TimeoutError("Timed out"))
    loc_timeout.first.is_visible = AsyncMock(return_value=True)
    loc_timeout.first.is_enabled = AsyncMock(return_value=True)
    for fn in ("get_by_role", "get_by_placeholder", "get_by_text", "get_by_label"):
        getattr(page, fn).return_value = loc_timeout

    msg_smart = asyncio.run(_BrowserThread._smart_click(obj, "Demo button", "button"))
    assert loc_timeout.first.click.await_count == 1
    assert "uncertain" in msg_smart.lower()

    loc_timeout.first.click.reset_mock()
    # Full chain through browser_control with CDP active must NOT fall back to Tier B after CDP timeout!
    with patch("actions.browser_automation.is_cdp_active", return_value=True), \
         patch.object(bi, "is_cdp_active", return_value=True), \
         patch.object(bi.browser_automation_engine, "get_existing_page", AsyncMock(return_value=page)), \
         patch.object(bi.browser_automation_engine, "run", side_effect=lambda c, **k: asyncio.run(c)):
        full_res = browser_control({"action": "semantic_click", "description": "Demo button", "role": "button"})
    assert full_res["success"] is False
    assert full_res["status"] == "CLICK_UNCERTAIN"
    assert loc_timeout.first.click.await_count == 1


# ---------------------------------------------------------------------------
# P0-5: proactive_engine fail-closed, vault error, pref write failure, WhatsApp unknown
# ---------------------------------------------------------------------------

def test_p0_5_proactive_vault_pref_and_whatsapp_inspection(tmp_path, monkeypatch):
    from agent.proactive_engine import ProactiveDecisionEngine
    from agent.awareness.permissions import permission_manager, privacy_mode_manager
    from actions import windows_whatsapp_desktop_executor as wa_exec
    import config

    eng = ProactiveDecisionEngine()

    # Throwing permission check must BLOCK proactive speech
    with patch.object(permission_manager, "is_granted", side_effect=RuntimeError("corrupt perm")), \
         patch.object(privacy_mode_manager, "is_privacy_mode_active", return_value=False):
        out1 = eng.evaluate_proactive_speech({"explicit_event": {"type": "URGENT", "priority": "CRITICAL", "message": "Hi", "urgent": True}})
    assert out1 is None

    # Throwing privacy check must BLOCK proactive speech
    with patch.object(permission_manager, "is_granted", return_value=True), \
         patch.object(privacy_mode_manager, "is_privacy_mode_active", side_effect=OSError("privacy state unreadable")):
        out2 = eng.evaluate_proactive_speech({"explicit_event": {"type": "URGENT", "priority": "CRITICAL", "message": "Hi", "urgent": True}})
    assert out2 is None

    # Vault failure must NOT fall back to default credentials
    with patch("keyring.get_password", side_effect=PermissionError("Vault locked")), \
         patch.dict("os.environ", {"GEMINI_API_KEY": "fake-env-key"}), \
         patch.object(config, "profile_root", return_value=Path("default")):
        assert config.get_api_key("gemini_api_key") == ""

    # Failed WhatsApp process inspection must return UNKNOWN (False), never closed (True)
    with patch.object(wa_exec, "win32_find_whatsapp_hwnd", return_value=None), \
         patch("psutil.process_iter", side_effect=PermissionError("AccessDenied")):
        ok, msg = wa_exec.close_whatsapp()
    assert ok is False
    assert "unknown" in msg.lower()


def test_p0_1_concurrent_writes_and_interrupted_staging_preserve_valid_json(tmp_path):
    from core import storage_security as ss

    target = tmp_path / "concurrent.json"
    ss.atomic_write_json(target, {"count": 0}, create_backup=True)

    # Simulate interrupted write midway through staging
    with patch("core.storage_security._fsync_write_temp", side_effect=OSError("interrupted write")):
        with pytest.raises(OSError):
            ss.atomic_write_json(target, {"count": 999}, create_backup=True)
    assert json.loads(target.read_text(encoding="utf-8")) == {"count": 0}
    assert list(tmp_path.glob("concurrent.json.tmp.*")) == []

    # Concurrent threads serialized cleanly under per-file lock
    def worker():
        lock = ss.get_file_lock(target)
        for _ in range(10):
            with lock:
                cur = ss.safe_read_json(target, default={"count": 0})
                cur["count"] += 1
                ss.atomic_write_json(target, cur, create_backup=True)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert json.loads(target.read_text(encoding="utf-8")) == {"count": 40}


def test_p0_3_both_failures_past_cancel_reschedule_and_duplicate_exams(tmp_path, monkeypatch):
    from actions import college_mode as cm
    from core import reminder_scheduler as rs

    monkeypatch.setattr(cm, "COLLEGE_CONFIG_PATH", tmp_path / "college_schedule.json")
    monkeypatch.setattr(rs, "REMINDERS_FILE", tmp_path / "reminders.json")
    sched = rs.ReminderScheduler()
    sched._reminders_path = tmp_path / "reminders.json"
    sched._reminders.clear()

    # Past date -> zero reminders eligible/dispatched
    past_date = (datetime.now(ZoneInfo("Asia/Kolkata")) - timedelta(days=5)).strftime("%Y-%m-%d")
    res_past = cm.college_mode({"action": "add_exam", "course": "PHY101", "title": "Old Quiz", "date": past_date})
    assert res_past["three_day_reminder"]["eligible"] is False
    assert res_past["one_day_reminder"]["eligible"] is False
    assert len(sched.list_reminders(status=None)) == 0

    # Both reminders fail -> honest failure report
    d_future = (datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(days=12)).strftime("%Y-%m-%d")
    with patch.object(rs.ReminderScheduler, "schedule_reminder", side_effect=OSError("scheduler offline")):
        both_fail = cm.college_mode({"action": "add_exam", "course": "CSD101", "title": "Endsem", "date": d_future})
    assert both_fail["exam_save"]["success"] is True
    assert both_fail["three_day_reminder"]["success"] is False
    assert both_fail["one_day_reminder"]["success"] is False
    assert both_fail["success"] is False
    assert both_fail["verified"] is False

    # Reconcile succeeds and schedules both
    rec = cm.college_mode({"action": "reconcile_exam_reminders"})
    assert rec["created_count"] == 2

    # Duplicate add_exam for same date does not duplicate exam or reminders
    dup = cm.college_mode({"action": "add_exam", "course": "CSD101", "title": "Endsem", "date": d_future})
    assert dup["exam_save"]["duplicate"] is True
    assert dup["three_day_reminder"]["status"] == "ALREADY_SCHEDULED"
    assert len([e for e in cm.load_college_config()["exams"] if e["course"] == "CSD101"]) == 1

    # Cancel 3-day reminder and reconcile -> respects cancellation (does not recreate)
    rid_3d = dup["three_day_reminder"]["reminder_id"]
    sched.cancel_reminder(rid_3d)
    rec2 = cm.college_mode({"action": "reconcile_exam_reminders"})
    assert rec2["skipped_cancelled_count"] == 1
    assert rec2["created_count"] == 0

    # Reschedule exam -> cancels prior pending 1-day and creates 2 new reminders
    d_new = (datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(days=18)).strftime("%Y-%m-%d")
    resched = cm.college_mode({"action": "add_exam", "course": "CSD101", "title": "Endsem", "date": d_new, "reschedule": True})
    assert resched["exam_save"]["status"] == "UPDATED"
    assert resched["three_day_reminder"]["status"] == "SCHEDULED"
    assert resched["one_day_reminder"]["status"] == "SCHEDULED"
    assert sched._reminders[dup["one_day_reminder"]["reminder_id"]].status == rs.ReminderStatus.CANCELLED


def test_p0_5_proactive_permission_states_and_vault_log_redaction(tmp_path, monkeypatch, caplog):
    from agent.proactive_engine import ProactiveDecisionEngine
    from agent.awareness.permissions import PermissionManager, permission_manager, privacy_mode_manager
    import agent.awareness.permissions as perm_mod
    import config

    eng = ProactiveDecisionEngine()
    aw_file = tmp_path / "awareness.json"
    monkeypatch.setattr(perm_mod, "CONFIG_FILE", aw_file)
    pm = PermissionManager()
    monkeypatch.setattr(perm_mod, "permission_manager", pm)

    # Absent file -> denied
    assert pm.is_granted("PROACTIVE_MODE") is False

    # Malformed file -> fail-closed
    aw_file.write_text("{corrupt", encoding="utf-8")
    pm.load_config()
    assert pm.is_granted("PROACTIVE_MODE") is False

    # Valid explicit grant & privacy False -> allowed
    aw_file.write_text(json.dumps({"proactive_mode": True}), encoding="utf-8")
    pm.load_config()
    assert pm.is_granted("PROACTIVE_MODE") is True
    with patch.object(privacy_mode_manager, "is_privacy_mode_active", return_value=False):
        res = eng.evaluate_proactive_speech(
            {"explicit_event": {"type": "ASSIGNMENT_DUE_SOON", "priority": "HIGH", "message": "Due soon", "urgent": True}},
            current_hour=14,
        )
    assert res is not None and res["type"] == "ASSIGNMENT_DUE_SOON"

    # Vault failure never logs secrets
    fake_secret = "SYNTH_SECRET_XYZ_987654"
    with caplog.at_level("WARNING"), \
         patch("keyring.get_password", side_effect=PermissionError(f"denied {fake_secret}")), \
         patch.dict("os.environ", {"SYNTH_KEY": fake_secret}):
        val = config.get_api_key("synth_key")
    assert val == ""
    assert fake_secret not in caplog.text
