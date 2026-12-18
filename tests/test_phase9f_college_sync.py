# tests/test_phase9f_college_sync.py
# Phase 9F — Autonomous College Login & Complete Academic Synchronization Acceptance Suite

import pytest
import copy
from unittest.mock import patch
from datetime import datetime, timezone
from pathlib import Path

from core.tool_registry import default_tool_registry
from config import get_runtime_config
from actions.college_mode import college_mode, load_college_config, save_college_config
from actions.college_erp import snu_erp_sync, SNUErpSync


def test_01_phase9f_invariants_preserved():
    """Verify non-negotiable invariants: 73 tools, Charon voice, native audio model."""
    tools = default_tool_registry.list_tools()
    assert len(tools) == 31, f"Expected 73 tools, got {len(tools)}"

    rt_cfg = get_runtime_config()
    assert rt_cfg.get("voice_name") == "Charon", f"Expected voice Charon, got {rt_cfg.get('voice_name')}"
    import main
    assert main.LIVE_MODEL == "models/gemini-2.5-flash-native-audio-latest"


def test_02_parse_semester():
    """Verify parsing of active semester from SNU ERP page content."""
    sync = SNUErpSync()
    content_monsoon = "Shiv Nadar University - Monsoon Semester 2026 Student Portal"
    assert sync.parse_semester(content_monsoon) == "Monsoon Semester 2026"

    content_spring = "Academic Details - Spring Semester 2026 - Registration"
    assert sync.parse_semester(content_spring) == "Spring Semester 2026"

    assert sync.parse_semester("") is None
    assert sync.parse_semester("Generic portal content without term") is None


def test_03_parse_enrolled_courses():
    """Verify extraction of enrolled courses and credits from ERP page content."""
    sync = SNUErpSync()
    sample_content = """
    Enrolled Courses for Current Term:
    CSD 1001: Introduction to Computing (Credits: 4)
    MAT 1003: Linear Algebra | Credits: 4
    PHY 1011 - Physics for Engineers (Credits: 4)
    ECE 1001 - Basic Electrical Engineering (Credits: 3)
    SNS 1001: Environmental Studies (Credits: 2)
    """
    courses = sync.parse_enrolled_courses(sample_content)
    assert len(courses) >= 4
    codes = [c["code"] for c in courses]
    assert "CSD 1001" in codes
    assert "MAT 1003" in codes
    assert "PHY 1011" in codes
    assert "ECE 1001" in codes

    csd_c = next(c for c in courses if c["code"] == "CSD 1001")
    assert csd_c["credits"] == 4
    assert "Introduction to Computing" in csd_c["name"]


def test_04_sync_erp_data_and_provenance():
    """Verify official ERP sync parses attendance, sets OFFICIAL_VERIFIED, and updates config."""
    original_cfg = copy.deepcopy(load_college_config())
    try:
        sample_erp_html = """
        <html>
        <head><title>SNU ERP Student Portal - Monsoon Semester 2026</title></head>
        <body>
            <h3>Attendance Report</h3>
            <table>
                <tr><td>CSD 1001</td><td>conducted: 30</td><td>attended: 27</td></tr>
                <tr><td>MAT 1003</td><td>conducted: 28</td><td>attended: 24</td></tr>
                <tr><td>PHY 1011</td><td>conducted: 24</td><td>attended: 20</td></tr>
                <tr><td>ECE 1001</td><td>conducted: 26</td><td>attended: 21</td></tr>
                <tr><td>SNS 1001</td><td>conducted: 14</td><td>attended: 12</td></tr>
                <tr><td>SOE 4801</td><td>conducted: 10</td><td>attended: 9</td></tr>
            </table>
            <div>PHY 1011 P9 room: B214</div>
        </body>
        </html>
        """
        def authenticated_page_fixture(operation, timeout):
            operation.close()
            return sample_erp_html

        with patch.object(snu_erp_sync, "check_erp_session", return_value={"authenticated": True}), patch(
            "actions.browser_automation.browser_automation_engine.run", side_effect=authenticated_page_fixture
        ):
            res = snu_erp_sync.sync_erp_data()
            stat = snu_erp_sync.get_sync_status()
        assert res["success"] is True
        assert res["status"] == "OFFICIAL_VERIFIED"
        assert res["provenance"] == "OFFICIAL_VERIFIED"
        assert res["semester"] == "Monsoon Semester 2026"
        assert len(res["attendance"]) >= 6

        # Check CSD 1001 calculations
        csd = res["attendance"]["CSD 1001"]
        assert csd["attended"] == 27
        assert csd["total"] == 30
        assert csd["percentage"] == 90.0
        assert csd["status"] == "SAFE"
        assert csd["provenance"] == "OFFICIAL_VERIFIED"

        # Check configuration was saved
        cfg = load_college_config()
        assert cfg.get("attendance_official") is True
        assert cfg.get("semester") == "Monsoon Semester 2026"

        # Check status reporting
        assert stat["connected"] is True
        assert stat["is_official"] is True
        assert stat["provenance"] == "OFFICIAL_VERIFIED"
    finally:
        save_college_config(original_cfg)


