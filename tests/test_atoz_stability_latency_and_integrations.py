"""Focused regression & bounded soak tests for JARVIS A-to-Z stability, latency & integration hardening."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


def test_fast_intent_routes_reminders_and_scheduled_whatsapp_fast(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    from core.command_pipeline import process_user_command
    from core.tool_registry import ToolResult

    # First call initializes lazy registry; steady-state calls must be fast and deterministic
    _ = process_user_command("list reminders", source="test")
    t0 = time.perf_counter()
    res_rem = process_user_command("list reminders", source="test")
    rem_ms = (time.perf_counter() - t0) * 1000.0
    assert res_rem["success"] is True
    assert res_rem["execution_metrics"]["llm"] == 0
    assert rem_ms < 100.0

    with patch("core.tool_registry.default_tool_registry.execute_tool", return_value=ToolResult(
        tool="whatsapp",
        success=True,
        message="0 scheduled WhatsApp job(s).",
        data={"action": "list_scheduled", "jobs": [], "count": 0},
        verification={"verified": True},
    )) as mock_exec:
        t1 = time.perf_counter()
        res_wa = process_user_command("list scheduled whatsapp messages", source="test")
        wa_ms = (time.perf_counter() - t1) * 1000.0
        assert res_wa["success"] is True
        assert res_wa.get("status") != "SCHEDULE_DETAILS_REQUIRED"
        assert res_wa["execution_metrics"]["llm"] == 0
        assert wa_ms < 100.0
        mock_exec.assert_called_once()
        assert mock_exec.call_args[0][1].get("action") == "list_scheduled"


def test_command_pipeline_unbound_haan_disambiguation_and_tool_pruning():
    from core import command_pipeline as cp
    from core.tool_registry import ToolResult

    with cp._CONTEXT_LOCK:
        orig_last = cp._CONVERSATION_CONTEXT.get("last_app")
        orig_disamb = cp._CONVERSATION_CONTEXT.get("pending_disambiguation")
        cp._CONVERSATION_CONTEXT["last_app"] = "chrome"
        cp._CONVERSATION_CONTEXT["pending_disambiguation"] = None
    try:
        res_yes = cp.process_user_command("haan", source="test")
        assert res_yes.get("action") == "unbound_affirmation"
        assert res_yes.get("status") == "NO_OP"

        with cp._CONTEXT_LOCK:
            cp._CONVERSATION_CONTEXT["pending_disambiguation"] = {"app": "spotify"}
        with patch.object(
            cp.default_tool_registry,
            "execute_tool",
            return_value=ToolResult(
                tool="open_app",
                success=False,
                message="Spotify failed to launch",
                verification={"verified": False},
            ),
        ):
            res_disamb = cp.process_user_command("desktop app", source="test")
            assert res_disamb["success"] is False
            assert res_disamb["verified"] is False
            assert res_disamb["status"] == "LAUNCH_FAILED"
    finally:
        with cp._CONTEXT_LOCK:
            cp._CONVERSATION_CONTEXT["last_app"] = orig_last
            cp._CONVERSATION_CONTEXT["pending_disambiguation"] = orig_disamb

    all_tools = [f"t_{i}" for i in range(25)] + [
        "open_app", "windows_system_controller", "system_info",
        "web_search", "file_controller", "reminder",
    ]
    pruned = cp._select_candidate_tools("check cpu usage and battery", "OTHER", all_tools, limit=7)
    assert "system_info" in pruned
    assert len(pruned) <= 7

    from core.ollama_provider import DEFAULT_KEEP_ALIVE
    assert DEFAULT_KEEP_ALIVE == os.environ.get("OLLAMA_KEEP_ALIVE", "2h")


def test_runtime_supervisor_diagnostics_and_nonblocking_ollama_health():
    from core.runtime_supervisor import RuntimeSupervisor
    from core.diagnostics import SelfDiagnostics
    from core.ollama_health_manager import OllamaHealthManager

    sup = RuntimeSupervisor()
    with patch("core.register_tools.default_tool_registry.list_tools", return_value=[f"t{i}" for i in range(31)]):
        assert sup._recovery_hooks["AUTOMATION"]() is True
    with patch("core.register_tools.default_tool_registry.list_tools", return_value=["t0"]):
        assert sup._recovery_hooks["AUTOMATION"]() is False

    sup.record_success("OLLAMA", "Running")
    sup.record_success("VOICE OUTPUT", "Charon ready")
    sup.record_success("AUTOMATION", "31 tools active")

    diag = SelfDiagnostics()
    diag.supervisor = sup
    summary = diag.get_diagnostics_summary()
    assert summary["ollama_state"] == "HEALTHY"
    assert summary["tts_state"] == "HEALTHY"
    assert summary["automation_state"] == "HEALTHY"

    with patch("core.ollama_health_manager.check_ollama_health", return_value={"ready": True, "models": ["llama3.1:8b"]}) as chk:
        t0 = time.perf_counter()
        mgr = OllamaHealthManager(poll_interval_sec=60.0, run_initial_sync=False, enable_polling=True)
        init_ms = (time.perf_counter() - t0) * 1000.0
        try:
            assert init_ms < 250.0
            deadline = time.monotonic() + 2.0
            while not chk.called and time.monotonic() < deadline:
                time.sleep(0.02)
            assert chk.called
        finally:
            mgr.stop()


def test_code_helper_inline_execution_and_cleanup(monkeypatch):
    import subprocess
    from actions.code_helper import _run_action

    # The isolated runner prohibits all child interpreters. Direct pytest
    # still exercises the real Python process for both exit codes.
    scripts = []
    if os.environ.get("PHASE1_GIT_LINEAGE"):
        def run_fixture(argv, **kwargs):
            assert argv[0] == sys.executable and kwargs["timeout"] == 5
            assert kwargs["capture_output"] and kwargs["text"]
            script = Path(argv[1])
            scripts.append(script)
            source = script.read_text(encoding="utf-8")
            if source == "print('JARVIS_INLINE_OK')":
                return subprocess.CompletedProcess(argv, 0, "JARVIS_INLINE_OK", "")
            assert source == "import sys; sys.stderr.write('ERR_INLINE'); sys.exit(2)"
            return subprocess.CompletedProcess(argv, 2, "", "ERR_INLINE")
        monkeypatch.setattr(subprocess, "run", run_fixture)

    res = _run_action("", "", 5, None, code="print('JARVIS_INLINE_OK')", language="python")
    assert "JARVIS_INLINE_OK" in res

    with pytest.raises(RuntimeError) as exc_info:
        _run_action("", "", 5, None, code="import sys; sys.stderr.write('ERR_INLINE'); sys.exit(2)", language="python")
    assert "ERR_INLINE" in str(exc_info.value)
    if os.environ.get("PHASE1_GIT_LINEAGE"):
        assert len(scripts) == 2 and all(not p.exists() for p in scripts)


def test_college_google_retry_401_and_calendar_engine(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    from agent.awareness.college_google import GoogleCollegeAccount, CollegeError
    from core.calendar_engine import CalendarEngine

    client = GoogleCollegeAccount()
    monkeypatch.setattr(client, "access_token", lambda email: "tok_1")
    inv_calls = []
    monkeypatch.setattr(client, "_invalidate_cached_access_token", lambda email: inv_calls.append(email))

    r401 = MagicMock(status_code=401, text="Unauthorized", headers={}, content=b"")
    r200 = MagicMock(status_code=200, text="{}", headers={}, content=b'{"ok": true}')
    r200.json.return_value = {"ok": True}
    with patch.object(client.http, "request", side_effect=[r401, r200]) as req_mock:
        out = client.api("GET", "/calendar/v3/calendars/primary/events", "student@snu.edu.in")
        assert out == {"ok": True}
        assert inv_calls == ["student@snu.edu.in"]
        assert req_mock.call_count == 2

    r403 = MagicMock(status_code=403, text="quotaExceeded rateLimitExceeded", headers={}, content=b"{}")
    r403.json.return_value = {"error": {"errors": [{"reason": "rateLimitExceeded"}]}}
    with patch.object(client.http, "request", return_value=r403):
        with pytest.raises(CollegeError) as ei:
            client.api("GET", "/gmail/v1/users/me/messages", "student@snu.edu.in")
        assert str(ei.value) == "RATE_LIMITED"

    eng = CalendarEngine(storage_path=tmp_path / "calendar.json")
    eng.add_local_event(
        title="Monthly Lab Review",
        start_iso="2026-12-01T10:00:00+05:30",
        end_iso="2026-12-01T11:00:00+05:30",
        recurrence="monthly",
    )
    items = eng.list_agenda(view="month", anchor_date="2026-12-01")
    assert any(x["title"] == "Monthly Lab Review" for x in items)

    cal_acc = MagicMock()
    cal_acc.authorization_status.return_value = "AUTHORIZATION_SAVED"
    cal_acc.api.return_value = {
        "items": [{"id": "p1", "summary": "Personal TZ Event", "start": {"dateTime": "2026-12-20T09:30:00+05:30"}, "end": {"dateTime": "2026-12-20T10:30:00+05:30"}}]
    }
    fake_google = MagicMock()
    fake_google.is_paused.return_value = False
    fake_google._personal_account.return_value = ("testuser@gmail.com", cal_acc)
    fake_ci = MagicMock()
    fake_ci.config.return_value = {"email": "ya123@snu.edu.in"}
    fake_ci.fetch_calendar_events.return_value = {
        "status": "READ_VERIFIED",
        "events": [],
        "all_events": [{"id": "c1", "summary": "Synced College Event", "start_local": "2026-12-21T09:30:00+05:30", "end_local": "2026-12-21T10:30:00+05:30"}],
    }
    with patch("core.connectors.default_connector_registry.get", return_value=fake_google), patch(
        "actions.college_intelligence.get_college_intelligence", return_value=fake_ci
    ):
        rep = eng.sync_google_calendars(account_filter="all", days_ahead=30)
        assert rep["synced"] >= 2
        loaded = list(eng._load().values())
        p_evt = next((e for e in loaded if e.title == "Personal TZ Event"), None)
        assert p_evt is not None and "+05:30" in p_evt.start_iso
        assert any(e.title == "Synced College Event" for e in loaded)


def test_windows_operator_services_restart_and_honest_failure(tmp_path):
    from actions import windows_services, windows_system_controller
    from core.storage_review import inventory

    calls = []

    def _fake_run(cmd, *args, **kwargs):
        calls.append(cmd)
        proc = MagicMock(returncode=0, stderr="")
        if len(cmd) >= 2 and cmd[1] == "query":
            proc.stdout = "STATE : 1  STOPPED" if any(len(c) >= 2 and c[1] == "stop" for c in calls) else "STATE : 4  RUNNING"
        else:
            proc.stdout = "SUCCESS"
        return proc

    with patch("actions.windows_services.subprocess.run", side_effect=_fake_run), patch(
        "core.operator_actions.allowed", return_value=True
    ):
        res = windows_services.restart_service("Spooler")
        assert not any(len(c) >= 2 and c[1] == "restart" for c in calls)
        assert any(len(c) >= 2 and c[1] == "stop" for c in calls)
        assert any(len(c) >= 2 and c[1] == "start" for c in calls)
        assert res["action"] == "restart_service"

    fail_res = windows_system_controller.windows_system_controller({"capability": "nonexistent_cap"})
    assert fail_res["success"] is False
    assert fail_res.get("verification") != "PASS"

    prof = tmp_path / "jarvis_prof"
    (prof / "Synced Notes").mkdir(parents=True)
    (prof / "Synced Notes" / "lecture.txt").write_text("hello", encoding="utf-8")
    inv = inventory(paths={"Synced Notes": prof / "Synced Notes"})
    assert inv.get("count", 0) >= 1 and inv.get("totals", {}).get("Synced Notes", 0) == 5


def test_whatsapp_desktop_check_status_and_send_file_dom_delta(tmp_path):
    from actions.whatsapp import whatsapp
    from actions.windows_whatsapp_desktop_executor import (
        windows_whatsapp_desktop_executor,
        set_whatsapp_user_action_requested,
    )

    with patch(
        "actions.windows_whatsapp_desktop_executor.is_whatsapp_installed_or_running",
        return_value=(False, False, None),
    ), patch("actions.whatsapp_desktop_dom.desktop_connection_ready", return_value=False):
        st = whatsapp(action="check_status")
        assert st["success"] is False
        assert st["verified"] is False

    with patch(
        "actions.windows_whatsapp_desktop_executor.is_whatsapp_installed_or_running",
        return_value=(True, True, "WhatsApp.exe"),
    ), patch("actions.whatsapp_desktop_dom.desktop_connection_ready", return_value=False):
        st_ok = whatsapp(action="check_status")
        assert st_ok["success"] is True
        assert st_ok["verified"] is True
        assert "WhatsApp.exe" in st_ok["desktop_detail"]

    dummy_file = tmp_path / "note.txt"
    dummy_file.write_text("hi", encoding="utf-8")
    def offline(coro, *, timeout):
        # This mock owns the unstarted coroutine and must release it on rejection.
        coro.close()
        raise RuntimeError("CDP offline")

    set_whatsapp_user_action_requested(True)
    with patch("actions.whatsapp_desktop_dom.desktop_connection_ready", return_value=True), patch.object(
        windows_whatsapp_desktop_executor, "focus_installed_whatsapp_desktop", return_value=(True, "Focused")
    ), patch(
        "actions.browser_automation.browser_automation_engine.run", side_effect=offline
    ):
        send_res = windows_whatsapp_desktop_executor.execute_send_file("TestUser", str(dummy_file), force_send=True)
        assert send_res["verified"] is False
        assert send_res["success"] is False


def test_workspace_ui_diagnostics_card_and_bounded_soak(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    from PyQt6.QtWidgets import QApplication
    from workspace_ui import WorkspaceWindow

    app = QApplication.instance() or QApplication([])
    created_windows = []
    for _ in range(3):
        win = WorkspaceWindow()
        created_windows.append(win)
        win.switch_section(13)
        win._refresh_diagnostics_ui()
        txt = win.diag_summary_lbl.text()
        assert "Overall:" in txt
        assert "Tools: 31" in txt
        assert "token" not in txt.lower()
        win._reset_circuit_breakers_ui()
        win._prepare_app_shutdown()
        win.close()
        win.deleteLater()
        app.processEvents()
    assert len(created_windows) == 3


def test_local_voice_shutdown_sets_loop_and_exits():
    import asyncio
    import main as jarvis_main

    dummy_ui = MagicMock()
    dummy_ui.muted = False
    dummy_ui.write_log = MagicMock()
    dummy_ui.set_state = MagicMock()
    with patch("core.tts_engine.get_tts_engine", return_value=MagicMock()), patch(
        "main.JarvisLive._init_audio", return_value=None
    ) if hasattr(jarvis_main.JarvisLive, "_init_audio") else patch("sounddevice.query_devices", return_value=[]):
        jl = jarvis_main.JarvisLive(dummy_ui)

    async def _run_local_shutdown():
        jl._local_voice_active = True
        jl._loop = asyncio.get_running_loop()
        jl._shutdown_event.set()
        jl.out_queue = asyncio.Queue()
        await asyncio.wait_for(jl._local_stt_loop(), timeout=1.5)

        jl._shutdown_event.clear()
        with patch("core.local_stt.get_local_stt", return_value=MagicMock()):
            async def _stop_after():
                await asyncio.sleep(0.08)
                jl._shutdown_event.set()

            await asyncio.gather(
                asyncio.wait_for(jl._local_stt_loop(), timeout=1.5),
                _stop_after(),
            )

    asyncio.run(_run_local_shutdown())
    assert jl._is_shutting_down() is True
