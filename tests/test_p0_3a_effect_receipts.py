"""P0-3.a tests: independent effect receipts and state-changing tool read-back."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest


def test_task_planner_receipt_distinguishes_verified_success_and_failure(tmp_path):
    from agent.task_planner import ActionType, ExecutionPlan, PlanStep, TaskPlanner

    planner = TaskPlanner()
    out_file = tmp_path / "note.txt"
    plan = ExecutionPlan(
        plan_id="p_ok",
        goal="write verified file",
        steps=[
            PlanStep(
                step_number=1,
                action_type=ActionType.SAFE_WRITE_FILE.value,
                description="Write note.txt",
                parameters={"path": str(out_file), "content": "line1\nline2"},
            )
        ],
    )
    executed = planner.execute_plan(plan, auto_confirm_medium=True)
    assert executed.status == "COMPLETED"
    assert executed.effect_receipt["status"] == "VERIFIED_SUCCESS"
    assert executed.effect_receipt["verified"] is True
    assert out_file.read_text(encoding="utf-8") == "line1\nline2"


def test_task_planner_notepad_write_does_not_check_desktop_notes(tmp_path, monkeypatch):
    from agent.task_planner import ActionType, ExecutionPlan, PlanStep, TaskPlanner

    planner = TaskPlanner()
    plan = ExecutionPlan(
        plan_id="p_np",
        goal="write in notepad",
        steps=[
            PlanStep(
                step_number=1,
                action_type=ActionType.SAFE_WRITE_FILE.value,
                description="Write into Notepad",
                parameters={"target_app": "notepad", "path": "notepad_document", "content": "Hello Boss"},
            )
        ],
    )
    with patch(
        "actions.windows_window_controller.write_text_in_notepad",
        return_value={"success": False, "verified": False, "message": "Notepad window did not accept text"},
    ):
        executed = planner.execute_plan(plan, auto_confirm_medium=True)
    assert executed.status == "FAILED"
    assert executed.effect_receipt["status"] == "VERIFIED_FAILURE"
    assert executed.effect_receipt["verified"] is False


def test_task_planner_reminder_requires_disk_readback(tmp_path, monkeypatch):
    from agent.task_planner import ActionType, ExecutionPlan, PlanStep, TaskPlanner

    fake_store = tmp_path / "reminders.json"
    fake_store.write_text('{"reminders": []}', encoding="utf-8")
    fake_sched = SimpleNamespace(_reminders_path=fake_store)

    planner = TaskPlanner()
    plan = ExecutionPlan(
        plan_id="p_rem",
        goal="set reminder",
        steps=[
            PlanStep(
                step_number=1,
                action_type=ActionType.SET_REMINDER.value,
                description="Schedule reminder",
                parameters={"query": "remind me tomorrow at 9am"},
            )
        ],
    )
    with patch(
        "actions.reminder.reminder",
        return_value={"success": True, "verified": True, "reminder_id": "rem_missing123", "message": "Reminder set"},
    ), patch("core.reminder_scheduler.get_reminder_scheduler", return_value=fake_sched):
        executed = planner.execute_plan(plan, auto_confirm_medium=True)

    assert executed.status == "FAILED"
    assert executed.effect_receipt["status"] == "VERIFIED_FAILURE"
    assert executed.effect_receipt["verified"] is False
    assert "not found on disk read-back" in executed.error


def test_command_pipeline_complex_planner_uses_effect_receipt(monkeypatch):
    from agent.task_planner import ExecutionPlan
    import core.command_pipeline as cp

    tampered = ExecutionPlan(
        plan_id="p_tampered",
        goal="tampered",
        steps=[],
        status="COMPLETED",
        summary="Claimed done",
        effect_receipt={"status": "VERIFIED_FAILURE", "verified": False, "steps": []},
    )
    monkeypatch.setattr(
        cp,
        "classify_intent",
        lambda *a, **kw: {"intent": "COMPLEX_PLANNER", "query": "do X"},
    )
    with patch("agent.task_planner.default_task_planner.create_plan", return_value=tampered), patch(
        "agent.task_planner.default_task_planner.execute_plan", return_value=tampered
    ):
        res = cp.process_user_command("open notepad and write hi")
    assert res["verified"] is False
    assert res["success"] is False
    assert res["effect_receipt"]["status"] == "VERIFIED_FAILURE"


def test_file_controller_and_script_and_profile_readback(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_ALLOWED_PATHS", str(tmp_path))
    from actions.file_controller import copy_file, create_file, delete_file, move_file, rename_file, write_file
    from actions.script_executor import create_script
    from memory.personal_profile import PersonalProfile

    f1 = tmp_path / "a.txt"
    assert create_file(str(f1), "alpha").startswith("File created:")
    assert f1.read_text(encoding="utf-8") == "alpha"
    assert write_file(str(f1), "beta").startswith("Written to:")
    assert f1.read_text(encoding="utf-8") == "beta"
    f2 = tmp_path / "b.txt"
    assert copy_file(str(f1), str(f2)).startswith("Copied:")
    assert f2.read_text(encoding="utf-8") == "beta"
    assert rename_file(str(f2), "c.txt").startswith("Renamed:")
    f3 = tmp_path / "c.txt"
    assert f3.exists() and not f2.exists()
    sub = tmp_path / "sub"
    sub.mkdir()
    assert move_file(str(f3), str(sub)).startswith("Moved:")
    assert (sub / "c.txt").exists() and not f3.exists()

    s_res = create_script("print('ok')\n", "py", filename="hello", target_dir=str(tmp_path))
    assert s_res["success"] and s_res["verified"]

    prof = PersonalProfile(path=tmp_path / "profile.json")
    assert prof.set_field("city", "Noida")["success"] is True
    assert PersonalProfile(path=tmp_path / "profile.json").get_field("city") == "Noida"

    with patch("actions.file_controller.send2trash.send2trash"):
        del_msg = delete_file(str(f1))
    assert "still exists on disk" in del_msg


def test_mic_control_system_mic_reports_failure_honestly(monkeypatch):
    from actions.mic_control import handle_mic_command

    with patch("actions.mic_control.platform.system", return_value="Windows"), patch(
        "actions.mic_control.subprocess.run", side_effect=OSError("powershell failed")
    ):
        res = handle_mic_command("system mic mute")
    assert res["success"] is False
    assert res["verified"] is False
    assert res["status"] == "SYSTEM_MIC_ERROR"
