"""Regression tests for the Dec 19 'Fix, Link and Prove Everything' Plan (Phases 0-2)."""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_storage_rolling_10_backups_integrity_check_and_restore(tmp_path):
    from core.storage_security import (
        MAX_TIMESTAMPED_BACKUPS,
        atomic_write_json,
        list_backups,
        restore_from_backup,
        run_startup_integrity_check,
    )

    assert MAX_TIMESTAMPED_BACKUPS == 10
    target = tmp_path / "profile" / "notes" / "important.json"
    for idx in range(13):
        atomic_write_json(target, {"schema_version": 1, "rev": idx})
        time.sleep(0.01)

    baks = [b for b in list_backups(target) if not b.get("legacy")]
    assert len(baks) == 10
    assert all(b["valid"] is True and b["sha256"] for b in baks)

    # Corrupt file directly -> startup check reports it WITHOUT overwriting damaged bytes
    target.write_text("{broken-json", encoding="utf-8")
    check = run_startup_integrity_check(tmp_path / "profile")
    assert check["ok"] is False
    assert check["issues_count"] == 1
    assert target.read_text(encoding="utf-8") == "{broken-json"
    assert check["issues"][0]["valid_backups_available"] >= 1

    # Explicit restore quarantines corrupt file and restores verified backup
    res = restore_from_backup(target)
    assert res["restored"] is True
    assert res["quarantined_previous"] is not None
    assert Path(res["quarantined_previous"]).read_text(encoding="utf-8") == "{broken-json"
    restored_obj = json.loads(target.read_text(encoding="utf-8"))
    assert isinstance(restored_obj.get("rev"), int)
    assert run_startup_integrity_check(tmp_path / "profile")["ok"] is True


def test_tool_registry_tri_state_outcome_retry_policy_and_idempotency():
    from core.tool_registry import Tool, ToolRegistry, classify_retry_policy

    reg = ToolRegistry()
    safe_calls = {"n": 0}
    unsafe_calls = {"n": 0}

    def flaky_read(**kwargs):
        safe_calls["n"] += 1
        if safe_calls["n"] < 2:
            return {"success": False, "status": "FAILED", "message": "transient"}
        return {"success": True, "verified": True, "status": "SUCCESS", "message": "ok"}

    def flaky_send(**kwargs):
        unsafe_calls["n"] += 1
        return {"success": False, "status": "TIMED_OUT", "message": "timeout"}

    def unverified_ok(**kwargs):
        return {"success": True, "message": "claimed done without proof"}

    reg.register(Tool("system_info", "Safe read", {}, execute_func=flaky_read))
    reg.register(Tool("notes_manager", "Unsafe write", {}, execute_func=flaky_send))
    reg.register(Tool("open_app", "Unverified writer", {}, execute_func=unverified_ok))

    assert classify_retry_policy("system_info")["retry_class"] == "safe"
    assert classify_retry_policy("system_info")["max_attempts"] == 3
    assert classify_retry_policy("whatsapp", {"action": "send_message"})["retry_class"] == "unsafe"
    assert classify_retry_policy("whatsapp", {"action": "send_message"})["max_attempts"] == 1
    assert classify_retry_policy("notes_manager", {"action": "write"})["retry_class"] == "unsafe"

    # Safe read retries and succeeds with VERIFIED_SUCCESS
    r_safe = reg.execute_tool("system_info", {})
    assert safe_calls["n"] == 2
    assert r_safe.outcome == "VERIFIED_SUCCESS"
    assert r_safe.diagnostics["attempts"] == 2

    # Unsafe mutating action executes MAX 1 attempt even on timeout -> UNKNOWN
    r_unsafe = reg.execute_tool("notes_manager", {"action": "write", "text": "Hi"}, idempotency_key="idem-note-1")
    assert unsafe_calls["n"] == 1
    assert r_unsafe.outcome == "UNKNOWN"

    # Replaying identical idempotency_key is strictly blocked
    r_dup = reg.execute_tool("notes_manager", {"action": "write", "text": "Hi"}, idempotency_key="idem-note-1")
    assert r_dup.success is False
    assert r_dup.status == "BLOCKED"
    assert r_dup.error == "IDEMPOTENT_REPLAY_BLOCKED"
    assert unsafe_calls["n"] == 1

    # success=True without verified=True MUST downgrade to UNKNOWN
    r_unv = reg.execute_tool("open_app", {"app_name": "notepad"})
    assert r_unv.outcome == "UNKNOWN"


