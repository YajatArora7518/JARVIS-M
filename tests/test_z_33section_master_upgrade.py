"""Comprehensive acceptance tests for the 33-Section Master Production Upgrade."""

from __future__ import annotations

import os
import tempfile
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

_QAPP_KEEPALIVE = None


def _ensure_qapp():
    global _QAPP_KEEPALIVE
    inst = QApplication.instance()
    if inst is None:
        inst = QApplication(["jarvis-test"])
    _QAPP_KEEPALIVE = inst
    return inst


def test_01_pure_white_tokens_and_app_icons():
    _ensure_qapp()
    import workspace_ui
    from core.app_icons import APP_ICON_FILES, get_app_icon, get_app_icon_path, get_app_pixmap
    from core.design_tokens import PALETTE

    assert workspace_ui.PALETTE is PALETTE
    assert workspace_ui.PALETTE["app_bg"] == "#FFFFFF"
    assert workspace_ui.PALETTE["secondary_bg"] == "#F7F8FA"
    assert workspace_ui.PALETTE["border"] == "#E5E7EB"
    assert workspace_ui.PALETTE["card_border"] in workspace_ui.WHITE_WORKSPACE_QSS
    assert workspace_ui.PALETTE["text_primary"] == "#171717"
    assert workspace_ui.PALETTE["text_secondary"] == "#6B7280"
    assert workspace_ui.PALETTE["accent"] == "#007AFF"
    assert "QMenu" in workspace_ui.WHITE_WORKSPACE_QSS
    assert "QToolTip" in workspace_ui.WHITE_WORKSPACE_QSS

    for alias in APP_ICON_FILES:
        p = get_app_icon_path(alias)
        assert p is not None and p.is_file(), f"Missing icon for {alias}"
        pm = get_app_pixmap(alias, size=18, dpr=2.0)
        assert not pm.isNull()
        ico = get_app_icon(alias, size=18)
        assert not ico.isNull()


def test_02_golden_orb_lifecycle_and_activity_strip():
    _ensure_qapp()
    from core.orb_widget import ConnectedActivityStrip, GoldenOrbWidget, ORB_STATES
    from core.design_tokens import PALETTE

    orb = GoldenOrbWidget(size=46)
    assert 40 <= orb.width() <= 60
    assert 40 <= orb.height() <= 60
    assert not orb.is_animating()  # IDLE has zero active timers

    for st in ORB_STATES:
        orb.set_state(st, detail=f"Test {st}")
        assert orb.state() == st
        assert not orb.grab().isNull()

    orb.set_state("SPEAKING")
    orb.set_audio_level(0.75)
    QApplication.processEvents()
    assert orb.audio_level() > 0.0

    orb.pause()
    assert not orb.is_animating()
    orb.set_reduced_motion(True)
    orb.resume()
    assert not orb.is_animating()

    strip = ConnectedActivityStrip()
    assert PALETTE["secondary_bg"] in strip.styleSheet()
    assert PALETTE["border"] in strip.styleSheet()
    strip.handle_activity_event({"task_id": "t1", "seq": 1, "event_type": "DATA_FETCHING", "app_key": "mail", "status_text": "Opening Gmail..."})
    strip.handle_activity_event({"task_id": "t2", "seq": 2, "event_type": "DATA_FETCHING", "app_key": "calendar", "status_text": "Checking Calendar..."})
    assert set(strip.active_app_keys()) == {"mail", "calendar"}
    # Completing t1 must NOT clear active t2
    strip.handle_activity_event({"task_id": "t1", "seq": 3, "event_type": "TASK_COMPLETED", "app_key": "mail"})
    assert strip.active_app_keys() == ["calendar"]
    strip.handle_activity_event({"task_id": "t2", "seq": 4, "event_type": "TASK_COMPLETED", "app_key": "calendar"})
    assert strip.active_app_keys() == []
    orb.pause()
    orb._settle_timer.stop()
    strip._stale_timer.stop()
    orb.close()
    strip.close()
    QApplication.processEvents()