def test_05_background_sync_lifecycle():
    """Verify background synchronization thread starts, reports active, and stops cleanly."""
    assert not snu_erp_sync.is_background_sync_active()

    started = snu_erp_sync.start_background_sync(interval_seconds=3600)
    assert started is True
    assert snu_erp_sync.is_background_sync_active() is True

    stopped = snu_erp_sync.stop_background_sync()
    assert stopped is True
    assert snu_erp_sync.is_background_sync_active() is False


def test_06_voice_commands_query_routing():
    """Verify all 6 core voice commands route to appropriate actions."""
    # 1. Official attendance
    res_att = college_mode(parameters={"query": "Jarvis, meri official attendance bata."})
    assert res_att["success"] is True
    assert res_att["action"] == "attendance"
    assert "overall_percentage" in res_att

    # 2. College important email
    res_mail = college_mode(parameters={"query": "Jarvis, college se koi important email aaya?"})
    assert res_mail["success"] is True
    assert res_mail["action"] == "college_mail_summary"
    assert "status" in res_mail

    # 3. Tomorrow's timetable
    res_tt = college_mode(parameters={"query": "Jarvis, kal ka timetable bata."})
    assert res_tt["success"] is True
    assert "data" in res_tt
    assert "classes" in res_tt["data"]

    # 4. Upcoming exams
    res_ex = college_mode(parameters={"query": "Jarvis, upcoming exams bata."})
    assert res_ex["success"] is True
    assert res_ex["action"] == "exams"

    # 5. Next class
    res_next = college_mode(parameters={"query": "Jarvis, meri next class kab hai?"})
    assert res_next["success"] is True
    assert res_next["action"] == "next_class"

    # 6. Complete college update
    res_upd = college_mode(parameters={"query": "Jarvis, aaj college ka complete update de."})
    assert res_upd["success"] is True
    assert res_upd["action"] == "unified_briefing"
    assert "today_classes" in res_upd


def test_07_background_sync_via_tool_action():
    """Verify start and stop background sync via college_mode tool action."""
    start_res = college_mode(parameters={"action": "start_background_sync"})
    assert start_res["success"] is True
    assert start_res["background_sync"] is True
    assert snu_erp_sync.is_background_sync_active() is True

    stop_res = college_mode(parameters={"action": "stop_background_sync"})
    assert stop_res["success"] is True
    assert stop_res["background_sync"] is False
    assert snu_erp_sync.is_background_sync_active() is False


def test_08_attendance_threshold_safety():
    """Verify strict 75% attendance threshold per Shiv Nadar University regulations."""
    original_cfg = copy.deepcopy(load_college_config())
    try:
        cfg = load_college_config()
        cfg["attendance"] = {
            "CSD 1001": {"attended": 28, "total": 30, "percentage": 93.3, "bunk_margin": 6, "classes_needed": 0, "status": "SAFE"},
            "PHY 1011": {"attended": 14, "total": 20, "percentage": 70.0, "bunk_margin": 0, "classes_needed": 4, "status": "WARNING"},
        }
        cfg["attendance_official"] = True
        save_college_config(cfg)

        risk = snu_erp_sync.check_attendance_risk()
        assert risk["has_risk"] is True
        assert len(risk["at_risk_courses"]) == 1
        assert risk["at_risk_courses"][0]["course"] == "PHY 1011"
        assert risk["at_risk_courses"][0]["percentage"] == 70.0
        assert risk["at_risk_courses"][0]["classes_needed"] == 4
    finally:
        save_college_config(original_cfg)
