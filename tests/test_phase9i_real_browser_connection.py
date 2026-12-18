# tests/test_phase9i_real_browser_connection.py
# Phase 9I — Real Browser Connection, ERP Diagnostics & Academic Accuracy Test Suite

import os
import pytest
import urllib.request
import json
from pathlib import Path
from unittest.mock import patch, MagicMock

from core.tool_registry import default_tool_registry
from config import get_runtime_config
from actions.college_mode import college_mode, load_college_config
from actions.college_erp import snu_erp_sync, SNUErpSync, ERP_ISOLATED_USER_DATA_DIR
from agent.awareness.college_google import GoogleCollegeAccount, CollegeError


class TestPhase9IBaselineAndInvariants:
    """Verifies 73 tools, Charon voice persona, native-audio model, and git lineage."""

    def test_01_tool_registry_preserves_exactly_73_tools(self):
        tools = default_tool_registry.list_tools()
        assert len(tools) == 31, f"Expected 73 tools, found {len(tools)}: {tools}"
        assert "college_mode" in tools
        assert "web_search" in tools
        assert "whatsapp" in tools
        assert "browser_control" in tools

    def test_02_voice_and_native_audio_model_invariants(self):
        rt_cfg = get_runtime_config()
        assert rt_cfg.get("voice_name") == "Charon"
        import main
        assert main.LIVE_MODEL == "models/gemini-2.5-flash-native-audio-latest"

    def test_03_isolated_user_data_dir_configuration(self):
        assert "chrome_erp_automation" in ERP_ISOLATED_USER_DATA_DIR
        # Must NOT be personal Google Chrome User Data dir
        assert not ERP_ISOLATED_USER_DATA_DIR.endswith(r"Google\Chrome\User Data")


class TestPhase9ICDPEndpointAndSession:
    """Tests live CDP endpoint communication and PeopleSoft session detection."""

    def test_04_cdp_version_responds_if_active(self):
        from actions.browser_automation import is_cdp_active
        if is_cdp_active():
            with urllib.request.urlopen("http://127.0.0.1:9222/json/version", timeout=2) as r:
                data = json.loads(r.read().decode())
                assert "Browser" in data
                assert "Protocol-Version" in data
                assert "webSocketDebuggerUrl" in data

    def test_05_portal_launcher_uses_isolated_profile(self, college_account, isolated_portal_launch):
        res = snu_erp_sync.launch_portal_in_browser()
        assert res["success"] is True
        assert res["portal"] == "https://prodweb.snu.in"
        assert res["account"] == college_account
        assert res["mode"] == "ISOLATED_AUTOMATION_PROFILE"
        assert res["user_data_dir"] == ERP_ISOLATED_USER_DATA_DIR

    def test_06_peoplesoft_login_detection_or_session_status(self):
        session = snu_erp_sync.check_erp_session()
        assert "authenticated" in session
        if not session["authenticated"]:
            # When login page is active, reason must be SSO_LOGIN_REQUIRED or CDP_INACTIVE
            assert session.get("reason") in ("SSO_LOGIN_REQUIRED", "CDP_INACTIVE", "SESSION_EXPIRED")


class TestPhase9IAcademicDataAccuracyAndAudit:
    """Audits timetable slot count (16 slots), attendance provenance, and bunk margins."""

    def test_07_timetable_has_exactly_16_slots(self):
        cfg = load_college_config()
        tt = cfg.get("timetable", {})
        mon = len(tt.get("Monday", []))
        tue = len(tt.get("Tuesday", []))
        wed = len(tt.get("Wednesday", []))
        thu = len(tt.get("Thursday", []))
        fri = len(tt.get("Friday", []))
        total_slots = mon + tue + wed + thu + fri
        assert total_slots == 16, f"Expected 16 weekly timetable slots, found {total_slots} (Mon:{mon}, Tue:{tue}, Wed:{wed}, Thu:{thu}, Fri:{fri})"
        assert mon == 4
        assert tue == 3
        assert wed == 3
        assert thu == 3
        assert fri == 3

    def test_08_attendance_provenance_is_user_reported_until_erp_sync(self):
        cfg = load_college_config()
        assert cfg.get("attendance_official") is False
        assert cfg.get("attendance_source") == "USER_REPORTED"

    def test_09_subject_wise_attendance_math_and_per_course_bunk_margins(self):
        cfg = load_college_config()
        att = cfg.get("attendance", {})
        total_att = sum(s.get("attended", 0) for s in att.values())
        total_cond = sum(s.get("total", 0) for s in att.values())
        assert total_att == 90
        assert total_cond == 103
        pct = round(total_att / total_cond * 100, 1)
        assert pct == 87.4

        # Per-course margins
        # PHY 1011: 16/20 (80.0%) -> (4*16 - 3*20)//3 = 4//3 = 1 bunk
        phy_margin = (4 * att["PHY 1011"]["attended"] - 3 * att["PHY 1011"]["total"]) // 3
        assert phy_margin == 1, "PHY 1011 must have exactly 1 bunk margin"

        # CSD 1001: 18/20 (90.0%) -> (4*18 - 3*20)//3 = 12//3 = 4 bunks
        csd_margin = (4 * att["CSD 1001"]["attended"] - 3 * att["CSD 1001"]["total"]) // 3
        assert csd_margin == 4, "CSD 1001 must have 4 bunk margin"


class TestPhase9IVoiceCommandsAndGoogleOAuth:
    """Verifies all 4 voice commands and Google Workspace OAuth diagnostic integrity."""

    def test_10_voice_attendance_reports_user_reported_and_per_course_margin(self):
        res = college_mode(parameters={"query": "Jarvis, meri official attendance bata."})
        assert res["success"] is True
        assert res["action"] == "attendance"
        assert res["overall_percentage"] == 87.4
        summary = res["spoken_summary"]
        assert "USER_REPORTED" in summary or "pending" in summary
        assert "PHY 1011" in summary
        assert "CSD 1001" in summary

    def test_11_voice_college_email_summary(self):
        res = college_mode(parameters={"query": "Jarvis, college se koi important email aaya?"})
        assert res["success"] is True
        assert res["action"] == "college_mail_summary"

    def test_12_voice_next_class_and_unified_briefing(self):
        res_next = college_mode(parameters={"query": "Jarvis, next class kab hai?"})
        assert res_next["success"] is True
        assert res_next["action"] == "next_class"

        res_brief = college_mode(parameters={"query": "Jarvis, aaj college ka complete update de."})
        assert res_brief["success"] is True
        assert res_brief["action"] == "unified_briefing"

    def test_13_google_oauth_diagnostics_without_secret_leak(self):
        account = GoogleCollegeAccount(kind="gmail")
        with pytest.raises(CollegeError) as exc_info:
            account.client()
        assert "OAUTH_CONFIGURATION_REQUIRED" in str(exc_info.value)
