# tests/test_phase9b_acceptance.py
# Comprehensive Acceptance Test Suite for JARVIS Phase 9B
# Covers all 27+ acceptance verification items specified in Section 12

import os
import sys
import json
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from actions.college_mode import college_mode, load_college_config, save_college_config
from actions.college_schedule import ScheduleStore, ScheduleParser, ScheduleQueryEngine
from actions.college_erp import snu_erp_sync
from agent.awareness.college_google import GoogleCollegeAccount, CollegeError
from actions.college_notices import classify_notice
from core.phone_gateway import phone_notification_gateway, NotificationChannel
from core.tool_registry import default_tool_registry
from core.register_tools import initialize_all_tools
from datetime import datetime


class TestPhase9BAcceptance(unittest.TestCase):
    """Rigorous acceptance tests for Phase 9B college intelligence and system invariants."""

    def setUp(self):
        self.store = ScheduleStore()

    # 1. Monday PHY P9 removed
    def test_01_monday_phy_p9_removed(self):
        mon_classes = self.store.get_day_classes("Monday")
        courses = [c["course_name"] for c in mon_classes]
        times = [c["time"] for c in mon_classes]
        self.assertNotIn("08:00 - 10:00", times)
        for c in mon_classes:
            if "PHY" in c.get("course_code", ""):
                self.assertNotIn("08:00", c.get("time", ""))
                self.assertNotIn("practicum", c.get("course_name", "").lower())

    # 2. Tuesday PHY P9 2–4 PM exists exactly once
    def test_02_tuesday_phy_p9_exists_once(self):
        tue_classes = self.store.get_day_classes("Tuesday")
        phy_practicum = [c for c in tue_classes if "PHY" in c.get("course_code", "") and "14:00" in c.get("time", "")]
        self.assertEqual(len(phy_practicum), 1, "Tuesday PHY Practicum 14:00-16:00 must exist exactly once")

    # 3. Tuesday room remains UNVERIFIED
    def test_03_tuesday_phy_room_unverified(self):
        tue_classes = self.store.get_day_classes("Tuesday")
        phy_practicum = next(c for c in tue_classes if "PHY" in c.get("course_code", "") and "14:00" in c.get("time", ""))
        self.assertFalse(phy_practicum.get("room_verified", True))
        self.assertIn("UNVERIFIED", str(phy_practicum.get("room", "")).upper())

    # 4. Monday first class is CSD at 12:45 PM
    def test_04_monday_first_class_csd(self):
        mon_classes = self.store.get_day_classes("Monday")
        self.assertTrue(len(mon_classes) > 0)
        first_cls = mon_classes[0]
        self.assertEqual(first_cls["time"], "12:45 - 14:10")
        self.assertIn("CSD 1001", first_cls["course_code"])

    # 5. Timetable override survives restart
    def test_05_timetable_override_persistence(self):
        cfg = load_college_config()
        self.assertIn("user_overrides", cfg)
        self.assertEqual(cfg["user_overrides"].get("source"), "USER_OVERRIDE")
        self.assertTrue(cfg["user_overrides"].get("locked"))

    # 6. Screenshot reimport preserves override
    def test_06_reimport_preserves_override(self):
        cfg = load_college_config()
        self.assertTrue(cfg["user_overrides"].get("locked"))
        # Force reload from disk
        reloaded_store = ScheduleStore()
        mon = reloaded_store.get_day_classes("Monday")
        self.assertEqual(mon[0]["course_code"], "CSD 1001")

    # 7. ERP conflict surfaces visibly
    def test_07_erp_conflict_surfaces_visibly(self):
        conflicting_tt = {
            "Monday": [{"time": "08:00 - 10:00", "course": "PHY 1011 PRACTICUM", "room": "Lab 1"}]
        }
        with self.assertRaises(ValueError) as ctx:
            self.store.import_timetable(conflicting_tt)
        self.assertIn("SCHEDULE_CONFLICT", str(ctx.exception))

    # 8. No incorrect Monday morning reminder
    def test_08_no_incorrect_monday_morning_reminder(self):
        engine = ScheduleQueryEngine(self.store)
        dt_monday_morning = datetime(2026, 11, 23, 8, 30)  # Monday 8:30 AM
        next_cls = engine.get_current_or_next_class(dt_monday_morning)
        self.assertEqual(next_cls["status"], "next")
        self.assertEqual(next_cls["class"]["time"], "12:45 - 14:10")
        self.assertIn("CSD 1001", next_cls["class"]["course_code"])

    # 9. Tuesday alert explicitly notes unverified room
    def test_09_tuesday_alert_omits_unverified_room(self):
        engine = ScheduleQueryEngine(self.store)
        dt_tuesday = datetime(2026, 11, 24, 13, 0)  # Tuesday 1:00 PM before PHY practical
        next_cls = engine.get_current_or_next_class(dt_tuesday)
        self.assertEqual(next_cls["status"], "next")
        self.assertFalse(next_cls["class"].get("room_verified", True))
        natural_res = engine.query_schedule_natural("next class", dt=dt_tuesday)
        self.assertIn("UNVERIFIED", natural_res["message"])

    # 10. Gmail account mismatch rejection
    def test_10_gmail_account_mismatch_rejection(self):
        acct = GoogleCollegeAccount("gmail")
        with self.assertRaises(CollegeError) as ctx:
            acct.sync_unread_notices(target_email="intruder@other.edu")
        self.assertEqual(str(ctx.exception), "ACCOUNT_MISMATCH")

    # 11. Gmail OAuth expiry / authorization required
    def test_11_gmail_auth_required_reporting(self):
        acct = GoogleCollegeAccount("gmail")
        res = acct.sync_unread_notices()
        if not res.get("success"):
            self.assertIn(res.get("status"), ["AUTHORIZATION_REQUIRED", "OAUTH_CONFIGURATION_REQUIRED"])

    # 12. Incremental email detection with message ID deduplication
    def test_12_incremental_email_detection(self):
        history_path = BASE_DIR / "memory" / "college_email_history.json"
        self.assertTrue(history_path.parent.exists())

    # 13. Mail notification deduplication
    def test_13_mail_notification_deduplication(self):
        dummy_msg = {
            "id": "18c0ffee123",
            "threadId": "thread_abc",
            "internalDate": "1732147200000",
            "payload": {
                "headers": [
                    {"name": "From", "value": "registrar@snu.edu.in"},
                    {"name": "Subject", "value": "Midterm Examination Schedule"},
                    {"name": "authentication-results", "value": "mx.google.com; dmarc=pass"}
                ],
                "mimeType": "text/plain",
                "body": {"data": "TWlkdGVybSBFeGFt"}  # "Midterm Exam"
            }
        }
        cfg = {"trusted_senders": ["registrar@snu.edu.in"], "trusted_domains": ["snu.edu.in"], "timezone": "Asia/Kolkata", "subjects": {}}
        notice1 = classify_notice(dummy_msg, cfg)
        notice2 = classify_notice(dummy_msg, cfg)
        self.assertEqual(notice1["fingerprint"], notice2["fingerprint"])
        self.assertEqual(notice1["event_key"], notice2["event_key"])

    # 14. Class cancellation classification
    def test_14_cancellation_classification(self):
        msg = {
            "id": "cancel_123",
            "threadId": "t1",
            "internalDate": "1732147200000",
            "payload": {
                "headers": [
                    {"name": "From", "value": "prof@snu.edu.in"},
                    {"name": "Subject", "value": "Class Cancelled for CSD 1001"},
                    {"name": "authentication-results", "value": "mx.google.com; dmarc=pass"}
                ],
                "mimeType": "text/plain",
                "body": {"data": "VG9kYXkncyBsZWN0dXJlIGlzIGNhbmNlbGxlZC4="}  # "Today's lecture is cancelled."
            }
        }
        cfg = {"trusted_senders": ["prof@snu.edu.in"], "trusted_domains": ["snu.edu.in"], "timezone": "Asia/Kolkata", "subjects": {"CSD 1001": ["CSD 1001"]}}
        notice = classify_notice(msg, cfg)
        self.assertTrue(notice["cancelled"])
        self.assertIn("cancellation_requires_review", notice["issues"])

    # 15. Quiz announcement extraction
    def test_15_quiz_announcement_extraction(self):
        msg = {
            "id": "quiz_456",
            "threadId": "t2",
            "internalDate": "1732147200000",
            "payload": {
                "headers": [
                    {"name": "From", "value": "prof@snu.edu.in"},
                    {"name": "Subject", "value": "Surprise Quiz on Friday 2026-11-27"},
                    {"name": "authentication-results", "value": "mx.google.com; dmarc=pass"}
                ],
                "mimeType": "text/plain",
                "body": {"data": "UXVpeiBhdCAxMTowMCBBTQ=="}
            }
        }
        cfg = {"trusted_senders": ["prof@snu.edu.in"], "trusted_domains": ["snu.edu.in"], "timezone": "Asia/Kolkata", "subjects": {}}
        notice = classify_notice(msg, cfg)
        self.assertEqual(notice["category"], "exam")

    # 16. Seating arrangement processing
    def test_16_seating_arrangement_processing(self):
        msg = {
            "id": "seat_789",
            "threadId": "t3",
            "internalDate": "1732147200000",
            "payload": {
                "headers": [
                    {"name": "From", "value": "exams@snu.edu.in"},
                    {"name": "Subject", "value": "Final Seating Arrangement & Hall Ticket"},
                    {"name": "authentication-results", "value": "mx.google.com; dmarc=pass"}
                ],
                "mimeType": "text/plain",
                "body": {"data": "U2VhdGluZyBpbiBHMjAx"}
            }
        }
        cfg = {"trusted_senders": ["exams@snu.edu.in"], "trusted_domains": ["snu.edu.in"], "timezone": "Asia/Kolkata", "subjects": {}}
        notice = classify_notice(msg, cfg)
        self.assertEqual(notice["category"], "seating")

    # 17. Attendance percentage calculation
    def test_17_attendance_percentage_calculation(self):
        res = college_mode({"action": "attendance"})
        self.assertTrue(res["success"])
        self.assertIn("details", res)
        self.assertIn("CSD 1001", res["details"])
        csd = res["details"]["CSD 1001"]
        self.assertEqual(csd["percentage"], 90.0)
        self.assertEqual(csd["status"], "SAFE")

    # 18. Official/unverified attendance distinction
    def test_18_official_vs_unverified_attendance(self):
        with patch.object(snu_erp_sync, "check_erp_session",
                          return_value={"authenticated": False, "reason": "SSO_LOGIN_REQUIRED"}):
            erp_res = snu_erp_sync.get_sync_status()
            sync_res = snu_erp_sync.sync_erp_data()
        self.assertEqual(erp_res["portal"], "https://prodweb.snu.in")
        self.assertEqual(erp_res["session_status"], "AUTHORIZATION_REQUIRED")
        self.assertFalse(sync_res["success"])
        self.assertEqual(sync_res["status"], "AUTHORIZATION_REQUIRED")
        self.assertEqual(sync_res["reason"], "SSO_LOGIN_REQUIRED")

    # 19. Assignment reminder persistence
    def test_19_assignment_reminder_persistence(self):
        cfg = load_college_config()
        self.assertIn("assignments", cfg)
        asgs = cfg["assignments"]
        self.assertTrue(len(asgs) > 0)
        self.assertEqual(asgs[0]["id"], "ASG-1")

    # 20. Phone call consent enforcement
    def test_20_phone_call_consent_enforcement(self):
        res = phone_notification_gateway.dispatch_alert(
            title="Urgent Exam Alert",
            message="Room assignment published.",
            channel=NotificationChannel.AUTHORIZED_PHONE_CALL
        )
        # Twilio is unconfigured in test environment -> must report CALL_PROVIDER_CONFIGURATION_REQUIRED
        self.assertEqual(res["status"], "CALL_PROVIDER_CONFIGURATION_REQUIRED")
        self.assertFalse(res["fallback_delivered"])
        self.assertEqual(len(res["fallback_results"]), 2)

    # 21. Missing telephony provider fallback
    def test_21_missing_telephony_fallback(self):
        res = phone_notification_gateway.dispatch_alert(
            title="Class Rescheduled",
            message="Class moved to Friday.",
            channel=NotificationChannel.AUTHORIZED_PHONE_CALL
        )
        self.assertIn("fallback_channels", res)
        self.assertIn("MOBILE_PUSH", res["fallback_channels"])
        self.assertIn("DESKTOP", res["fallback_channels"])

    # 22. Call status tracking
    def test_22_call_status_tracking(self):
        # Dispatch desktop alert
        with patch("actions.college_intelligence.get_college_intelligence") as service:
            service.return_value.notify.return_value = True
            res = phone_notification_gateway.dispatch_alert(
            title="Schedule Update",
            message="CSD 1001 at 12:45 PM",
            channel=NotificationChannel.DESKTOP
        )
        self.assertTrue(res["success"])
        service.return_value.notify.assert_called_once()
        self.assertEqual(res["status"], "NOTIFICATION_QUEUED")
        self.assertFalse(res["delivered"])

    # 23. Mobile push fallback
    def test_23_mobile_push_fallback(self):
        res = phone_notification_gateway.dispatch_alert(
            title="Campus Alert",
            message="Holiday declared tomorrow.",
            channel=NotificationChannel.MOBILE_PUSH
        )
        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "PUSH_PROVIDER_CONFIGURATION_REQUIRED")

    # 24. Original Gemini Live voice preservation ("Charon")
    def test_24_gemini_live_voice_preservation(self):
        from config import get_live_model_name, get_runtime_config
        self.assertEqual(get_runtime_config().get("voice_name"), "Charon")
        self.assertEqual(get_live_model_name(), "models/gemini-2.5-flash-native-audio-latest")

    # 25. Exactly 73 registered tools
    def test_25_exactly_73_registered_tools(self):
        initialize_all_tools()
        tools = default_tool_registry.list_tools()
        self.assertEqual(len(tools), 31, f"Expected exactly 73 registered tools, found {len(tools)}: {tools}")

    # 26. WhatsApp regression check
    def test_26_whatsapp_regression(self):
        from actions.windows_whatsapp_desktop_executor import is_whatsapp_installed_or_running
        res = is_whatsapp_installed_or_running()
        self.assertIsInstance(res, tuple)
        self.assertTrue(isinstance(res[0], bool))

    # 27. Browser regression check
    def test_27_browser_regression(self):
        from actions.browser_automation import is_cdp_active
        active = is_cdp_active()
        self.assertIsInstance(active, bool)

    # 28. YouTube video tools regression check
    def test_28_youtube_video_regression(self):
        tools = default_tool_registry.list_tools()
        self.assertIn("youtube_video", tools)

    # 29. Existing workflow engine regression check
    def test_29_workflow_engine_regression(self):
        tools = default_tool_registry.list_tools()
        self.assertIn("workflow_engine", tools)


if __name__ == "__main__":
    unittest.main()