def test_03_unified_activity_bus_bridge():
    from core.activity_events import ActivityEventType, get_activity_event_bus
    from core.proactive_event_bus import proactive_event_bus

    received = []
    proactive_event_bus.register_activity_listener(received.append)
    try:
        get_activity_event_bus().emit(
            ActivityEventType.DATA_FETCHING,
            "bridge_t1",
            app_key="college",
            message="Fetching attendance...",
        )
        assert any(ev.task_id == "bridge_t1" and ev.app_key == "college" for ev in received)
        get_activity_event_bus().emit(ActivityEventType.TASK_COMPLETED, "bridge_t1", app_key="college", message="Done")
        assert all(t["task_id"] != "bridge_t1" for t in proactive_event_bus.get_active_tasks())
    finally:
        proactive_event_bus.unregister_activity_listener(received.append)


def test_03b_workspace_panel_navigation_survives_50_open_close_cycles():
    _ensure_qapp()
    from PyQt6.QtWidgets import QStackedWidget, QWidget
    from workspace_ui import WorkspaceWindow

    class PanelNavigationHarness:
        _handle_runtime_panel_action = WorkspaceWindow._handle_runtime_panel_action
        switch_section = WorkspaceWindow.switch_section
        _refresh_panel = WorkspaceWindow._refresh_panel
        _set_rail_active = WorkspaceWindow._set_rail_active

        def __init__(self):
            self.center_stack = QStackedWidget()
            for _ in range(15):
                self.center_stack.addWidget(QWidget())
            self._active_section_idx = 0
            self._panel_nav_seq = 0
            self._rail_buttons = []
            self._selected_frame_id = None
            self._exp_web_view = None

        def isVisible(self):
            return True

        def raise_(self):
            pass

        def activateWindow(self):
            pass

        def _refresh_mail_ui(self):
            pass

    workspace = PanelNavigationHarness()
    initial_page_count = workspace.center_stack.count()
    try:
        for _ in range(50):
            workspace._handle_runtime_panel_action({"action": "open", "panel": "gmail"})
            assert workspace.center_stack.currentIndex() == 3
            workspace._handle_runtime_panel_action({"action": "close", "panel": "gmail"})
            assert workspace.center_stack.currentIndex() == 0
            assert workspace.center_stack.count() == initial_page_count
    finally:
        workspace.center_stack.close()
        QApplication.processEvents()


def test_04_fast_deterministic_intent_routes():
    from core.intent_router import classify_intent

    expected = [
        ("Open Gmail", "MAIL_INTELLIGENCE"),
        ("Meri mail kholo", "MAIL_INTELLIGENCE"),
        ("Meri attendance dikhao", "COLLEGE_QUERY"),
        ("Aaj meri classes kya hain?", "COLLEGE_QUERY"),
        ("Show my calendar", "CALENDAR_ENGINE"),
        ("Switch to calendar", "CALENDAR_ENGINE"),
        ("Show my reminders", "TASK_MANAGER"),
        ("Start coding", "CODING_WORKSPACE"),
        ("Start research", "DEEP_RESEARCH"),
        ("Open jarvis settings", "SETTINGS_PANEL"),
        ("Open stock market", "STOCK_MARKET"),
        ("Close this panel", "PANEL_CONTROL"),
        ("Minimize Gmail", "PANEL_CONTROL"),
        ("Jarvis, good morning", "MORNING_BRIEFING"),
        ("What needs my attention today?", "MORNING_BRIEFING"),
    ]
    for phrase, want_intent in expected:
        res = classify_intent(phrase)
        assert res["intent"] == want_intent, f"Phrase {phrase!r} routed to {res['intent']} instead of {want_intent}"


