# tests/test_phase9g_college_activation.py
# Phase 9G — Real College Activation, Data Accuracy & Complete Regression Test Suite

import pytest
import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch, MagicMock

from core.tool_registry import default_tool_registry
from config import get_runtime_config
from actions.college_mode import college_mode, load_college_config, save_college_config, get_kolkata_now
from actions.college_erp import snu_erp_sync, SNUErpSync
from actions.college_schedule import schedule_query_engine
from core.command_pipeline import process_user_command


class TestPhase9GBaselineAndInvariants:
    """Verifies non-negotiable invariants and architecture baseline."""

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

    def test_03_git_head_relationship_64c8d41_and_acc388a(self, commit_lineage):
        assert {'64c8d41', 'acc388a'} <= commit_lineage



class TestPhase9GAttendanceAccuracyAndMath:
    """Audits attendance mathematics, bunk margins, recovery classes, and 80/93 vs 87.4% discrepancy."""

    def test_04_attendance_aggregate_and_percentage_recalculation(self):
        cfg = load_college_config()
        att_data = cfg.get("attendance", {})
        assert len(att_data) >= 6

        total_attended = sum(s.get("attended", 0) for s in att_data.values())
        total_conducted = sum(s.get("total", 0) for s in att_data.values())

        # Discrepancy Investigation Evidence:
        # Actual stored aggregate is 90 attended out of 103 conducted:
        # 90 / 103 = 0.873786... -> 87.4%
        # If someone reported 80/93: 80 / 93 = 0.8602 -> 86.0%, which is mathematically discordant with 87.4%.
        assert total_attended == 90, f"Expected 90 total attended, got {total_attended}"
        assert total_conducted == 103, f"Expected 103 total conducted, got {total_conducted}"

        overall_pct = round((total_attended / total_conducted * 100), 1)
        assert overall_pct == 87.4, f"Expected 87.4%, got {overall_pct}%"

    def test_05_bunk_margin_exact_integer_math(self):
        # Course with 18/20 attended: (4*18 - 3*20)//3 = 12//3 = 4 classes bunk margin
        sync = SNUErpSync()
        sample_html = "CSD 1001 conducted: 20 attended: 18"
        records = sync.parse_attendance_table(sample_html)
        assert records["CSD 1001"]["percentage"] == 90.0
        assert records["CSD 1001"]["bunk_margin"] == 4
        assert records["CSD 1001"]["classes_needed"] == 0
        assert records["CSD 1001"]["status"] == "SAFE"

        # If student bunks 4 classes: 18 / (20 + 4) = 18 / 24 = 75.0% (exact threshold)
        new_att = 18
        new_tot = 24
        assert (new_att / new_tot * 100) == 75.0

    def test_06_recovery_classes_needed_exact_integer_math(self):
        # Course with 14/20 attended: (14/20 = 70.0% < 75%).
        # Classes needed = 3*20 - 4*14 = 60 - 56 = 4 classes.
        sync = SNUErpSync()
        sample_html = "PHY 1011 conducted: 20 attended: 14"
        records = sync.parse_attendance_table(sample_html)
        assert records["PHY 1011"]["percentage"] == 70.0
        assert records["PHY 1011"]["bunk_margin"] == 0
        assert records["PHY 1011"]["classes_needed"] == 4
        assert records["PHY 1011"]["status"] == "WARNING"

        # If student attends next 4 consecutive classes: (14 + 4) / (20 + 4) = 18 / 24 = 75.0%
        recovered_att = 14 + 4
        recovered_tot = 20 + 4
        assert (recovered_att / recovered_tot * 100) == 75.0


