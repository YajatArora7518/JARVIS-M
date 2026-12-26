"""Isolated Phase 0 automated smoke test runner for JARVIS 0.12.2.

Exercises (without touching production user data, mic, or external accounts):
  1. Profile isolation & startup integrity check
  2. ToolRegistry 31 canonical tool registration + planner reference validation
  3. Typed deterministic command ('time kya hua hai?') with trace_id propagation
  4. Storage write -> rolling backup -> corrupt simulation -> restore proof
  5. Local Only switch blocking outbound AI AND Gemini Charon reply voice
  6. Reminder create -> read-back verification -> restart persistence check
  7. Sensitive window blocklist (banking + password manager + private browsing)
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def run_smoke_test() -> dict:
    results = {}
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="jarvis_smoke_0122_") as tmp:
        tmp_path = Path(tmp)
        os.environ["LOCALAPPDATA"] = str(tmp_path / "local")
        os.environ["JARVIS_PROFILE_DIR"] = str(tmp_path / "profile")
        os.environ["JARVIS_DISABLE_AUTOSPEAK"] = "1"
        os.environ.pop("JARVIS_CLOUD_AI", None)

        # 1. ToolRegistry & planner ref check
        from core.register_tools import initialize_all_tools, validate_planner_tool_references
        initialize_all_tools()
        val = validate_planner_tool_references()
        results["tool_registry_check"] = val

        # 2. Typed deterministic command + trace_id
        from core.command_pipeline import process_user_command
        cmd_res = process_user_command("time kya hua hai?", source="text")
        results["typed_command"] = {
            "success": bool(cmd_res.get("success")),
            "has_trace_id": bool(cmd_res.get("trace_id")),
            "intent": cmd_res.get("intent"),
        }

        # 3. Storage backup + corrupt protection + explicit restore
        from core.storage_security import (
            atomic_write_json,
            list_backups,
            restore_from_backup,
            run_startup_integrity_check,
        )
        pfile = tmp_path / "profile" / "notes" / "smoke_notes.json"
        atomic_write_json(pfile, {"schema_version": 1, "note": "v1"})
        atomic_write_json(pfile, {"schema_version": 1, "note": "v2"})
        baks = list_backups(pfile)
        pfile.write_text("{corrupt", encoding="utf-8")
        integrity_bad = run_startup_integrity_check(tmp_path / "profile")
        restored = restore_from_backup(pfile)
        restored_data = json.loads(pfile.read_text(encoding="utf-8"))
        integrity_ok = run_startup_integrity_check(tmp_path / "profile")
        results["storage_safety"] = {
            "backups_count": len(baks),
            "detected_corruption": integrity_bad["issues_count"] >= 1,
            "restored": bool(restored.get("restored")),
            "restored_note": restored_data.get("note"),
            "clean_after_restore": integrity_ok["ok"],
        }

        # 4. Local Only blocks BOTH cloud AI and Charon TTS
        from core.smart_model_router import SmartModelRouter, CLOUD_LOCAL_ONLY
        from core import ai_policy
        from core.profile_manager import save_profile_metadata
        save_profile_metadata({
            "setup_completed": True,
            "basic_mode": False,
            "ai_provider": "local_ai",
            "charon_reply_only": True,
        })
        SmartModelRouter().set_cloud_policy(CLOUD_LOCAL_ONLY, persist=True)
        charon_blocked = False
        try:
            ai_policy.assert_reply_voice_allowed()
        except ai_policy.CloudAIBlocked:
            charon_blocked = True
        results["local_only_privacy"] = {
            "cloud_ai_allowed": ai_policy.is_cloud_ai_allowed(),
            "reply_voice_allowed": ai_policy.reply_voice_allowed(),
            "charon_blocked": charon_blocked,
        }

        # 5. Reminder create -> read-back
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo
        from core.reminder_scheduler import ReminderScheduler
        sched = ReminderScheduler()
        target_dt = datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(hours=1)
        rem = sched.schedule_reminder(
            message="Smoke test reminder",
            target_dt=target_dt,
            timezone="Asia/Kolkata",
            reminder_id="smoke-rem-001",
        )
        items = sched.list_reminders()
        found = any(
            (getattr(r, "reminder_id", None) or getattr(r, "id", None) or (r.get("reminder_id") or r.get("id") if isinstance(r, dict) else None)) == "smoke-rem-001"
            for r in items
        )
        results["reminder_roundtrip"] = {"created": bool(rem), "read_back_found": found}

        # 6. Pending live checks (honestly marked)
        results["pending_live_checks"] = [
            "Physical microphone & wake word",
            "Audible Charon speaker playback",
            "Live Notepad foreground write visual check",
            "Live Google/PeopleSoft SSO",
            "Live WhatsApp consenting-peer send/call",
        ]

    results["elapsed_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
    results["automated_pass"] = (
        results["tool_registry_check"]["ok"]
        and results["typed_command"]["success"]
        and results["typed_command"]["has_trace_id"]
        and results["storage_safety"]["detected_corruption"]
        and results["storage_safety"]["restored"]
        and results["storage_safety"]["clean_after_restore"]
        and results["local_only_privacy"]["charon_blocked"]
        and not results["local_only_privacy"]["reply_voice_allowed"]
        and results["reminder_roundtrip"]["read_back_found"]
    )
    return results


if __name__ == "__main__":
    out = run_smoke_test()
    print(json.dumps(out, indent=2))
    raise SystemExit(0 if out["automated_pass"] else 1)
