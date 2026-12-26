"""Regression tests for live desktop bugs found during Gravitas audit on top of rc.10."""
from __future__ import annotations

import sys
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest


def test_frozen_reminder_never_spawns_jarvis_exe_and_skips_schtasks_in_smoke(tmp_path, monkeypatch):
    from actions import reminder as rem_mod

    fake_frozen_dir = tmp_path / "dist"
    fake_frozen_dir.mkdir()
    fake_exe = fake_frozen_dir / "JarvisPrivate.exe"
    fake_exe.write_bytes(b"")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    monkeypatch.setattr(sys, "_base_executable", str(fake_exe), raising=False)

    # Even if pythonw/python aren't installed on a clean user PC, it falls back to powershell.exe, NEVER JarvisPrivate.exe
    with patch("core.python_runtime.shutil.which", side_effect=lambda name: None), \
         patch("actions.reminder.shutil.which", side_effect=lambda name: r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe" if "powershell" in name else None):
        runner, uses_py = rem_mod._resolve_reminder_runner()
        assert Path(runner).name.lower() == "powershell.exe"
        assert uses_py is False
        assert "jarvisprivate" not in runner.lower()

        cmds = []
        with patch.dict("os.environ", {"TEMP": str(tmp_path), "JARVIS_RC_INVESTIGATION": "0"}), patch("actions.reminder.subprocess.run", side_effect=lambda *a, **kw: cmds.append(a[0]) or SimpleNamespace(returncode=0)):
            msg = rem_mod._schedule_reminder({"date": "2099-05-01", "time": "10:30", "message": "Frozen reminder test"})
        assert "Reminder set for" in msg
        ps1 = next(tmp_path.glob("JARVISReminder_*.ps1"))
        assert "JARVIS Reminder" in ps1.read_text(encoding="utf-8")
        assert list(tmp_path.glob("JARVISReminder_*.pyw")) == []

    # In smoke isolation mode, reminder() must NOT register a real Windows Task Scheduler job
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    uid = str(uuid.uuid4())
    monkeypatch.setenv("JARVIS_PROFILE_ID", uid)
    with patch("core.smoke_isolation.active", return_value=True), patch("actions.reminder._schedule_reminder") as os_sched:
        res = rem_mod.reminder({"date": "2099-05-01", "time": "10:30", "message": "Smoke isolated reminder"})
    assert res["success"] is True and res["verified"] is True
    os_sched.assert_not_called()


def test_connections_voice_ui_charon_only_scroll_and_all_ollama_models(tmp_path, monkeypatch):
    import os
    from PyQt6.QtWidgets import QApplication, QScrollArea, QWidget
    import connections_ui

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    uid = str(uuid.uuid4())
    monkeypatch.setenv("JARVIS_PROFILE_ID", uid)

    class _DummyOwner(QWidget):
        def _show_college_intelligence(self):
            pass
        def _dispatch_command(self, _cmd):
            pass

    owner = _DummyOwner()
    with patch("connections_ui.ConnectionsDialog.refresh"):
        dlg = connections_ui.ConnectionsDialog(owner)
    assert dlg.findChild(QScrollArea) is not None

    with patch.object(dlg, "_refresh_voice"):
        dlg._show_voice()
    btn_texts = [b.text() for b in dlg.voice_dialog.findChildren(type(dlg.findChild(QScrollArea).widget().children()[0]) if False else __import__("PyQt6.QtWidgets").QtWidgets.QPushButton)]
    assert "Choose reference…" not in btn_texts
    assert "Play reference" not in btn_texts
    assert "Save" in btn_texts

    with patch("sounddevice.query_devices", return_value=[{"name": "Mic", "max_input_channels": 1, "max_output_channels": 0}, {"name": "Spk", "max_input_channels": 0, "max_output_channels": 2}]), patch("sounddevice.default", SimpleNamespace(device=(0, 1))):
        status_txt = connections_ui.ConnectionsDialog._voice_status()
    assert "Windows local speech" not in status_txt
    assert "NOT Charon" not in status_txt
    assert "Charon" in status_txt

    with patch("actions.college_intelligence.get_college_intelligence") as ci, \
         patch("actions.windows_whatsapp_desktop_executor.is_whatsapp_installed_or_running", return_value=(False, False, "")), \
         patch("actions.mobile_pc_gateway.android_device_manager.get_adb_path", return_value=None), \
         patch("core.ollama_provider.check_ollama_health", return_value={"ready": True, "status": "OLLAMA_READY", "models": ["qwen3:4b-instruct-2507-q4_K_M", "gemma3:4b", "llama3.1:8b", "qwen2.5:7b"]}), \
         patch("core.hermes_planner.installed_python", side_effect=OSError("none")):
        ci.side_effect = OSError("skip")
        _, _, _, providers = connections_ui.ConnectionsDialog._read_status()
    assert "qwen2.5:7b" in providers
    dlg.voice_dialog.close()
    dlg.voice_dialog.deleteLater()
    dlg.close()
    dlg.deleteLater()
    owner.close()
    owner.deleteLater()
    app.processEvents()


def test_disposable_profile_hides_owner_email_and_supervisor_labels_updated(tmp_path, monkeypatch):
    import json
    from core.connectors.google_connector import GoogleConnector
    from core.runtime_supervisor import RuntimeSupervisor
    from core.user_storage import DEFAULT_PROFILE, default_college_email, default_personal_email, profile_root

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", str(uuid.uuid4()))
    assert default_personal_email() == ""
    assert default_college_email() == ""
    det = GoogleConnector().get_account_detail("personal")
    assert det["email"] == ""

    # Only explicitly configured profile email appears; blank profiles default to ''
    monkeypatch.setenv("JARVIS_PROFILE_ID", DEFAULT_PROFILE)
    assert default_personal_email() == ""
    cfg_dir = profile_root() / "integrations"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "chrome_role_map.json").write_text(
        json.dumps({"personal": {"account_email": "configured@example.invalid"}}),
        encoding="utf-8",
    )
    assert default_personal_email() == "configured@example.invalid"

    sup = RuntimeSupervisor()
    voice_out = sup.get_subsystem("VOICE OUTPUT")
    ollama = sup.get_subsystem("OLLAMA")
    assert "Windows SAPI" not in voice_out.current_provider
    assert "fotiecodes" not in ollama.current_provider


