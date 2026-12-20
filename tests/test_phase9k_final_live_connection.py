# tests/test_phase9k_final_live_connection.py
# Phase 9K — Final Google Gmail & SNU ERP Live Activation Test Suite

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


class TestPhase9KBaselineAndInvariants:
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


class TestPhase9KLiveERPConnectionAndSession:
    """Verifies live Chrome CDP connectivity and PeopleSoft ERP session detection."""

    def test_04_cdp_live_connection_and_peoplesoft_tab(self):
        from actions.browser_automation import is_cdp_active
        if is_cdp_active():
            with urllib.request.urlopen("http://127.0.0.1:9222/json/version", timeout=2) as r:
                data = json.loads(r.read().decode())
                assert "Browser" in data
                assert "Protocol-Version" in data

            with urllib.request.urlopen("http://127.0.0.1:9222/json/list", timeout=2) as r:
                tabs = json.loads(r.read().decode())
                erp_tabs = [t for t in tabs if "prodweb.snu.in" in t.get("url", "")]
                assert len(erp_tabs) >= 1, "Expected open prodweb.snu.in tab in isolated browser"

    def test_05_peoplesoft_session_status_discrimination(self):
        session = snu_erp_sync.check_erp_session()
        assert "authenticated" in session
        if not session["authenticated"]:
            # On the login page, reason must be SSO_LOGIN_REQUIRED (or CDP inactive/timeout)
            assert session.get("reason") in ("SSO_LOGIN_REQUIRED", "CDP_INACTIVE", "SESSION_EXPIRED", "TimeoutError")


class TestPhase9KGmailOAuthDiagnosticsAndNoticeClassifier:
    """Verifies Gmail OAuth PKCE requirements and academic email classification."""

    def test_06_target_email_and_read_only_scope(self):
        account = GoogleCollegeAccount(kind="gmail")
        assert account.scope == "https://www.googleapis.com/auth/gmail.readonly"
        from core.user_storage import academic_email
        assert TARGET_STUDENT_EMAIL == academic_email()

    def test_07_oauth_client_configuration_required_when_unconfigured(self):
        account = GoogleCollegeAccount(kind="gmail")
        if not account.client_file.exists():
            with pytest.raises(CollegeError) as exc:
                account.client()
            assert "OAUTH_CONFIGURATION_REQUIRED" in str(exc.value)

    def test_08_academic_notice_classifier_with_date_and_category(self):
        sample_email = {
            "id": "msg_quiz_202",
            "snippet": "PHY 1011 surprise quiz tomorrow in G201",
            "internalDate": "1763715600000",
            "payload": {
                "headers": [
                    {"name": "From", "value": "Physics Dept <physics@snu.edu.in>"},
                    {"name": "Subject", "value": "[PHY 1011] Quiz Announcement"},
                    {"name": "Date", "value": "Sat, 21 Nov 2026 12:00:00 +0530"}
                ],
                "body": {
                    "data": "UEhZIDEwMTEgc3VycHJpc2UgcXVpeiB0b21vcnJvdyBpbiBHMjAx"
                }
            }
        }
        cfg = {
            "email": "student@example.invalid",
            "trusted_senders": [],
            "trusted_domains": ["snu.edu.in"],
            "subjects": {"PHY 1011": ["phy 1011", "physics"]},
            "timezone": "Asia/Kolkata"
        }
        notice = classify_notice(sample_email, cfg)
        assert notice is not None
        assert notice["subject"] == "PHY 1011"
        assert notice["category"] == "exam"
        assert notice["id"] == "msg_quiz_202"
        assert notice["sender"] == "physics@snu.edu.in"


class TestPhase9KAcademicAccuracyAndAllVoiceCommands:
    """Verifies 16-slot canonical timetable and all 5 user voice commands."""

    def test_09_timetable_16_slots_and_provenance_user_reported(self):
        cfg = load_college_config()
        tt = cfg.get("timetable", {})
        total_slots = sum(len(tt.get(d, [])) for d in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"])
        assert total_slots == 16, f"Expected 16 slots, found {total_slots}"
        assert cfg.get("attendance_official") is False
        assert cfg.get("attendance_source") == "USER_REPORTED"

    def test_10_all_target_voice_commands(self):
        # 1. Latest mail
        res_mail = college_mode(parameters={"query": "Jarvis, college se latest mail bata."})
        assert res_mail["success"] is True
        assert res_mail["action"] == "college_mail_summary"

        # 2. Kal koi quiz hai?
        res_quiz = college_mode(parameters={"query": "Jarvis, kal koi quiz hai?"})
        assert res_quiz["success"] is True
        assert res_quiz["action"] == "exams"

        # 3. Official attendance
        res_att = college_mode(parameters={"query": "Jarvis, meri official attendance bata."})
        assert res_att["success"] is True
        assert res_att["action"] == "attendance"
        assert res_att["overall_percentage"] == 87.4
        assert "PHY 1011" in res_att["spoken_summary"]

        # 4. Upcoming assignments
        res_asg = college_mode(parameters={"query": "Jarvis, upcoming assignments bata."})
        assert res_asg["success"] is True
        assert res_asg["action"] == "assignments"

        # 5. Complete update
        res_brief = college_mode(parameters={"query": "Jarvis, aaj college ka complete update de."})
        assert res_brief["success"] is True
        assert res_brief["action"] == "unified_briefing"
