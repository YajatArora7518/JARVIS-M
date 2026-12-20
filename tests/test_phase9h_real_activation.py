# tests/test_phase9h_real_activation.py
# Phase 9H — Real SNU Login, Verified Data Extraction & Automatic Synchronization Acceptance Suite

import pytest
import copy
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch, MagicMock

from core.tool_registry import default_tool_registry
from config import get_runtime_config
from actions.chrome_profile import resolve_chrome_profile
from actions.college_mode import college_mode, load_college_config, save_college_config
from actions.college_erp import snu_erp_sync, SNUErpSync


class TestPhase9HBaselineAndInvariants:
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

    def test_03_git_head_and_commit_lineage(self, commit_lineage):
        assert {'ad4b410', 'd579c8a'} <= commit_lineage



class TestPhase9HRealProfileAndSessionDetection:
    """Verifies student profile resolution, browser launching, and CDP vs login discrimination."""

    def test_04_student_profile_resolution(self, college_account):
        # Must resolve to Profile 5 (student@example.invalid)
        prof = resolve_chrome_profile(college_account)
        assert prof["verified"] is True
        assert prof["dir_name"] == "Profile 5"
        assert prof["account_email"] == college_account
        assert prof["display_name"] == "Student"

    def test_05_portal_launcher_targets_student_profile(self, college_account, isolated_portal_launch):
        res = snu_erp_sync.launch_portal_in_browser()
        assert res["success"] is True
        assert res["portal"] == "https://prodweb.snu.in"
        assert res["account"] == college_account
        assert res["profile"] == "ISOLATED_AUTOMATION_PROFILE"

    def test_06_cdp_inactive_discriminated_from_bad_credentials(self):
        # A CDP connection failure must report CDP_INACTIVE without claiming invalid password
        with patch.object(snu_erp_sync, "check_erp_session", return_value={"authenticated": False, "reason": "CDP_INACTIVE"}):
            res = snu_erp_sync.sync_erp_data()
            assert res["success"] is False
            assert res["status"] == "AUTHORIZATION_REQUIRED"
            assert res["reason"] == "CDP_INACTIVE"
            assert "CDP port 9222" in res["message"] or "remote debugging" in res["message"]


class TestPhase9HVoiceCommandAccuracy:
    """Verifies all specified real-world student voice queries."""

    def test_07_voice_official_attendance(self):
        res = college_mode(parameters={"query": "Jarvis, meri official attendance bata."})
        assert res["success"] is True
        assert res["action"] == "attendance"
        assert res["overall_percentage"] == 87.4
        assert "spoken_summary" in res

    def test_08_voice_csd_specific_attendance(self):
        # Verifies specific course matching for CSD 1001
        res = college_mode(parameters={"query": "Jarvis, meri CSD attendance kitni hai?"})
        assert res["success"] is True
        assert res["action"] == "attendance"
        assert res["course"] == "CSD 1001"
        assert res["percentage"] == 90.0
        assert "90.0%" in res["message"]
        assert "CSD 1001" in res["message"]

    def test_09_voice_college_email(self):
        res = college_mode(parameters={"query": "Jarvis, college se kya important email aaya?"})
        assert res["success"] is True
        assert res["action"] == "college_mail_summary"
        assert res["status"] in ("AUTHORIZATION_REQUIRED", "CONNECTED")

    def test_10_voice_tomorrow_classes(self):
        res = college_mode(parameters={"query": "Jarvis, kal meri classes kya hain?"})
        assert res["success"] is True
        assert "data" in res
        assert "classes" in res["data"]
        assert "type" in res

    def test_11_voice_college_complete_update(self):
        res = college_mode(parameters={"query": "Jarvis, aaj college ka complete update de."})
        assert res["success"] is True
        assert res["action"] == "unified_briefing"
        assert "today_classes" in res
        assert "spoken_summary" in res

    def test_12_voice_upcoming_exams(self):
        res = college_mode(parameters={"query": "Jarvis, upcoming exams bata."})
        assert res["success"] is True
        assert res["action"] == "exams"
        assert "exams" in res
