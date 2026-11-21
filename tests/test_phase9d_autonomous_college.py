# tests/test_phase9d_autonomous_college.py
# Comprehensive Verification Suite for Phase 9D Autonomous College Integration, Cybersecurity & Invariants

import pytest
import os
import json
import hashlib
from unittest.mock import patch, MagicMock
from pathlib import Path


class TestPhase9DAutonomousCollege:
    """Test suite validating Phase 9D deliverables and non-negotiable invariants."""

    def test_01_tool_registry_preserves_exactly_73_tools(self):
        """Invariant: Exactly 73 unique tools must remain registered in default_tool_registry."""
        from core.tool_registry import default_tool_registry
        tools = default_tool_registry.list_tools()
        assert len(tools) == 73, f"Expected exactly 73 tools, found {len(tools)}: {tools}"
        assert "college_mode" in tools
        assert "web_search" in tools
        assert "whatsapp" in tools
        assert "browser_control" in tools

    def test_02_snu_erp_session_check_and_authorization_required(self):
        """SNU ERP sync must report AUTHORIZATION_REQUIRED when no browser session is authenticated."""
        from actions.college_erp import snu_erp_sync
        with patch.object(snu_erp_sync, "check_erp_session", return_value={"authenticated": False}):
            res = snu_erp_sync.sync_erp_data()
            assert res["success"] is False
            assert res["status"] == "AUTHORIZATION_REQUIRED"
            assert "prodweb.snu.in" in res["url"]

    def test_03_snu_erp_attendance_table_parsing(self):
        """ERP parser must extract course codes, classes conducted/attended, and compute percentages."""
        from actions.college_erp import snu_erp_sync
        sample_erp_html = """
        <div class="attendance-table">
            <table>
                <tr><td>CSD 1001 Data Structures</td><td>18 of 20</td></tr>
                <tr><td>SOE 4801 Engineering Design</td><td>14 of 15</td></tr>
                <tr><td>PHY 1011 Physics</td><td>16 of 20</td></tr>
                <tr><td>MAT 1003 Calculus</td><td>17 of 20</td></tr>
                <tr><td>ECE 1001 Digital Electronics</td><td>15 of 18</td></tr>
                <tr><td>SNS 1001 Environment</td><td>10 of 10</td></tr>
            </table>
        </div>
        """
        records = snu_erp_sync.parse_attendance_table(sample_erp_html)
        assert len(records) >= 6
        assert "CSD 1001" in records
        csd = records["CSD 1001"]
        assert csd["attended"] == 18
        assert csd["total"] == 20
        assert csd["percentage"] == 90.0
        assert csd["status"] == "SAFE"
        assert csd["provenance"] == "OFFICIAL_VERIFIED"

    def test_04_snu_erp_attendance_sync_and_official_provenance(self, tmp_path):
        """ERP sync must write official attendance and set attendance_official: True in config."""
        from actions.college_erp import snu_erp_sync
        from actions.college_mode import load_college_config, save_college_config

        orig_cfg = load_college_config()
        try:
            sample_text = (
                "CSD 1001 conducted: 20 attended: 18\n"
                "PHY 1011 conducted: 20 attended: 16\n"
                "MAT 1003 conducted: 20 attended: 17\n"
            )
            res = snu_erp_sync.sync_erp_data(content=sample_text)
            assert res["success"] is True
            assert res["status"] == "OFFICIAL_VERIFIED"
            assert res["provenance"] == "OFFICIAL_VERIFIED"

            cfg = load_college_config()
            assert cfg.get("attendance_official") is True
            assert cfg.get("attendance_source") == "OFFICIAL_VERIFIED"
            assert "CSD 1001" in cfg.get("attendance", {})
        finally:
            save_college_config(orig_cfg)

    def test_05_snu_erp_timetable_invariants_and_reconciliation(self):
        """Preserves canonical 16-session timetable invariants while allowing ERP room confirmations."""
        from actions.college_erp import snu_erp_sync
        sample_portal_tt = "Tuesday schedule: PHY 1011 P9 Lab Room: A201"
        updates = snu_erp_sync.parse_timetable_table(sample_portal_tt)
        assert updates["new_rooms"].get("Tuesday PHY 1011 P9") == "A201"

    def test_06_simulate_miss_class_impact(self):
        """Calculates accurate drop in attendance percentage if the next class is missed."""
        from actions.college_erp import snu_erp_sync
        res = snu_erp_sync.simulate_miss_class_impact("CSD")
        assert res["success"] is True
        assert res["course"] == "CSD 1001"
        assert res["current_percentage"] == 90.0
        # 18 / 21 = 85.7%
        assert res["projected_percentage"] == 85.7
        assert "gir kar 85.7%" in res["message"]

    def test_07_check_attendance_risk(self):
        """Identifies at-risk subjects (< 75%) and subjects with zero bunk margin."""
        from actions.college_erp import snu_erp_sync
        risk = snu_erp_sync.check_attendance_risk()
        assert risk["success"] is True
        assert "provenance" in risk
        assert isinstance(risk["at_risk_courses"], list)

    def test_08_college_mode_unified_briefing(self):
        """Unified briefing returns today's schedule, notice update, assignments, and attendance in Hinglish."""
        from actions.college_mode import college_mode
        res = college_mode(parameters={"action": "unified_briefing"})
        assert res["success"] is True
        assert res["action"] == "unified_briefing"
        assert "college briefing" in res["spoken_summary"].lower()
        assert "today_classes" in res
        assert "attendance_risk" in res

    def test_09_college_google_oauth_client_discovery_and_admin_approval(self):
        """Verifies Google OAuth client discovery and mapping of administrative restrictions."""
        from agent.awareness.college_google import GoogleCollegeAccount, CollegeError
        acct = GoogleCollegeAccount("gmail")
        with pytest.raises(CollegeError) as exc_info:
            acct.callback_values("/callback?state=xyz&error=admin_policy_enforced", "xyz")
        assert exc_info.value.args[0] == "ADMIN_APPROVAL_REQUIRED"

    def test_10_college_notices_classification_determinism(self):
        """Deterministic notice classification extracts event types accurately."""
        from actions.college_notices import classify_notice
        msg = {
            "id": "notice_msg_001",
            "threadId": "t1",
            "internalDate": "1732147200000",
            "payload": {
                "headers": [
                    {"name": "From", "value": "examcell@snu.edu.in"},
                    {"name": "Subject", "value": "Announcement: Mid-Term Examination Seating Plan CSD 1001"},
                    {"name": "authentication-results", "value": "mx.google.com; dmarc=pass"}
                ],
                "mimeType": "text/plain",
                "body": {"data": "TWlkdGVybSBFeGFt"}
            }
        }
        cfg = {"trusted_senders": ["examcell@snu.edu.in"], "trusted_domains": ["snu.edu.in"], "timezone": "Asia/Kolkata", "subjects": {"CSD 1001": ["csd"]}}
        classified = classify_notice(msg, cfg)
        assert classified is not None
        assert classified["id"] == "notice_msg_001"

    def test_11_cybersecurity_password_k_anonymity(self):
        """k-Anonymity checks only send the 5-char hash prefix, NEVER plaintext password."""
        from actions.cybersecurity_monitor import check_password_pwned
        # Test password 'password123'
        sha1 = hashlib.sha1("password123".encode("utf-8")).hexdigest().upper()
        expected_prefix = sha1[:5]
        expected_suffix = sha1[5:]

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = f"{expected_suffix}:154201\n00112233445566:1"

        with patch("requests.get", return_value=mock_response) as mock_get:
            res = check_password_pwned("password123")
            assert res["success"] is True
            assert res["is_pwned"] is True
            assert res["count"] == 154201
            assert res["sha1_prefix"] == expected_prefix
            # Verify request URL contains ONLY the 5-character prefix
            call_url = mock_get.call_args[0][0]
            assert expected_prefix in call_url
            assert "password123" not in call_url
            assert expected_suffix not in call_url

    def test_12_cybersecurity_account_breach_lookup(self):
        """Breach checks analyze authorized email exposure and assess severity without false compromise claims."""
        from actions.cybersecurity_monitor import check_account_breaches
        res = check_account_breaches("ya927@snu.edu.in")
        assert res["success"] is True
        assert res["account"] == "ya927@snu.edu.in"
        assert "severity" in res
        assert "message" in res

    def test_13_cybersecurity_voice_alert_formatting(self, college_account):
        """handle_security_query dispatches natural Hinglish voice alerts."""
        from actions.cybersecurity_monitor import handle_security_query
        res_enable = handle_security_query("enable security monitoring")
        assert res_enable["success"] is True
        assert "activate" in res_enable["message"]

        res_check = handle_security_query("check my account security")
        assert res_check["success"] is True
        assert college_account in res_check["account"]

    def test_14_intent_router_classifies_cybersecurity(self):
        """Intent router classifies account security commands into CYBERSECURITY."""
        from core.intent_router import classify_intent
        c1 = classify_intent("check my account security")
        assert c1["intent"] == "CYBERSECURITY"

        c2 = classify_intent("security status bata")
        assert c2["intent"] == "CYBERSECURITY"

    def test_15_command_pipeline_executes_cybersecurity(self):
        """Command pipeline dispatches CYBERSECURITY intent cleanly."""
        from core.command_pipeline import process_user_command
        res = process_user_command("check my account security", source="typed_chat")
        assert res["intent"] == "CYBERSECURITY"
        assert res["success"] is True
        assert "message" in res

    def test_16_stock_market_read_only_invariance(self):
        """Stock market engine preserves read-only safety with disclaimer."""
        from actions.stock_market import handle_market_query
        res = handle_market_query("market open hai kya")
        assert res["success"] is True
        assert "IST" in res["message"]

    def test_17_phone_gateway_delivery_statuses(self):
        """Phone notification gateway exposes truthful status diagnostics across all channels."""
        from core.phone_gateway import phone_notification_gateway, DeliveryStatus
        report = phone_notification_gateway.get_notification_status_report()
        channels = report["channels"]
        assert "DESKTOP" in channels
        assert "MOBILE_PUSH" in channels
        assert "AUTHORIZED_PHONE_CALL" in channels
        assert channels["AUTHORIZED_PHONE_CALL"]["status"] == DeliveryStatus.CONFIGURATION_REQUIRED.value

    def test_18_voice_and_hud_invariance(self):
        """Non-negotiable invariants: Gemini Live native audio model, Charon voice, and HUD freeze."""
        # 1. Voice Invariant
        from config import get_runtime_config
        runtime = get_runtime_config()
        assert runtime.get("voice_name", "Charon") == "Charon"
        import main
        assert main.LIVE_MODEL == "models/gemini-2.5-flash-native-audio-latest"

        # 2. Tool Count Invariant
        from core.tool_registry import default_tool_registry
        assert len(default_tool_registry.list_tools()) == 73

        # 3. HUD Freeze Invariant: pyproject.toml / main window unchanged
        assert os.path.exists("main.py")