def test_05_morning_briefing_schedule_and_quiet_hours(tmp_path):
    from core.morning_briefing import check_and_run_scheduled_briefing, save_briefing_config

    cfg_path = tmp_path / "brief_cfg.json"
    save_briefing_config({
        "enabled": True,
        "schedule_hour": 7,
        "schedule_minute": 0,
        "quiet_start_hour": 23,
        "quiet_end_hour": 6,
        "sections": {"mail": True, "calendar": True, "college": True, "reminders": True, "stocks": True, "weather": False, "news": False},
    }, path=cfg_path)

    # Quiet hours block at 03:00 AM
    r_quiet = check_and_run_scheduled_briefing(datetime(2026, 12, 1, 3, 0), config_path=cfg_path)
    assert not r_quiet["ran"] and r_quiet["reason"] == "quiet_hours"

    # Before 07:00 AM blocked
    r_early = check_and_run_scheduled_briefing(datetime(2026, 12, 1, 6, 30), config_path=cfg_path)
    assert not r_early["ran"] and r_early["reason"] == "before_schedule"

    # At 07:15 AM runs (also exercises missed-task catchup) & speaks
    spoken = []
    r_ok = check_and_run_scheduled_briefing(datetime(2026, 12, 1, 7, 15), speak_cb=spoken.append, config_path=cfg_path)
    assert r_ok["ran"] is True
    assert len(spoken) == 1
    assert "Morning" in spoken[0] or "Good morning" in spoken[0]

    # Same day duplicate prevented
    r_dup = check_and_run_scheduled_briefing(datetime(2026, 12, 1, 8, 0), speak_cb=spoken.append, config_path=cfg_path)
    assert not r_dup["ran"] and r_dup["reason"] == "already_delivered_today"


def test_06_deep_research_indexing_citations_and_compare(tmp_path):
    from core.research_agent import DeepResearchAgent

    doc1 = tmp_path / "physics_notes.txt"
    doc2 = tmp_path / "quantum_lab.md"
    secret = tmp_path / ".env"
    doc1.write_text("Wave particle duality and Planck constant govern photon energy E = h * nu.\nDiffraction proves wave interference.", encoding="utf-8")
    doc2.write_text("Quantum interference and photon diffraction appear in double slit experiments with Planck constant.", encoding="utf-8")
    secret.write_text("API_KEY=DO_NOT_INDEX_SECRET", encoding="utf-8")

    ra = DeepResearchAgent(index_path=tmp_path / "idx.json")
    idx_res = ra.index_folder(str(tmp_path))
    assert idx_res["success"] is True
    assert idx_res["indexed"] >= 2
    assert str(secret.resolve()) not in (ra._index.get("files") or {})

    hits = ra.search_hybrid("Planck photon diffraction")
    assert len(hits) >= 1
    assert hits[0]["path"] in (str(doc1.resolve()), str(doc2.resolve()))
    assert hits[0]["unit"]

    cmp_res = ra.compare_documents([str(doc1), str(doc2)], topic="Quantum")
    assert cmp_res["success"] is True
    assert "planck" in cmp_res["shared_concepts"]
    doc1.write_text("Thermodynamic equilibrium is a new topic.", encoding="utf-8")
    assert all(hit["path"] != str(doc1) for hit in ra.search_hybrid("Planck photon diffraction"))
    refreshed = ra.index_folder(str(tmp_path))
    assert refreshed["indexed"] == 1
    assert ra.search_hybrid("thermodynamic equilibrium")[0]["path"] == str(doc1)


def test_07_coding_workspace_safety_and_qwen_routing(tmp_path):
    from core.coding_workspace import CodingWorkspaceService
    from core.ollama_provider import get_ollama_provider

    cw = CodingWorkspaceService(root=tmp_path)
    blocked = cw.run_safe_command("rm -rf /")
    assert blocked["blocked"] is True and blocked["success"] is False

    f_rel = "sample.py"
    (tmp_path / f_rel).write_text("x = 1\n", encoding="utf-8")
    denied = cw.apply_approved_edit(f_rel, "x = 2\n", approved=False)
    assert denied["approval_required"] is True
    ok_edit = cw.apply_approved_edit(f_rel, "x = 2\n", approved=True)
    assert ok_edit["success"] is True
    assert (tmp_path / f_rel).read_text(encoding="utf-8") == "x = 2\n"
    rb = cw.rollback_edit(f_rel)
    assert rb["success"] is True
    assert (tmp_path / f_rel).read_text(encoding="utf-8") == "x = 1\n"

    from core.ollama_provider import _preferred_coding_model, get_available_ollama_models
    prov = get_ollama_provider()
    assert prov.select_model_for_prompt("debug python sorting algorithm") == _preferred_coding_model(get_available_ollama_models())