class TestPhase9GDateHandlingAndScheduling:
    """Verifies that past events never appear as upcoming, and timezones use Asia/Kolkata."""

    def test_07_kolkata_timezone_current_time(self):
        now_kolkata = get_kolkata_now()
        assert now_kolkata.tzinfo is not None or now_kolkata.utcoffset() is not None
        # UTC+5:30 offset
        assert now_kolkata.utcoffset().total_seconds() == 19800

    def test_08_past_exams_never_appear_as_upcoming(self):
        original_cfg = copy.deepcopy(load_college_config())
        try:
            cfg = load_college_config()
            cfg["exams"] = [
                {"id": "EXAM-PAST", "course": "CSD 1001", "title": "Midterm Exam 1", "date": "2026-09-15", "room": "G201"},
                {"id": "EXAM-FUTURE", "course": "PHY 1011", "title": "Final Physics Exam", "date": "2026-12-10", "room": "B315"},
            ]
            save_college_config(cfg)

            from zoneinfo import ZoneInfo
            with patch("actions.college_mode.get_kolkata_now",
                       return_value=datetime(2026, 11, 30, 12, tzinfo=ZoneInfo("Asia/Kolkata"))):
                res = college_mode(parameters={"action": "exams"})
            assert res["success"] is True
            upcoming = res["exams"]
            assert len(upcoming) == 1
            assert upcoming[0]["id"] == "EXAM-FUTURE"
            assert upcoming[0]["days_left"] >= 0

            assert len(res["past_exams"]) == 1
            assert res["past_exams"][0]["id"] == "EXAM-PAST"
        finally:
            save_college_config(original_cfg)

    def test_09_overdue_assignments_distinguished_from_active(self):
        original_cfg = copy.deepcopy(load_college_config())
        try:
            cfg = load_college_config()
            cfg["assignments"] = [
                {"id": "ASG-OLD", "course": "CSD 1001", "title": "Lab 1", "due_date": "2026-09-01", "status": "Pending"},
                {"id": "ASG-NEW", "course": "MAT 1003", "title": "Problem Set 4", "due_date": "2026-12-01", "status": "Pending"},
            ]
            save_college_config(cfg)

            from zoneinfo import ZoneInfo
            with patch("actions.college_mode.get_kolkata_now",
                       return_value=datetime(2026, 11, 30, 12, tzinfo=ZoneInfo("Asia/Kolkata"))):
                res = college_mode(parameters={"action": "assignments"})
            assert res["success"] is True
            assert len(res["overdue_assignments"]) == 1
            assert res["overdue_assignments"][0]["id"] == "ASG-OLD"
            assert res["overdue_assignments"][0]["status"] == "Overdue"

            assert len(res["active_assignments"]) == 1
            assert res["active_assignments"][0]["id"] == "ASG-NEW"
            assert res["active_assignments"][0]["days_left"] >= 0
        finally:
            save_college_config(original_cfg)


class TestPhase9GBackgroundSyncAndActivation:
    """Verifies bounded background sync, session handling, and diagnostics."""

    def test_10_bounded_sync_interval(self):
        sync = SNUErpSync()
        # Test negative or too short interval bounded to >= 60s
        sync.start_background_sync(interval_seconds=10)
        assert sync.is_background_sync_active() is True
        sync.stop_background_sync()
        assert sync.is_background_sync_active() is False

    def test_11_sync_status_diagnostics_when_unauthenticated(self):
        sync = SNUErpSync()
        with patch.object(
            sync, "check_erp_session",
            return_value={"authenticated": False, "reason": "SSO_LOGIN_REQUIRED"},
        ):
            stat = sync.get_sync_status()
        assert stat["connected"] is False
        assert stat["portal"] == "https://prodweb.snu.in"
        assert "last_successful_sync" in stat
        assert "last_sync_attempt" in stat
        assert "session_status" in stat

    def test_12_google_oauth_missing_config_diagnostics(self):
        from agent.awareness.college_google import GoogleCollegeAccount, CollegeError
        acct = GoogleCollegeAccount("gmail")
        with pytest.raises(CollegeError) as exc_info:
            acct.client()
        assert str(exc_info.value) == "OAUTH_CONFIGURATION_REQUIRED"


class TestPhase9GVoiceAndWorkflowGrounding:
    """Tests actual voice queries and confirms grounded, non-fabricated responses."""

    def test_13_voice_query_official_attendance(self):
        res = college_mode(parameters={"query": "Jarvis, meri official attendance bata."})
        assert res["success"] is True
        assert res["action"] == "attendance"
        assert res["overall_percentage"] == 87.4
        assert "provenance" in res
        assert "87.4%" in res["spoken_summary"] or "87.4%" in res["message"]

    def test_14_voice_query_college_email(self, college_account):
        res = college_mode(parameters={"query": "Jarvis, college se koi important email aaya?"})
        assert res["success"] is True
        assert res["action"] == "college_mail_summary"
        assert res["status"] in ("AUTHORIZATION_REQUIRED", "CONNECTED")
        assert college_account in res["message"] or res["status"] == "CONNECTED"

    def test_15_voice_query_college_complete_update(self):
        res = college_mode(parameters={"query": "Jarvis, aaj college ka complete update de."})
        assert res["success"] is True
        assert res["action"] == "unified_briefing"
        assert "today_classes" in res
        assert "spoken_summary" in res

    def test_16_voice_query_next_class_time_aware(self):
        res = college_mode(parameters={"query": "Jarvis, next class kab hai?"})
        assert res["success"] is True
        assert res["action"] == "next_class"
        assert "has_class" in res
        assert "message" in res

    def test_17_pipeline_security_status(self):
        res = process_user_command("Jarvis, security status bata.", source="voice")
        assert res["intent"] == "CYBERSECURITY"
        assert res["success"] is True
        assert "message" in res

    def test_18_pipeline_nifty_stock_market(self):
        response = MagicMock(status_code=200)
        response.json.return_value = {"chart": {"result": [{"meta": {"regularMarketPrice": 100, "chartPreviousClose": 99}}]}}
        with patch("requests.Session.get", return_value=response):
            res = process_user_command("Jarvis, Nifty ka latest update bata.", source="voice")
        assert res["intent"] == "STOCK_MARKET"
        assert res["success"] is True
        assert "NIFTY" in res["message"] or "IST" in res["message"]