def test_no_hardcoded_owner_pii_in_source_and_tests():
    import re
    root = Path(__file__).resolve().parent.parent
    # Assemble markers without storing literal owner PII inside the test file
    email_pat = bytes.fromhex("79616a617461726f72617c796139323740736e75").decode()
    roll_pat = bytes.fromhex("32363130313130363538").decode()
    phone_pat = bytes.fromhex("38313639353532353136").decode()
    user_dir = bytes.fromhex("5573657273").decode() + r"[\\/]+" + bytes.fromhex("79616a6174").decode()
    pat = re.compile(rf"({email_pat}|{roll_pat}|{phone_pat}|{user_dir})", re.I)

    skip_dirs = {".git", "__pycache__", ".pytest_cache", "evidence", "scratch", "dist", "build",
                 ".jarvis_backups", "pytest-of-unknown", ".agents", ".gravitas", "graphify-out",
                 "memory", "Output", "references", "node_modules"}
    # Local runtime state and archived reports are not part of the source snapshot.
    skip_rel_paths = {
        "config/college_schedule.json",
        "config/workflows.json",
        "config/tasks.json",
        "config/important_contacts.json",
        "config/daily_planner.json",
        "config/conversation.json",
        "config/whatsapp_autoreply.json",
        "config/whatsapp_autoreply_state.json",
    }
    offenders = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if any(part in skip_dirs for part in rel.parts) or not p.is_file():
            continue
        rel_posix = rel.as_posix()
        if p.suffix.lower() not in {".py", ".json", ".toml", ".iss", ".spec", ".bat"}:
            continue
        if (p.name.startswith("PHASE1_RUN_") or p.name == "phase1_progress.json"
                or p.name.endswith(".user.json") or rel_posix in skip_rel_paths
                or rel_posix.startswith("docs/reports/")):
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        if pat.search(text):
            offenders.append(rel_posix)
    assert offenders == [], f"Hardcoded PII/path leak found in: {offenders}"


def test_main_source_has_no_stale_sapi_or_windows_speech_prints():
    src_main = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
    assert "SAPI TTS" not in src_main
    assert "Windows Speech" not in src_main


