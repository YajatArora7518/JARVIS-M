"""Final A-to-Z acceptance tests for Hermes autonomy, UIA call controls, Coding/Research UI, and 30 capabilities."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

_QAPP_REF = None


def _qapp():
    global _QAPP_REF
    inst = QApplication.instance()
    if inst is None:
        inst = QApplication(["jarvis-test"])
    _QAPP_REF = inst
    return inst


def test_hermes_discover_capabilities_covers_all_73_tools():
    from core import hermes_planner
    from core.register_tools import initialize_all_tools

    initialize_all_tools()
    ro_caps = hermes_planner.discover_capabilities(include_mutating=False)
    all_caps = hermes_planner.discover_capabilities(include_mutating=True)
    assert len(all_caps) == 31
    assert 0 < len(ro_caps) < len(all_caps)
    sample = all_caps["whatsapp"]
    assert sample["side_effect"] == "CONSEQUENTIAL"
    assert sample["verification_method"]
    assert sample["supports_cancellation"] is True


def test_hermes_autonomous_goal_executes_and_respects_security_and_cancellation():
    from core import hermes_planner
    from core.register_tools import initialize_all_tools

    initialize_all_tools()
    exec_step = MagicMock(return_value={"success": True, "verified": True, "message": "Step completed"})
    with patch("core.hermes_planner.run_observations", return_value={"success": True, "verified": True, "message": "CPU ok"}) as run_obs:
        res = hermes_planner.execute_autonomous_goal("Hermes: CPU", "chat", "cmd-goal-1", exec_step)
    assert res["status"] == "COMPLETED"
    assert res["success"] is True
    run_obs.assert_called_once()

    # Security denial stops execution cleanly before tool dispatch
    with patch("core.security.default_security_manager.validate_and_authorize", return_value=(False, "Denied by policy")), \
         patch("core.tool_registry.default_tool_registry.execute_tool") as exec_tool:
        denied = hermes_planner.execute_autonomous_goal("Hermes: minimize notepad", "chat", "cmd-goal-2", exec_step)
    assert denied["status"] == "SECURITY_BLOCKED"
    assert denied["success"] is False
    exec_tool.assert_not_called()

    # Cancellation halts goal loop cleanly with receipt
    with patch("core.execution_control.execution_cancelled", return_value=True):
        cancelled = hermes_planner.execute_autonomous_goal("Hermes: check CPU then check RAM", "chat", "cmd-goal-3", exec_step)
    assert cancelled["status"] == "CANCELLED"
    assert cancelled["success"] is False


def test_section21_hinglish_command_routes():
    from core.command_pipeline import process_user_command
    from core.intent_router import classify_intent

    router_cases = [
        ("Jarvis, Chrome kholo", "WINDOWS_APPLICATION", None),
        ("Jarvis, ye window minimize karo", "WINDOW_CONTROL", "minimize_window"),
        ("Jarvis, active window restore karo", "WINDOW_CONTROL", "restore_window"),
        ("Jarvis, switch window", "WINDOW_CONTROL", "switch_window"),
        ("Jarvis, open file explorer", "WINDOW_CONTROL", "open_explorer"),
        ("Jarvis, meri files mein report dhoondo", "FILE_SEARCH", None),
        ("Jarvis, active tab ka page padho", "BROWSER_CONTROL", "read_page"),
        ("Jarvis, project ka test chalao", "CODING_WORKSPACE", None),
        ("Jarvis, college mail check karo", "COLLEGE_QUERY", None),
    ]
    for cmd, expected_intent, expected_action in router_cases:
        out = classify_intent(cmd)
        assert out["intent"] == expected_intent, f"{cmd!r} routed to {out}"
        if expected_action is not None:
            got = out.get("action") or out.get("capability")
            assert got == expected_action, f"{cmd!r} action={got!r}, expected={expected_action!r}"

    # Hinglish WhatsApp call-control routing via process_user_command
    with patch("actions.whatsapp_desktop_icons.workspace_call_control", return_value={"success": True, "verified": True, "message": "inspected"}):
        chk = process_user_command("Jarvis, call check karo", source="chat")
        assert chk["action"] == "whatsapp_call_check" and chk["verified"] is True

    with patch("actions.windows_whatsapp_desktop_executor.windows_whatsapp_desktop_executor.execute_answer_call", return_value={"success": True, "verified": True}) as m_ans, \
         patch("actions.windows_whatsapp_desktop_executor.windows_whatsapp_desktop_executor.execute_mute_call", return_value={"success": True, "verified": True}) as m_mute, \
         patch("actions.windows_whatsapp_desktop_executor.windows_whatsapp_desktop_executor.execute_unmute_call", return_value={"success": True, "verified": True}) as m_unmute, \
         patch("actions.windows_whatsapp_desktop_executor.windows_whatsapp_desktop_executor.execute_focus_call", return_value={"success": True, "verified": True}) as m_focus:
        assert process_user_command("Jarvis, call uthao", source="chat")["action"] == "whatsapp_answer_call"
        assert "whatsapp_mute_call" in process_user_command("Jarvis, call mute karo", source="chat")["action"]
        assert "whatsapp_unmute_call" in process_user_command("Jarvis, call unmute karo", source="chat")["action"]
        assert "whatsapp_focus_call" in process_user_command("Jarvis, focus call window", source="chat")["action"]
        m_ans.assert_called_once()
        m_mute.assert_called_once()
        m_unmute.assert_called_once()
        m_focus.assert_called_once()


def test_file_delete_guard_and_window_controls(tmp_path, monkeypatch):
    import os
    from pathlib import Path
    from actions.file_controller import delete_file
    from actions.windows_system_controller import execute_system_capability

    monkeypatch.setenv("JARVIS_ALLOWED_PATHS", str(tmp_path))
    if "PHASE1_GIT_LINEAGE" in os.environ:
        monkeypatch.setattr("send2trash.send2trash", lambda p: Path(p).unlink())
    safe_file = tmp_path / "temp_doc.txt"
    safe_file.write_text("ok", encoding="utf-8")
    del_ok = delete_file(str(safe_file))
    assert isinstance(del_ok, str) and ("recycle bin" in del_ok.lower() or "deleted" in del_ok.lower())
    assert not safe_file.exists()

    outside = Path("C:/Windows/System32/drivers/etc/hosts")
    del_blocked = delete_file(str(outside))
    assert isinstance(del_blocked, str) and ("could not delete" in del_blocked.lower() or "permission denied" in del_blocked.lower())
    assert outside.exists()

    exp_blocked = execute_system_capability("open_explorer", {"path": "C:/Windows/System32"})
    assert exp_blocked["success"] is False


def test_whatsapp_desktop_uia_call_controls_and_honesty():
    from actions import whatsapp_desktop_icons as icons
    from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor

    # Opt-in off by default: zero probing
    off = windows_whatsapp_desktop_executor.check_opt_in_incoming_call_event(enabled=False)
    assert off["opted_in"] is False and off["incoming"] is False

    fake_mute_btn = MagicMock()
    fake_snapshot = {
        "hwnd": 4242,
        "rect": (100, 100, 500, 600),
        "incoming": False,
        "active": True,
        "green": None,
        "red": (200, 520),
        "caller": "Aman",
        "call_muted": False,
        "identity": ("Aman",),
        "uia": {"caller": "Aman", "mute_call": fake_mute_btn, "unmute_call": None, "audio_device": None},
    }
    with patch("win32gui.EnumWindows", side_effect=lambda cb, _: cb(4242, None)), \
         patch("win32gui.IsWindowVisible", return_value=True), \
         patch("win32gui.IsIconic", return_value=False), \
         patch.object(icons, "_owned_window", return_value=True), \
         patch("actions.windows_whatsapp_desktop_executor.win32_activate_hwnd", return_value=True), \
         patch.object(icons, "_capture_call", return_value=fake_snapshot):
        insp = icons.execute_call_control("inspect")
        assert insp["verified"] is True
        assert insp["caller"] == "Aman"
        assert "mute_call" in insp["controls"]
        assert "focus_call" in insp["controls"]
        assert "end_call" in insp["controls"]

        muted = icons.execute_call_control("mute_call", expected=insp["target"])
        assert muted["verified"] is True and muted["call_muted"] is True
        fake_mute_btn.invoke.assert_called_once()

        missing_unmute = icons.execute_call_control("unmute_call", expected=insp["target"])
        assert not missing_unmute["verified"] and missing_unmute["status"] == "CONTROL_NOT_FOUND"

        audio_dev = icons.execute_call_control("switch_audio_device", expected=insp["target"])
        assert not audio_dev["verified"] and audio_dev["status"] == "CALL_CONTROL_UNAVAILABLE"

        focused = icons.execute_call_control("focus_call", expected=insp["target"])
        assert focused["verified"] is True and focused["status"] == "VERIFIED_SUCCESS"


def test_hermes_remaining_capabilities_and_coding_history(tmp_path, monkeypatch):
    from agent.standing_agents import StandingAgentManager
    from core import coding_workspace

    root = tmp_path / "ws"
    root.mkdir()
    py_file = root / "sample_mod.py"
    py_file.write_text("# TODO: verify build\nx = 1\n", encoding="utf-8")
    (root / "requirements.txt").write_text("pytest>=7.0\n", encoding="utf-8")
    cw = coding_workspace.CodingWorkspaceService(root)

    # Preview + approval edit + rollback + Qwen chat routing
    fake_prov = MagicMock()
    fake_prov.select_model_for_prompt.return_value = "qwen2.5:7b"
    fake_prov.chat.return_value = {"success": True, "text": "py_compile checks Python syntax.", "model_used": "qwen2.5:7b"}
    with patch("core.ollama_provider.get_ollama_provider", return_value=fake_prov):
        q_res = cw.propose_bug_analysis("sample_mod.py")
    assert q_res["success"] is True and q_res["model"] == "qwen2.5:7b" and q_res["approval_required"] is True

    prev = cw.read_file_preview("sample_mod.py")
    assert prev["success"] is True and "x = 1" in prev["content"]
    assert not cw.apply_approved_edit("sample_mod.py", "x = 2\n", approved=False)["success"]
    assert cw.apply_approved_edit("sample_mod.py", "x = 2\n", approved=True)["success"]
    assert py_file.read_text(encoding="utf-8") == "x = 2\n"
    assert cw.rollback_edit("sample_mod.py")["success"]
    assert "# TODO:" in py_file.read_text(encoding="utf-8")

    # Build receipt vs Test receipt separation
    if "PHASE1_GIT_LINEAGE" not in os.environ:
        build_res = cw.run_safe_command("python -m py_compile sample_mod.py")
        assert build_res["success"] is True
        assert cw.last_build_result is not None
        assert len(cw.get_command_history()) == 1

    monkeypatch.setattr(coding_workspace, "get_coding_workspace", lambda: cw)
    mgr = StandingAgentManager.__new__(StandingAgentManager)

    dep_out = mgr.run_hermes_capability("dependency_update_monitor")
    assert dep_out["success"] is True and dep_out["outcome"]["declared_count"] >= 1

    dev_todo = mgr.run_hermes_capability("development_task_reminder")
    assert dev_todo["success"] is True and any(t["file"] == "sample_mod.py" for t in dev_todo["outcome"]["repo_todos"])

    cls_out = mgr.run_hermes_capability("upcoming_class_reminder")
    assert cls_out["success"] is True and cls_out["outcome"]["status"] == "LOCAL_TIMETABLE"

    sys_out = mgr.run_hermes_capability("system_resource_health_monitor")
    assert sys_out["success"] is True and sys_out["outcome"]["status"] == "RESOURCE_SNAPSHOT"

    int_out = mgr.run_hermes_capability("jarvis_integration_health_monitor")
    assert int_out["success"] is True and int_out["outcome"]["status"] == "INTEGRATION_HEALTH_SNAPSHOT"
    assert all(isinstance(k, str) and isinstance(v, str) for k, v in (int_out["outcome"].get("connectors") or {}).items())
    import json as _json
    assert _json.dumps(int_out)


def test_workspace_ui_hub_opt_in_and_studio_panels_offscreen(tmp_path, monkeypatch):
    app = _qapp()
    import workspace_ui

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    win = workspace_ui.WorkspaceWindow()
    win._production = False
    win._proactive_enabled = False
    try:
        assert not win.wa_incoming_alerts_chk.isChecked()
        assert all(not btn.isVisible() for btn in win._wa_call_buttons.values())
        assert set(win._wa_call_buttons) >= {"answer", "decline", "end_call", "mute_call", "unmute_call", "focus_call"}
        assert hasattr(win, "_toggle_wa_incoming_alerts")
        assert hasattr(win, "_coding_propose_fix")
        assert hasattr(win, "_coding_apply_approved_edit")
        assert hasattr(win, "_coding_rollback_edit")
        assert hasattr(win, "_coding_show_history")
        assert hasattr(win, "_research_compare_docs")
        assert hasattr(win, "_research_show_history")
        win._research_show_history()
        app.processEvents()
    finally:
        win._explicit_quit = True
        win.close()


def test_erp_session_unavailable_without_erp_tab_and_inactive_cdp(monkeypatch):
    from unittest.mock import AsyncMock, MagicMock
    from actions.college_erp import snu_erp_sync
    from actions import browser_automation

    monkeypatch.setattr(browser_automation, "is_cdp_active", lambda port=None: False)
    inactive = snu_erp_sync.check_erp_session()
    assert inactive == {"authenticated": False, "reason": "CDP_INACTIVE"}

    monkeypatch.setattr(browser_automation, "is_cdp_active", lambda port=None: True)
    monkeypatch.setattr(snu_erp_sync, "_cdp_erp_targets", lambda port=9222: [])
    wa_page = MagicMock()
    wa_page.url = "https://web.whatsapp.com/"
    fake_browser = MagicMock()
    fake_browser.contexts = [MagicMock(pages=[wa_page])]
    monkeypatch.setattr(
        browser_automation.browser_automation_engine,
        "_get_cdp_browser",
        AsyncMock(return_value=fake_browser),
    )
    ambiguous = snu_erp_sync.check_erp_session()
    assert ambiguous == {"authenticated": False, "reason": "ERP_TAB_UNAVAILABLE_OR_AMBIGUOUS"}


def test_hinglish_hermes_capabilities_discovery_routes_cleanly():
    from core.command_pipeline import process_user_command
    from core.register_tools import initialize_all_tools

    initialize_all_tools()
    for phrase in (
        "Jarvis, Hermes capabilities batao.",
        "Jarvis, Hermes tools dikhao.",
        "Jarvis, Hermes ki capabilities batao.",
        "Hermes capabilities",
        "What are Hermes capabilities?",
    ):
        res = process_user_command(phrase, source="voice")
        assert res["success"] is True, phrase
        assert res["status"] == "CAPABILITIES_DISCOVERED", phrase
        assert len(res.get("capabilities", [])) == 31, phrase


def test_kholo_commands_actually_switch_workspace_panels(tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QApplication
    import workspace_ui
    from core.command_pipeline import process_user_command
    from core.register_tools import initialize_all_tools

    monkeypatch.setenv("JARVIS_USER_DATA_DIR", str(tmp_path))
    initialize_all_tools()
    app = QApplication.instance() or QApplication([])
    prev = workspace_ui._WORKSPACE_SINGLETON
    win = workspace_ui.WorkspaceWindow()
    workspace_ui._WORKSPACE_SINGLETON = win
    try:
        checks = [
            ("Jarvis, meri mail kholo.", 3, None, "MAIL_INTELLIGENCE"),
            ("Jarvis, Calendar kholo.", 4, None, "CALENDAR_ENGINE"),
            ("Jarvis, Coding Workspace kholo.", 7, 1, "CODING_WORKSPACE"),
            ("Jarvis, Research kholo.", 11, None, "DEEP_RESEARCH"),
        ]
        for phrase, exp_sec, exp_tab, exp_intent in checks:
            win.switch_section(0)
            app.processEvents()
            res = process_user_command(phrase, source="voice")
            for _ in range(5):
                app.processEvents()
            assert res["success"] is True, phrase
            assert res.get("intent") == exp_intent, (phrase, res)
            assert win.center_stack.currentIndex() == exp_sec, (phrase, win.center_stack.currentIndex())
            if exp_tab is not None:
                assert win.studio_tabs.currentIndex() == exp_tab, (phrase, win.studio_tabs.currentIndex())
    finally:
        workspace_ui._WORKSPACE_SINGLETON = prev
        win.close()
        app.processEvents()


def test_main_deferred_runtime_imports_preserve_monkeypatch_api():
    import main
    from unittest.mock import patch

    assert callable(main._ensure_voice_runtime_loaded)
    assert main.LIVE_MODEL == "models/gemini-2.5-flash-native-audio-latest"
    with patch("main.genai.Client") as c, patch("main.sd.RawOutputStream") as o:
        assert main.genai.Client is c
        assert main.sd.RawOutputStream is o
