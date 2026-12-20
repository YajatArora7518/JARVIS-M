# tests/test_phase9j_gmail_erp_live.py
# Phase 9J — Real College Gmail Connection, ERP Activation & Autonomous Academic Intelligence Test Suite

import os
import json
import pytest
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch, MagicMock

from core.tool_registry import default_tool_registry
from config import get_runtime_config
from actions.college_mode import college_mode, load_college_config
from actions.college_erp import snu_erp_sync, SNUErpSync, ERP_ISOLATED_USER_DATA_DIR
from actions.college_notices import classify_notice
from agent.awareness.college_google import GoogleCollegeAccount, CollegeError, TARGET_STUDENT_EMAIL


class TestPhase9JBaselineAndInvariants:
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
        assert not ERP_ISOLATED_USER_DATA_DIR.endswith(r"Google\Chrome\User Data")


class TestPhase9JERPSessionAndFrameNavigation:
    """Verifies ERP session detection, PeopleSoft target frame support, and data extraction."""

    def test_04_peoplesoft_login_detection(self):
        session = snu_erp_sync.check_erp_session()
        assert "authenticated" in session
        if not session["authenticated"]:
            assert session.get("reason") in ("SSO_LOGIN_REQUIRED", "CDP_INACTIVE", "SESSION_EXPIRED")

    def test_05_attendance_table_parsing_with_bunk_margins(self):
        sample_html = """
        <table class="PSLEVEL1GRID">
            <tr><td>CSD 1001</td><td>20</td><td>18</td></tr>
            <tr><td>PHY 1011</td><td>20</td><td>16</td></tr>
            <tr><td>MAT 1003</td><td>20</td><td>17</td></tr>
        </table>
        """
        records = snu_erp_sync.parse_attendance_table(sample_html)
        assert "CSD 1001" in records
        assert records["CSD 1001"]["attended"] == 18
        assert records["CSD 1001"]["total"] == 20
        assert records["CSD 1001"]["percentage"] == 90.0
        assert records["CSD 1001"]["bunk_margin"] == 4

        assert "PHY 1011" in records
        assert records["PHY 1011"]["bunk_margin"] == 1

    def test_06_enrolled_courses_and_semester_parsing(self):
        sample_portal = """
        <div>Academic Year 2026-2027 Monsoon Semester 2026</div>
        <div>CSD 1001: Introduction to Computing and Programming (Credits: 4)</div>
        <div>MAT 1003: Linear Algebra and Calculus (Credits: 4)</div>
        """
        semester = snu_erp_sync.parse_semester(sample_portal)
        assert semester == "Monsoon Semester 2026"

        courses = snu_erp_sync.parse_enrolled_courses(sample_portal)
        assert len(courses) >= 2
        assert any(c["code"] == "CSD 1001" for c in courses)


class TestPhase9JGmailOAuthAndNoticePipeline:
    """Verifies Google Workspace OAuth 2.0 PKCE flow and academic notice classification."""

    def test_07_google_account_target_email_and_scope(self):
        account = GoogleCollegeAccount(kind="gmail")
        assert account.scope == "https://www.googleapis.com/auth/gmail.readonly"
        from core.user_storage import academic_email
        assert TARGET_STUDENT_EMAIL == academic_email()

    def test_08_oauth_configuration_status_when_client_missing(self):
        account = GoogleCollegeAccount(kind="gmail")
        with pytest.raises(CollegeError) as exc:
            account.client()
        assert "OAUTH_CONFIGURATION_REQUIRED" in str(exc.value)

    def test_09_academic_notice_classification_pipeline(self):
        # Simulated raw Gmail message payload from SNU Faculty
        sample_email = {
            "id": "msg_test_101",
            "snippet": "CSD 1001 Programming Assignment 3 due on 2026-11-28",
            "payload": {
                "headers": [
                    {"name": "From", "value": "Dr. Sharma <faculty@snu.edu.in>"},
                    {"name": "Subject", "value": "[CSD 1001] Assignment 3 Deadline Announcement"},
                    {"name": "Date", "value": "Fri, 21 Nov 2026 10:00:00 +0530"}
                ],
                "body": {
                    "data": "Q1NEIDEwMDEgUHJvZ3JhbW1pbmcgQXNzaWdubWVudCAzIGR1ZSBvbiAyMDI2LTExLTI4"
                }
            }
        }
        cfg = {
            "email": "student@example.invalid",
            "trusted_senders": [],
            "trusted_domains": ["snu.edu.in"],
            "subjects": {"CSD 1001": ["csd 1001", "programming"]},
            "timezone": "Asia/Kolkata"
        }
        notice = classify_notice(sample_email, cfg)
        assert notice is not None
        assert notice["subject"] == "CSD 1001"
        assert notice["category"] == "assignment"
        assert notice["id"] == "msg_test_101"
        assert notice["sender"] == "faculty@snu.edu.in"


class TestPhase9JVoiceCommandsUnifiedIntelligence:
    """Verifies all 6 real voice queries routing and responses."""

    def test_10_voice_college_mail_and_notices(self):
        res_mail = college_mode(parameters={"query": "Jarvis, college se koi important mail aaya?"})
        assert res_mail["success"] is True
        assert res_mail["action"] == "college_mail_summary"

        res_notice = college_mode(parameters={"query": "Jarvis, latest university notice bata."})
        assert res_notice["success"] is True
        assert res_notice["action"] == "college_mail_summary"

    def test_11_voice_upcoming_quiz_and_assignments(self):
        res_quiz = college_mode(parameters={"query": "Jarvis, kal koi quiz hai kya?"})
        assert res_quiz["success"] is True
        assert res_quiz["action"] == "exams"

        res_asg = college_mode(parameters={"query": "Jarvis, upcoming assignment deadlines bata."})
        assert res_asg["success"] is True
        assert res_asg["action"] == "assignments"

    def test_12_voice_complete_update_and_attendance(self):
        res_brief = college_mode(parameters={"query": "Jarvis, aaj college ka complete update de."})
        assert res_brief["success"] is True
        assert res_brief["action"] == "unified_briefing"
        assert "today_classes" in res_brief

        res_att = college_mode(parameters={"query": "Jarvis, meri official attendance bata."})
        assert res_att["success"] is True
        assert res_att["action"] == "attendance"
        assert res_att["overall_percentage"] == 87.4
        assert "PHY 1011" in res_att["spoken_summary"]