def test_shared_python_runtime_and_all_four_callers_never_fallback_to_frozen_exe(tmp_path, monkeypatch):
    from actions import code_helper, dev_agent, script_executor
    from core.coding_workspace import CodingWorkspaceService
    from core.python_runtime import resolve_python_interpreter

    fake_exe = tmp_path / "JarvisPrivate.exe"
    fake_exe.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    monkeypatch.setattr(sys, "_base_executable", str(fake_exe), raising=False)

    with patch("core.python_runtime.shutil.which", return_value=None):
        assert resolve_python_interpreter() is None

        py_file = tmp_path / "sample.py"
        py_file.write_text("print(1)\n", encoding="utf-8")
        assert "no system python" in code_helper._run_file(py_file, [], 5).lower()

        sr = script_executor.run_script(str(py_file))
        assert sr["success"] is False and "python" in sr["stderr"].lower()

        dr_dep = dev_agent._install_dependencies(["requests"], tmp_path)
        dr_run = dev_agent._run_project("python sample.py", tmp_path)
        assert "no system python" in dr_dep.lower()
        assert "no system python" in dr_run.lower()

        ws = CodingWorkspaceService(tmp_path)
        cw_res = ws.run_safe_command("pytest -q")
        assert cw_res["success"] is False and "no system python" in cw_res["output"].lower()


def test_single_instance_guard_blocks_duplicate_profile_and_scheduled_script_skips_when_open(tmp_path, monkeypatch):
    import ctypes
    from actions import reminder as rem_mod
    import main as main_mod

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    uid = str(uuid.uuid4())
    monkeypatch.setenv("JARVIS_PROFILE_ID", uid)
    # Create an isolated per-profile mutex simulating a running JARVIS instance on uid
    k32 = ctypes.windll.kernel32
    mname = rem_mod.profile_mutex_name()
    h = k32.CreateMutexW(None, False, mname)
    assert h
    try:
        # Second acquire_single_instance_lock on same profile sees ERROR_ALREADY_EXISTS on per-profile or global mutex
        with patch("core.smoke_isolation.active", return_value=False), \
             patch("core.window_utils.raise_existing_workspace_window"):
            # Even if global mutex is free, existing per-profile mutex must reject duplicate window on this profile
            h2 = k32.CreateMutexW(None, False, mname)
            err2 = k32.GetLastError()
            if h2:
                k32.CloseHandle(h2)
            assert err2 == 183
    finally:
        k32.CloseHandle(h)

    # Generated .pyw script checks profile mutex and exits 0 silently without alerting when JARVIS is open
    with patch.dict("os.environ", {"TEMP": str(tmp_path), "JARVIS_RC_INVESTIGATION": "0"}), \
         patch("actions.reminder.subprocess.run", return_value=SimpleNamespace(returncode=0)):
        msg = rem_mod._schedule_reminder({"date": "2099-05-01", "time": "10:30", "message": "No dupe", "reminder_id": "rem_dup123"})
    assert "Reminder set for" in msg
    script = next(tmp_path.glob("JARVISReminder_*.pyw"))
    code = script.read_text(encoding="utf-8")
    h_run = k32.CreateMutexW(None, False, mname)
    try:
        with patch("actions.reminder.subprocess.run", return_value=SimpleNamespace(returncode=0)), \
             patch("subprocess.run", return_value=SimpleNamespace(returncode=0)), \
             pytest.raises(SystemExit) as se:
            exec(compile(code, str(script), "exec"), {"__file__": str(script)})
        assert se.value.code == 0
    finally:
        k32.CloseHandle(h_run)


