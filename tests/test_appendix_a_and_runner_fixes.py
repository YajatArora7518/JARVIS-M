"""Tests for Appendix A exception handling fixes, log redaction, and phase1_test_runner races."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import psutil
import pytest

from tools.phase1_test_runner import cleanup_descendants, poll_descendants, run_status


def test_runner_child_exiting_during_enumeration_and_pid_reuse_and_orphans():
    # 1. Child exiting during owner.children(recursive=True) -> NoSuchProcess is NOT a cleanup error!
    owner = MagicMock()
    owner.children.side_effect = psutil.NoSuchProcess(9999)
    tracked = {}
    stats = {}
    issue = poll_descendants(owner, tracked, psutil, stats=stats)
    assert issue is None
    assert stats["disappeared"] == 1

    # 2. AccessDenied on children() IS reported (not confused with disappearance)
    ad_exc = psutil.AccessDenied(8888)
    owner.children.side_effect = ad_exc
    issue2 = poll_descendants(owner, tracked, psutil, stats=stats)
    assert issue2 is not None and issue2[0] == "AccessDenied"

    # 3. PID reuse vs real orphan vs AccessDenied in cleanup_descendants
    reused_proc = MagicMock(pid=111)
    reused_proc.is_running.return_value = True
    reused_proc.create_time.return_value = 9999.0  # different create_time from 1000.0

    exited_proc = MagicMock(pid=222)
    exited_proc.is_running.return_value = False

    orphan_proc = MagicMock(pid=333)
    orphan_proc.is_running.side_effect = [True, True, False]
    orphan_proc.create_time.return_value = 1000.0

    denied_proc = MagicMock(pid=444)
    denied_proc.is_running.side_effect = psutil.AccessDenied(444)

    descendants = {
        (111, 1000.0): (reused_proc, "reused.exe"),
        (222, 1000.0): (exited_proc, "exited.exe"),
        (333, 1000.0): (orphan_proc, "orphan.exe"),
        (444, 1000.0): (denied_proc, "denied.exe"),
    }
    cleaned, errors, pid_reuse = cleanup_descendants(descendants, psutil)
    assert pid_reuse == 1
    reused_proc.terminate.assert_not_called()
    assert 333 in cleaned
    orphan_proc.terminate.assert_called_once()
    assert any(e["pid"] == 444 and "AccessDenied" in e["error"] for e in errors)

    # 4. Separate pytest exit code 0 vs wrapper cleanup error -> non-zero wrapper exit code
    assert run_status({"timeout": False, "pytest_exit_code": 0, "cleanup_errors": errors}) == 1
    assert run_status({"timeout": False, "pytest_exit_code": 0, "cleanup_errors": []}) == 0
    assert run_status({"timeout": True, "pytest_exit_code": 0, "cleanup_errors": []}) == 124


def test_appendix_a_fixed_sites_and_sanitized_logging(tmp_path, monkeypatch, caplog):
    import actions.whatsapp_automation as wa_auto
    from agent.ambient_orchestrator import AmbientOrchestrator
    from agent.proactive import ProactiveMonitor
    from core.connectors.google_connector import GoogleConnector
    from core.outbox import OutboxQueue
    from core.rules_engine import RulesEngine
    from core.smart_model_router import SmartModelRouter

    # Corrupt autoreply config stays disabled & flagged corrupt without dumping secrets
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    cfg_p = tmp_path / "autoreply.json"
    state_p = tmp_path / "autoreply_state.json"
    cfg_p.write_text("{corrupt", encoding="utf-8")
    state_p.write_text("{corrupt", encoding="utf-8")
    monkeypatch.setattr(wa_auto, "_autoreply_config_path", lambda: cfg_p)
    monkeypatch.setattr(wa_auto, "_autoreply_state_path", lambda: state_p)
    with caplog.at_level("WARNING"):
        cfg_res = wa_auto.load_autoreply_config()
        st_res = wa_auto.load_autoreply_state()
    assert cfg_res["enabled"] is False and cfg_res.get("corrupt") is True
    assert st_res.get("corrupt") is True

    # CDP end_call error returns CALL_END_UNCERTAIN rather than no-active-call
    def _close_and_raise(coro):
        coro.close()
        raise TimeoutError("cdp lost")

    with patch.object(wa_auto, "is_cdp_active", return_value=True), \
         patch.object(wa_auto.browser_automation_engine, "run", side_effect=_close_and_raise):
        end_res = wa_auto.whatsapp_end_call()
    assert end_res["status"] == "CALL_END_UNCERTAIN"
    assert end_res["verified"] is False

    # Google work disconnect: PermissionError returns False (does not swallow real failure)
    gc = GoogleConnector()
    fake_tok = tmp_path / "work_tok.json"
    fake_tok.write_text("{}", encoding="utf-8")
    with patch.object(gc, "_get_account_token_file", return_value=fake_tok), \
         patch("keyring.delete_password", side_effect=PermissionError("vault access denied")):
        assert gc.disconnect("work") is False

    # RulesEngine undo_execution fails loudly if frame transition raises
    re_storage = tmp_path / "rules.json"
    re_rec = tmp_path / "rule_receipts.json"
    re_rec.write_text(json.dumps({"version": 1, "receipts": [{"exec_id": "ex1", "artifact_ref": {"frame_id": "f1"}, "undone": False}]}))
    fe = MagicMock()
    fe.transition.side_effect = RuntimeError("locked frame")
    eng = RulesEngine(storage_path=re_storage, frame_engine=fe)
    undo_res = eng.undo_execution("ex1")
    assert undo_res["success"] is False and undo_res["status"] == "UNDO_TRANSITION_FAILED"

    # SmartModelRouter preserves ai_routing.json even if profile mirror fails
    smr = SmartModelRouter(base_url="http://127.0.0.1:11434")
    with patch("core.profile_manager.save_profile_metadata", side_effect=OSError("profile locked")):
        pol = smr.set_cloud_policy("local_only")
    assert pol == "local_only"
    assert smr._profile_mirror_error == "OSError"

    # ProactiveMonitor.start returns False cleanly if ambient orchestrator fails
    pm = ProactiveMonitor()
    with patch("agent.ambient_orchestrator.ambient_orchestrator.start", side_effect=RuntimeError("boom")):
        ok_start = pm.start()
    pm.stop()
    assert ok_start is False and pm._ambient_error == "RuntimeError"

    # AmbientOrchestrator records memory dedup fallback if ledger write raises
    ao = AmbientOrchestrator(speak_callback=lambda msg: True)
    fake_alert = {"type": "IMPORTANT_EMAIL", "priority": "HIGH", "message": "SecretUser@example.com subject", "dedup_key": "dkey_1"}
    with patch("agent.proactive_engine.proactive_decision_engine.evaluate_proactive_speech", side_effect=[None, {"type": "IMPORTANT_EMAIL", "message": "Alert"}]), \
         patch("core.proactive_intelligence.evaluate_proactive_alerts", return_value=fake_alert), \
         patch("core.proactive_intelligence.mark_alert_delivered", side_effect=OSError("disk full")), \
         patch("agent.daily_planner.get_daily_planner") as gp:
        gp.return_value.next_check_in.return_value = None
        dec = ao.tick()
    assert dec is not None and dec.get("marker_save_failed") is True
    assert "dkey_1" in ao._delivered_dedup_cache

    # Outbox receipt ledger write failure does not fail execution nor mask sync_pending
    ob = OutboxQueue(storage_path=tmp_path / "outbox.json")
    it = ob.create_draft(kind="whatsapp_message", recipient="Tester", subject="", body="Hello test")
    tok = ob.get_approval_token(it.item_id)
    with patch("core.receipts_ledger.get_receipts_ledger", side_effect=OSError("ledger locked")):
        ob_res = ob.approve_and_execute(it.item_id, tok, lambda x: {"success": True, "message": "Sent"})
    assert ob_res["success"] is True and ob_res["receipt_sync_pending"] is True

    # Ensure raw sensitive strings (e.g. email in alert) were NOT dumped into warning logs
    assert "SecretUser@example.com" not in caplog.text


def test_workspace_ui_preference_failure_stays_muted_and_blocks_unsaved_capture(tmp_path, monkeypatch):
    from agent.awareness.permissions import permission_manager, privacy_mode_manager
    from agent.awareness.screen_provider import screen_provider
    import workspace_ui as wui

    # Fake minimal UI object exercising real WorkspaceWindow preference methods
    prof = tmp_path / "JARVIS" / "profiles" / "default"
    (prof / "settings").mkdir(parents=True)
    (prof / "settings" / "profile.json").write_text(json.dumps({"profile_id": "default", "microphone_enabled": False}), encoding="utf-8")
    monkeypatch.setattr(wui, "profile_root", lambda: prof)

    notices = []
    fake_ws = SimpleNamespace(
        muted=True,
        _preference_save_error=None,
        _proactive_timer=MagicMock(),
        _proactive_enabled=True,
        _push_notification=lambda title, msg: notices.append((title, msg)),
    )

    # Mic preference save failure must force muted=True and notify unsaved state
    with patch("core.local_stt.check_local_speech_readiness", return_value={"ready": True}), \
         patch("core.profile_manager.save_profile_metadata", return_value=False) as save:
        wui.WorkspaceWindow._toggle_mic_mute(fake_ws)
        save.assert_called_once()
    assert fake_ws.muted is True
    assert fake_ws._preference_save_error is not None
    assert any("unsaved" in m.lower() or "muted" in m.lower() for _, m in notices)

    # Awareness permission save failure must NOT enable screen_provider
    screen_provider.disable()
    with patch.object(permission_manager, "set_permission", return_value=False):
        wui.WorkspaceWindow._toggle_awareness_permission_ui(fake_ws, "SCREEN_ACCESS", True)
    assert screen_provider.is_enabled() is False

    # _safe_screen_context fails closed if require_clearance throws
    with patch("agent.awareness.permissions.require_clearance", side_effect=RuntimeError("denied")):
        sc_res = wui.WorkspaceWindow._safe_screen_context(fake_ws)
    assert sc_res["status"] == "SCREEN_UNAVAILABLE"

    # _poll_proactive_alerts_tick fails closed when clearance raises
    with patch("agent.awareness.permissions.require_clearance", side_effect=RuntimeError("unreadable")):
        tick_res = wui.WorkspaceWindow._poll_proactive_alerts_tick(fake_ws, manual=False)
    assert tick_res is None


def test_semester_autosync_reload_and_paginated_cancel_and_task_reminder_errors():
    from actions.semester_autosync import SemesterAutoSync
    from agent.task_manager import UnifiedTaskManager

    sync = SemesterAutoSync()
    with patch("actions.college_schedule.schedule_query_engine.store.reload", side_effect=OSError("corrupt cache")):
        assert sync._reload_schedule_store() is False
    assert sync._schedule_reload_stale is True

    # Paginated cancel handles pageToken across >50 events and reports partial failure if DELETE fails
    ci = MagicMock()
    ci.calendar_read.api.side_effect = [
        {
            "items": [{"id": "JARVIS-CLASS-1", "description": "JARVIS-managed class event"}],
            "nextPageToken": "page2",
        },
        {
            "items": [{"id": "JARVIS-CLASS-2", "description": "JARVIS-managed class event"}],
            "nextPageToken": None,
        },
    ]
    ci.calendar.api.side_effect = [None, RuntimeError("403 forbidden")]
    cancelled = sync._cancel_prev_semester_events(ci, "user@snu.edu.in", current_prefix="JARVIS-CLASS-CUR-")
    assert cancelled == 1
    assert sync._last_cancel_report["failed_deletes"] == 1
    assert sync._last_cancel_report["partial"] is True

    # TaskManager records last_reminder_error if reminder registration raises
    tm = UnifiedTaskManager()
    with patch("actions.reminder.reminder", side_effect=OSError("schtasks failed")), \
         patch.object(tm, "_save_tasks"):
        task, ok = tm.add_task("Test task", set_system_reminder=True, due_at="2027-01-20 09:00")
    assert ok is True and task.reminder_set is False
    assert tm.last_reminder_error == "OSError"