def test_local_only_blocks_charon_tts_and_logs_privacy_audit(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    monkeypatch.delenv("JARVIS_CLOUD_AI", raising=False)

    from core import ai_policy
    from core.privacy_audit import read_privacy_audit
    from core.profile_manager import save_profile_metadata
    from core.smart_model_router import CLOUD_LOCAL_ONLY, SmartModelRouter

    # Simulate profile that previously opted into charon_reply_only
    save_profile_metadata({
        "setup_completed": True,
        "basic_mode": False,
        "ai_provider": "local_ai",
        "charon_reply_only": True,
    })
    assert ai_policy.charon_reply_selected() is True

    # Switching explicit Local Only MUST kill even Charon reply voice
    SmartModelRouter().set_cloud_policy(CLOUD_LOCAL_ONLY, persist=True)
    assert ai_policy.is_explicit_local_only() is True
    assert ai_policy.is_cloud_ai_allowed() is False
    assert ai_policy.charon_reply_selected() is False
    assert ai_policy.reply_voice_allowed() is False
    with pytest.raises(ai_policy.CloudAIBlocked):
        ai_policy.assert_reply_voice_allowed()

    events = read_privacy_audit(limit=20)
    assert any(e["event_type"] == "CLOUD_ACCESS" and e["outcome"] == "BLOCKED" and e["reason"] == "LOCAL_ONLY" for e in events)


def test_sensitive_window_blocklist_rejects_banking_and_private_browsing(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))

    from actions import screen_processor
    from core.privacy_audit import read_privacy_audit

    for bad_title in (
        "HDFC NetBanking - Account Summary",
        "PayPal Checkout - Confirm Payment",
        "Mozilla Firefox - Private Browsing",
        "Bitwarden Password Vault",
    ):
        fake_win = SimpleNamespace(width=800, height=600, left=0, top=0, right=800, bottom=600, title=bad_title)
        with patch("agent.awareness.permissions.require_clearance", return_value=True):
            with pytest.raises(PermissionError, match="Protected window"):
                screen_processor._capture_active_window(fake_win)

    events = read_privacy_audit(limit=20)
    assert any(e["event_type"] == "SCREEN_CAPTURE" and e["outcome"] == "BLOCKED" for e in events)


def test_trace_id_planner_validation_college_states_and_csv_completeness():
    from actions.semester_autosync import format_timetable_state_badge, timetable_item_state
    from core.command_pipeline import process_user_command
    from core.register_tools import validate_planner_tool_references

    # Planner references validate loudly
    val = validate_planner_tool_references()
    assert val["ok"] is True
    assert val["canonical_count"] == 31

    # Trace ID flows end-to-end on pipeline responses
    res = process_user_command("time kya hua hai?", source="text")
    assert res["success"] is True
    assert str(res.get("trace_id", "")).startswith("TRC-")

    # Timetable states clearly distinguish Draft / Unconfirmed / Confirmed
    assert timetable_item_state({"room": "B315", "room_verified": True}, semester_status="DRAFT") == "Draft"
    assert timetable_item_state({"room": "TBA", "room_verified": False}, semester_status="ACTIVE") == "Unconfirmed"
    assert timetable_item_state({"room": "B315", "room_verified": True}, semester_status="ACTIVE") == "Confirmed"
    assert format_timetable_state_badge({"room": "TBA", "room_verified": False}, semester_status="ACTIVE") == "[UNCONFIRMED]"

    # 73-to-31 CSV contains all 73 historical entries
    csv_path = ROOT / "evidence" / "0.12.2" / "TOOL_MIGRATION_73_TO_31.csv"
    with csv_path.open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 73
    assert (ROOT / "evidence" / "0.12.2" / "STATUS_REGISTRY.csv").is_file()
    assert (ROOT / "docs" / "LIMITS_AND_PRIVACY.md").is_file()