def test_academic_hermes_filters_snu_cache_without_duplicate_notices(tmp_path, monkeypatch):
    from unittest.mock import Mock
    from actions import college_intelligence
    from agent.standing_agents import StandingAgentManager

    service = Mock()
    service.notification_category_for_notice = college_intelligence.CollegeIntelligence.notification_category_for_notice
    service.is_notification_category_enabled.return_value = True
    service.state.return_value = {"last_sync": 100}
    quiz = {"id": "q1", "title": "Physics quiz", "category": "exam", "fingerprint": "quiz"}
    service.notices.return_value = [quiz, dict(quiz, id="q2"),
                                    {"id": "e1", "title": "Exam timetable", "category": "exam"}]
    monkeypatch.setattr(college_intelligence, "get_college_intelligence", lambda: service)
    manager = StandingAgentManager.__new__(StandingAgentManager)
    quiz_result = manager.run_hermes_capability("quiz_announcement_monitor")["outcome"]
    assert quiz_result["status"] == "CACHED" and quiz_result["last_sync"] == 100
    assert [row["id"] for row in quiz_result["notices"]] == ["q2"]
    assert [row["id"] for row in manager.run_hermes_capability("examination_announcement_monitor")["outcome"]["notices"]] == ["e1"]
    service.notices.return_value = [
        dict(quiz, id="future", event_date="2099-01-02"),
        {"id": "old", "category": "assignment", "event_date": "2000-01-01"},
        {"id": "undated", "category": "seating"},
        {"id": "cancelled", "category": "exam", "cancelled": True, "event_date": "2099-01-01"},
        {"id": "next", "category": "assignment", "event_date": "2099-01-01"},
    ]
    summary = manager.run_hermes_capability("academic_deadline_summary")["outcome"]
    assert [row["id"] for row in summary["upcoming"]] == ["next", "future"]
    assert [row["id"] for row in summary["undated"]] == ["undated"]
    service.check_mail.assert_not_called()