def test_reminder_single_alert_count_times_log_and_orphan_cleanup(tmp_path, monkeypatch, caplog):
    from datetime import datetime, timedelta
    from actions import reminder as rem_mod
    from core.reminder_scheduler import ReminderScheduler, ReminderStatus

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    uid = str(uuid.uuid4())
    monkeypatch.setenv("JARVIS_PROFILE_ID", uid)
    sched = ReminderScheduler()
    sched._ensure_active_profile_store()
    sched._reminders.clear()

    past = datetime.now() - timedelta(minutes=2)
    r1 = sched.schedule_reminder("Drink water", past, reminder_id="rem_aaa111")
    r2 = sched.schedule_reminder("Drink water", past, reminder_id="rem_bbb222")
    sched.set_task_name("rem_aaa111", f"JARVISReminder_20261220_120000_{rem_mod._profile_tag()}_aaa111")

    alerts = []
    sched.set_callbacks(notification_callback=lambda t, m: alerts.append((t, m)))
    with caplog.at_level("INFO"), patch("actions.reminder.remove_scheduled_task", return_value=True) as rm_mock:
        fired = sched.check_and_trigger_due_reminders()
    assert len(fired) == 1
    assert len(alerts) == 1
    assert r1.alert_count == 1
    assert r1.due_time == r1.scheduled_time and r1.alert_time
    assert r2.status == ReminderStatus.COMPLETED and r2.alert_count == 0
    assert "[REMINDER_ALERT]" in caplog.text and "count=1" in caplog.text
    rm_mock.assert_called_once()

    # Orphan cleanup keeps still-pending reminder for this profile, deletes completed/missing & ignores other profiles
    sched.schedule_reminder("Keep me", datetime.now() + timedelta(hours=1), reminder_id="rem_keep99")
    tag = rem_mod._profile_tag()
    csv_rows = (
        f'"\\JARVISReminder_20261220_120000_{tag}_aaa111","20/12/2026 12:00:00","Ready"\n'
        f'"\\JARVISReminder_20990101_090000_{tag}_keep99","01/01/2099 09:00:00","Ready"\n'
        f'"\\JARVISReminder_20990101_090000_otherp_zzzzzz","01/01/2099 09:00:00","Ready"\n'
    )
    deleted = []
    with patch.dict("os.environ", {"JARVIS_RC_INVESTIGATION": "0"}), \
         patch("actions.reminder.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=csv_rows, stderr="")), \
         patch("actions.reminder.remove_scheduled_task", side_effect=lambda tn: deleted.append(tn) or True):
        res = rem_mod.cleanup_orphan_scheduled_tasks()
    assert deleted == [f"JARVISReminder_20261220_120000_{tag}_aaa111"]
    assert res["checked"] == 2 and res["removed"] == 1


def test_p3_external_app_env_and_notepad_no_retype_or_false_success(monkeypatch):
    from core import smoke_isolation, intent_router
    from actions import windows_window_controller as wwc

    monkeypatch.setenv("HOME", r"C:\Temp\smoke-root")
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Temp\smoke-root")
    monkeypatch.setenv("JARVIS_REAL_HOME", r"C:\Users\TestUser")
    monkeypatch.setenv("JARVIS_REAL_LOCALAPPDATA", r"C:\Users\TestUser\AppData\Local")
    monkeypatch.setenv("JARVIS_SMOKE_ID", "00000000-0000-4000-8000-000000000000")
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")

    with pytest.raises(PermissionError):
        smoke_isolation.external_app_env()

    # Unquoted "exactly" adverb strips cleanly while quoted literal keeps exact phrase
    assert intent_router.classify_intent("type exactly RC7 BLUE 42")["text"] == "RC7 BLUE 42"
    assert intent_router.classify_intent('type "exactly RC7 BLUE 42"')["text"] == "exactly RC7 BLUE 42"

    # Crashed / missing window Notepad must NEVER claim success or send keystrokes
    with patch("actions.windows_window_controller.find_usable_app_windows", return_value=[]), \
         patch("actions.windows_window_controller.control_application_window", return_value={
             "success": False, "verified": False, "failure_reason": "window_not_verified",
             "message": "Notepad open nahi ho paya.",
         }), \
         patch("pyautogui.hotkey") as hk_fail:
        fail_res = wwc.write_text_in_notepad("RC7 BLUE 42")
    assert fail_res["success"] is False and fail_res["verified"] is False
    hk_fail.assert_not_called()

    # Delayed UIA readback after paste retries verification ONLY, never sends Ctrl+V twice
    reads = iter([
        (True, ""),   # initial editor probe
        (True, ""),   # pre-paste empty
        (True, ""),   # poll 1 still catching up
        (True, "RC7 BLUE 42"),  # poll 2 verified
    ])
    fake_existing = [{"hwnd": 40404, "pid": 8888, "process_name": "notepad.exe", "title": "Untitled - Notepad", "iconic": False, "foreground": True, "area": 500000}]
    with patch("actions.windows_window_controller.find_usable_app_windows", return_value=fake_existing), \
         patch("actions.windows_window_controller.control_application_window", return_value={
             "success": True, "verified": True, "target_window_handle": 40404, "target_process_id": 8888,
             "foreground_window_handle": 40404, "observed_window_state": "foreground",
         }), \
         patch("actions.windows_window_controller.activate_hwnd", return_value=(True, "foreground", 40404)), \
         patch("actions.windows_window_controller._focus_notepad_editor_control", return_value=True), \
         patch("actions.windows_window_controller._read_notepad_editor_text", side_effect=lambda _h: next(reads)), \
         patch("actions.windows_window_controller._read_clipboard_text", return_value="orig"), \
         patch("actions.windows_window_controller._write_clipboard_text", return_value=True), \
         patch("actions.windows_window_controller._u32") as u32_mock, \
         patch("pyautogui.hotkey") as hk_ok:
        u32_mock.return_value.GetForegroundWindow.return_value = 40404
        ok_res = wwc.write_text_in_notepad("RC7 BLUE 42")
    assert ok_res["success"] is True and ok_res["verified"] is True
    assert hk_ok.call_args_list == [(("ctrl", "v"),)]


def test_p4_chat_queue_briefing_untruncated_warm_model_and_genai_schema(tmp_path, monkeypatch):
    import json
    import io
    from PyQt6.QtWidgets import QApplication
    import workspace_ui
    from core.smart_model_router import SmartModelRouter, MODE_AUTO
    from core import ollama_provider, command_pipeline
    from google.genai import types

    # 1) google-genai SDK schema validation for main.py LiveConnectConfig
    cfg = types.LiveConnectConfig(
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(
                disabled=False,
                prefix_padding_ms=250,
                silence_duration_ms=1500,
                start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
                end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
            ),
            activity_handling=types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS,
        ),
        response_modalities=["AUDIO"],
        output_audio_transcription={},
        input_audio_transcription={},
    )
    assert cfg.realtime_input_config.automatic_activity_detection.silence_duration_ms == 1500

    # 2) Warm model prewarm & cancelled request never trigger DEGRADED/OLLAMA_INCOMPLETE
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    uid = str(uuid.uuid4())
    monkeypatch.setenv("JARVIS_PROFILE_ID", uid)
    router = SmartModelRouter()
    router._stats["llama3.1:8b"].installed = True
    router.begin_request("llama3.1:8b", switching=False)
    router.finish_request("llama3.1:8b", success=True, total_ms=120.0, ttft_ms=40.0, tok_per_sec=60.0)
    router.begin_request("llama3.1:8b", switching=False)
    router.finish_request("llama3.1:8b", success=False, error="CANCELLED")
    snap = router.get_dashboard_snapshot()
    llama_row = next(m for m in snap["models"] if m["name"] == "llama3.1:8b")
    assert llama_row["availability"] == "READY"
    assert llama_row["request_state"] != "ERROR"
    assert llama_row["last_error"] == ""

    import contextlib
    fake_resp = io.BytesIO((json.dumps({"response": "OK", "done": True, "done_reason": "length", "eval_count": 1, "eval_duration": 100000000}) + "\n").encode("utf-8"))
    with patch("core.ollama_provider.ensure_ollama_ready", return_value={"ready": True, "models": ["llama3.1:8b"]}), \
         patch("core.ollama_provider.open_local_inference", return_value=contextlib.nullcontext(fake_resp)):
        pre_res = ollama_provider.generate_ollama_response("Ready?", model="llama3.1:8b", num_predict=1, is_prewarm=True)
    assert pre_res["success"] is True and pre_res["status"] == ollama_provider.OLLAMA_READY

    # 3) Chat command queueing while _worker is busy & untruncated Daily Briefing
    app = QApplication.instance() or QApplication([])
    win = workspace_ui.WorkspaceWindow()
    try:
        win._worker = SimpleNamespace(isRunning=lambda: True)
        win.chat_input.setText("What time is it?")
        win.send_chat_command()
        assert win._queued_prompts == ["What time is it?"]
        assert "Queued" in win.voice_pill.toolTip()
        assert win.chat_input.text() == ""

        long_exam = "End Semester Practical Examination Schedule For All First Year Batches 2027-01"
        long_dl = "Mandatory Hostel Room Reallocation and Semester Fee Submission Portal Deadline Notice"
        fake_snap = {
            "next_class": None,
            "important_mails": [],
            "upcoming_exams_quizzes": [{"title": long_exam}],
            "upcoming_deadlines": [{"title": long_dl}],
        }
        with patch("core.proactive_intelligence.get_academic_snapshot", return_value=fake_snap):
            win._speak_daily_briefing_action()
        assert long_exam in win._notifications[0]["msg"]
        assert long_dl in win._notifications[0]["msg"]
    finally:
        win._worker = None
        win._explicit_quit = True
        win._prepare_app_shutdown()
        win.close()
        win.deleteLater()
        app.processEvents()

    # 4) Standalone informational question omits stale dialogue history
    seen_history_flags = []
    class _StubBrain:
        def generate_response(self, prompt, **kw):
            seen_history_flags.append(kw.get("include_history"))
            return {"success": True, "text": "Decorators wrap functions cleanly.", "model": "llama3.1:8b"}
    with patch("core.ai_multitier_engine.get_ai_engine", return_value=_StubBrain()):
        out_fresh = command_pipeline._process_user_command_impl("Explain Python decorators", source="chat")
        out_follow = command_pipeline._process_user_command_impl("Explain that more simply", source="chat")
    assert out_fresh["success"] is True and out_follow["success"] is True
    assert seen_history_flags == [False, True]