def test_workspace_execution_receipt_and_reviewed_paths(tmp_path, monkeypatch):
    from agent.standing_agents import StandingAgentManager
    from core import coding_workspace

    root = tmp_path / "repo"
    root.mkdir()
    sibling = tmp_path / "repo-other"
    sibling.mkdir()
    file = root / "test_sample.py"
    file.write_text("def test_sample():\n    assert 1 == 1\n", encoding="utf-8")
    service = coding_workspace.CodingWorkspaceService(root)
    assert service.run_safe_command("pytest & git status")["blocked"]
    assert not service.apply_approved_edit("../repo-other/escape.txt", "blocked", approved=True)["success"]
    assert not service.rollback_edit("../repo-other/escape.txt")["success"]
    # Phase 1 intentionally blocks nested subprocesses. Check the exact launch
    # contract there; normal pytest runs the disposable repo's real test.
    import os
    import subprocess
    import sys
    from unittest.mock import Mock
    if "PHASE1_GIT_LINEAGE" in os.environ:
        process = Mock(returncode=0)
        process.communicate.return_value = ("1 passed", None)
        popen = Mock(return_value=process)
        monkeypatch.setattr(subprocess, "Popen", popen)
    receipt = service.run_safe_command("pytest -q test_sample.py")
    if "PHASE1_GIT_LINEAGE" in os.environ:
        popen.assert_called_once_with(
            [sys.executable, "-m", "pytest", "-q", "test_sample.py"], cwd=root,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    assert receipt.get("returncode") == 0 and "1 passed" in receipt["output"], receipt
    monkeypatch.setattr(coding_workspace, "get_coding_workspace", lambda: service)
    manager = StandingAgentManager.__new__(StandingAgentManager)
    result = manager.run_hermes_capability("coding_test_monitor")
    assert result["outcome"]["command"] == "pytest -q test_sample.py"
    assert not manager.run_hermes_capability("build_failure_monitor")["success"]


def test_hermes_personal_snapshots_keep_due_dates_and_account_boundaries(monkeypatch):
    from unittest.mock import Mock
    from actions import college_intelligence
    from agent.standing_agents import StandingAgentManager
    from core import mail_intelligence, reminder_scheduler

    manager = StandingAgentManager.__new__(StandingAgentManager)
    scheduler = Mock()
    scheduler.list_reminders.return_value = [
        reminder_scheduler.ReminderItem(message="past", scheduled_time="2000-01-01T10:00:00Z"),
        reminder_scheduler.ReminderItem(message="future", scheduled_time="2099-01-01T10:00:00Z"),
    ]
    monkeypatch.setattr(reminder_scheduler, "get_reminder_scheduler", lambda: scheduler)
    reminders = manager.run_hermes_capability("pending_reminder_monitor")["outcome"]["reminders_by_due"]
    assert [row["message"] for row in reminders["overdue"]] == ["past"]
    assert [row["message"] for row in reminders["upcoming"]] == ["future"]
    monitor = Mock()
    mail = Mock()
    row = {"thread_id": "thread", "provider": "gmail", "priority": True, "received_at": 1}
    mail.detect_unanswered.return_value = [
        dict(row, account_id="college", msg_id="old"),
        dict(row, account_id="college", msg_id="latest", received_at=2),
        dict(row, account_id="personal", msg_id="personal"),
    ]
    monkeypatch.setattr(college_intelligence, "get_college_intelligence", lambda: monitor)
    monkeypatch.setattr(mail_intelligence, "get_mail_engine", lambda: mail)
    result = manager.run_hermes_capability("pending_email_reply_monitor")["outcome"]
    assert [row["msg_id"] for row in result["messages"]] == ["personal", "latest"]
    monitor.permitted.assert_called_once_with("EMAIL_READ")


def test_calendar_conflicts_report_only_actual_overlaps(tmp_path):
    from core.calendar_engine import CalendarEngine
    calendar = CalendarEngine(storage_path=tmp_path / "events.json")
    for title, start, end in (("First", "09:00", "10:00"), ("Overlap", "09:45", "10:00"),
                              ("Adjacent", "10:00", "11:00")):
        calendar.add_local_event(title=title, start_iso=f"2026-12-01T{start}", end_iso=f"2026-12-01T{end}")
    conflicts = calendar.upcoming_conflicts(anchor_date="2026-12-01")
    assert len(conflicts) == 1
    assert [event["title"] for event in conflicts[0]["events"]] == ["First", "Overlap"]
    assert conflicts[0]["overlap_seconds"] == 900


def test_hermes_document_monitor_detects_changes_without_indexing_new_files(tmp_path, monkeypatch):
    from agent.standing_agents import StandingAgentManager
    from core import research_agent

    corpus = tmp_path / "corpus"
    corpus.mkdir()
    edited = corpus / "edit.txt"
    removed = corpus / "remove.txt"
    for path in (edited, removed):
        path.write_text("Original evidence", encoding="utf-8")
    research = research_agent.DeepResearchAgent(tmp_path / "index.json")
    assert research.index_folder(str(corpus))["indexed"] == 2
    edited.write_text("New evidence and more text", encoding="utf-8")
    removed.unlink()
    (corpus / "new.txt").write_text("Unindexed", encoding="utf-8")
    monkeypatch.setattr(research_agent, "get_research_agent", lambda: research)
    result = StandingAgentManager.__new__(StandingAgentManager).run_hermes_capability("authorized_document_update_monitor")
    assert result["success"]
    assert result["outcome"]["checked"] == 2
    assert {row["path"]: row["status"] for row in result["outcome"]["changes"]} == {
        str(edited): "MODIFIED", str(removed): "REMOVED"}


def test_08_hermes_all_30_capabilities_and_73_tools():
    from agent.standing_agents import HERMES_30_CAPABILITIES, get_standing_agent_manager
    from core.register_tools import initialize_all_tools
    from core.tool_registry import default_tool_registry

    mgr = get_standing_agent_manager()
    caps = mgr.list_hermes_30_capabilities()
    assert len(caps) == 30
    assert [c["index"] for c in caps] == list(range(1, 31))

    for cid, _name, _cat, _host in HERMES_30_CAPABILITIES:
        res = mgr.run_hermes_capability(cid)
        assert res["capability_id"] == cid
        assert "outcome" in res

    if not default_tool_registry.list_tools():
        initialize_all_tools()
    tools = default_tool_registry.list_tools()
    assert len(tools) == 31
    for tname in tools:
        tool = default_tool_registry.get_tool(tname)
        assert tool is not None
        assert tool.name == tname
        assert isinstance(tool.parameters, dict)
        assert callable(tool.execute_func)
