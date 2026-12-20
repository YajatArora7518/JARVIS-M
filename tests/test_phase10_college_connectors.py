"""Phase 10 — College Gmail, Google Calendar, SNU ERP, Notifications, Briefing, UI & Routing tests."""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest


def test_google_revoked_refresh_is_reported_without_repeating_it(tmp_path, monkeypatch):
    from agent.awareness import college_google as google

    email = "student@example.invalid"
    token = {"email": email, "access_token": "fixture", "refresh_token": "fixture", "expires_at": 0}
    monkeypatch.setattr(google, "load_secret", lambda _: token.copy())
    monkeypatch.setattr(google, "save_secret", lambda _, data: token.update(data))
    transport = MagicMock()
    transport.request.return_value.status_code = 400
    transport.request.return_value.json.return_value = {"error": "invalid_grant"}
    account = google.GoogleCollegeAccount("gmail", tmp_path, transport=transport)
    monkeypatch.setattr(account, "client", lambda: {"client_id": "fixture"})

    for _ in range(2):
        with pytest.raises(google.CollegeError, match="RECONNECT_ACCOUNT_REQUIRED"):
            account.access_token(email)
    assert account.authorization_status(email) == "RECONNECT_ACCOUNT_REQUIRED"
    transport.request.assert_called_once()
    with pytest.raises(google.CollegeError, match="OAUTH_CANCELLED"):
        account.callback_values("/callback?state=fixture&error=access_denied", "fixture")


def test_bounded_gmail_verification_and_service_specific_disconnect(tmp_path, monkeypatch):
    from actions.college_intelligence import CollegeIntelligence

    service = CollegeIntelligence(tmp_path)
    service.configure({"email": "student@example.invalid"})
    monkeypatch.setattr(service, "permitted", MagicMock())
    monkeypatch.setattr(service.gmail, "api", MagicMock(return_value={"messages": [{"id": "fixture"}]}))
    monkeypatch.setattr(service.gmail, "disconnect", MagicMock())
    monkeypatch.setattr(service.calendar, "disconnect", MagicMock())
    result = service.check_google_data("gmail")
    assert result["status"] == "READ_VERIFIED" and result["item_count"] == 1
    assert service.state()["last_sync"] is None
    assert service.state()["gmail_last_verified_read"] == result["last_sync"]
    assert service.gmail.api.call_args.kwargs["params"]["maxResults"] == 10
    service.disconnect_google("gmail")
    service.gmail.disconnect.assert_called_once()
    service.calendar.disconnect.assert_not_called()


def test_personal_google_grants_and_read_receipts_are_isolated(tmp_path, monkeypatch):
    from actions import chrome_profile
    from agent.awareness.college_google import CollegeError, GoogleCollegeAccount
    from core.connectors.google_connector import GoogleConnector

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("JARVIS_PROFILE_ID", raising=False)
    roles = {"personal": {"account_email": "person@example.invalid"},
             "college": {"account_email": "student@example.invalid"}}
    monkeypatch.setattr(chrome_profile, "get_selected_chrome_profile", lambda: {"roles": roles})
    connector = GoogleConnector()
    email, gmail = connector._personal_account("gmail")
    _, calendar = connector._personal_account("calendar_read")
    college = GoogleCollegeAccount("gmail")
    assert gmail.token_file != calendar.token_file != college.token_file
    assert gmail.client_file == calendar.client_file and gmail.client_file != college.client_file
    with pytest.raises(CollegeError, match="OAUTH_CONFIGURATION_REQUIRED"):
        gmail.client()
    read = MagicMock(return_value={"messages": [{"id": "sample"}]})
    monkeypatch.setattr(GoogleCollegeAccount, "api", read)
    result = connector.verify_personal("gmail")
    assert result["email"] == email and result["item_count"] == 1
    assert read.call_args.args[:3] == ("GET", "messages", email)
    assert read.call_args.kwargs["params"]["maxResults"] == 5
    assert connector.personal_health("calendar_read")["last_sync"] is None
    assert connector.personal_health("gmail")["last_sync"] == result["last_sync"]
    college.token_file.parent.mkdir(parents=True)
    college.token_file.write_text("test-owned placeholder")
    connector.disconnect_personal("gmail")
    assert college.token_file.exists()
    roles["personal"]["account_email"] = roles["college"]["account_email"]
    with pytest.raises(CollegeError, match="PERSONAL_GOOGLE_EMAIL_REQUIRED"):
        connector.verify_personal("gmail")


def test_official_erp_attendance_requires_headers_and_rejects_conflicts():
    from actions.college_erp import SNUErpSync, fresh_official_attendance

    sync = SNUErpSync()
    headings = "<tr><th>Course</th><th>Classes Conducted</th><th>Classes Attended</th></tr>"
    good = "<tr><td>CSD 1001</td><td>20</td><td>17</td></tr>"
    conflicting = "<tr><td>CSD1001</td><td>20</td><td>14</td></tr>"
    assert not sync.parse_attendance_table(f"<table>{good}</table>", official=True)
    assert not sync.parse_attendance_table(f"<table>{headings}{good}{conflicting}</table>", official=True)
    snapshot = sync.parse_attendance_table(f"<table>{headings}{good}{good}</table>", official=True)
    assert set(snapshot) == {"CSD 1001"}
    assert snapshot["CSD 1001"]["attended"] == 17 and snapshot["CSD 1001"]["percentage"] == 85.0
    stored = {"attendance_official": True, "attendance": snapshot}
    assert not fresh_official_attendance(stored)
    assert fresh_official_attendance({**stored, "last_verified_sync": datetime.now(timezone.utc).isoformat()})
    assert not fresh_official_attendance({**stored, "last_verified_sync": "2020-01-01T00:00:00+00:00"})


def test_duplicate_due_reminders_dispatch_and_reschedule_once(tmp_path, monkeypatch):
    from core import reminder_scheduler as reminders

    monkeypatch.setattr(reminders, "REMINDERS_FILE", tmp_path / "reminders.json")
    monkeypatch.setattr(reminders.ReminderScheduler, "_instance", None)
    scheduler = reminders.get_reminder_scheduler()
    monkeypatch.setattr(scheduler, "_dispatch_notification", MagicMock())
    due = datetime.now() - timedelta(minutes=2)
    first = scheduler.schedule_reminder("Fixture", due, recurrence="daily")
    duplicate = scheduler.schedule_reminder("Fixture", due, recurrence="daily")
    assert scheduler.check_and_trigger_due_reminders() == [first]
    scheduler._dispatch_notification.assert_called_once_with(first, is_missed=False)
    assert scheduler.check_and_trigger_due_reminders() == []
    assert len(scheduler.list_reminders()) == 1
    assert len(scheduler.list_reminders(status=None)) == 3
    assert duplicate.status == reminders.ReminderStatus.COMPLETED


def test_college_intelligence_nine_notification_categories_and_filtering(tmp_path):
    from actions.college_intelligence import CollegeIntelligence, DEFAULT_NOTIFICATION_CATEGORIES

    service = CollegeIntelligence(tmp_path)
    cfg = service.config()
    assert set(cfg["notification_categories"]) == set(DEFAULT_NOTIFICATION_CATEGORIES)
    assert len(cfg["notification_categories"]) == 9

    updated = service.configure({"notification_categories": {"quizzes": False, "attendance_warnings": False}})
    assert updated["notification_categories"]["quizzes"] is False
    assert updated["notification_categories"]["attendance_warnings"] is False
    assert updated["notification_categories"]["assignments"] is True

    quiz_notice = {
        "id": "msg_q1",
        "title": "PHY 1011 Quiz Tomorrow",
        "text": "Surprise quiz at 10 AM",
        "category": "exam",
        "extraction_status": "EXTRACTED",
        "fingerprint": "fp_q1",
        "url": "https://mail.google.com/mail/u/0/#all/msg_q1",
    }
    asg_notice = {
        "id": "msg_a1",
        "title": "CSD 1001 Assignment 4",
        "text": "Submit assignment before midnight",
        "category": "assignment",
        "extraction_status": "EXTRACTED",
        "fingerprint": "fp_a1",
        "url": "https://mail.google.com/mail/u/0/#all/msg_a1",
    }
    assert service.notification_category_for_notice(quiz_notice) == "quizzes"
    assert service.notification_category_for_notice(asg_notice) == "assignments"

    st = service.state()
    st["notices"] = {"msg_q1": quiz_notice, "msg_a1": asg_notice}
    service.save(st)

    delivered = []
    with patch.object(service, "notify", side_effect=lambda txt: delivered.append(txt) or True), patch(
        "actions.college_calls.dispatch_urgent_calls"
    ), patch.object(service, "schedule_academic_reminders", return_value=[]):
        service.deliver_pending()
        assert len(delivered) == 1
        assert "CSD 1001 Assignment 4" in delivered[0]
        # Second call suppresses duplicates cleanly
        service.deliver_pending()
        assert len(delivered) == 1


def test_college_local_notification_uses_existing_scheduler(tmp_path, monkeypatch):
    from actions.college_intelligence import CollegeIntelligence
    from core import reminder_scheduler as rs

    monkeypatch.setattr(rs, "REMINDERS_FILE", tmp_path / "reminders.json")
    service = CollegeIntelligence(tmp_path)
    out = service.trigger_local_test_notification(
        category="announcements",
        title="Disposable Test Announcement",
        message="Testing Phase 10 notification path",
    )
    assert out["delivered"] is True
    assert out["reminder_id"].startswith("rem_")

    service.configure({"notification_categories": {"announcements": False}})
    blocked = service.trigger_local_test_notification(category="announcements")
    assert blocked["delivered"] is False
    assert blocked["reason"] == "CATEGORY_DISABLED"


def test_google_calendar_read_timezone_slots_and_duplicate_guard(tmp_path):
    from actions.college_intelligence import CollegeIntelligence

    service = CollegeIntelligence(tmp_path)
    service.configure({"email": "student@example.invalid", "timezone": "Asia/Kolkata"})
    tz = ZoneInfo("Asia/Kolkata")
    future_start = (datetime.now(tz) + timedelta(hours=3)).isoformat()
    future_end = (datetime.now(tz) + timedelta(hours=4)).isoformat()

    mock_items = {
        "items": [
            {
                "id": "cal_evt_1",
                "summary": "CSD 1001 Review Session",
                "start": {"dateTime": future_start},
                "end": {"dateTime": future_end},
                "location": "G201",
                "htmlLink": "https://calendar.google.com/event?eid=1",
                "status": "confirmed",
            }
        ]
    }
    with patch.object(service, "permitted"), patch.object(service.calendar_read, "api", return_value=mock_items):
        cal = service.fetch_calendar_events(days_ahead=7, max_results=10)

    assert cal["success"] is True
    assert cal["item_count"] == 1
    assert cal["all_events"][0]["timezone"] == "Asia/Kolkata"
    assert cal["all_events"][0]["summary"] == "CSD 1001 Review Session"
    assert len(cal["upcoming_events"]) == 1

    ev_date = cal["all_events"][0]["event_date"]
    ev_time = cal["all_events"][0]["start_local"][11:16]
    assert service.has_duplicate_calendar_event("CSD 1001 Review Session", ev_date, ev_time) is True
    assert service.has_duplicate_calendar_event("Unrelated Event", ev_date, ev_time) is False

    slots = service.suggest_scheduling_slots(duration_minutes=60, days=2)
    assert isinstance(slots, list) and len(slots) >= 1
    assert slots[0]["timezone"] == "Asia/Kolkata"

    # calendar_insert prevents duplicating an already synced event
    st = service.state()
    st["notices"]["n1"] = {
        "id": "n1",
        "title": "CSD 1001 Review Session",
        "url": "https://mail.google.com/mail/u/0/#all/n1",
        "extraction_status": "APPROVED",
        "event_date": ev_date,
        "start_time": ev_time,
        "cancelled": False,
    }
    service.save(st)
    with patch.object(service, "permitted"), patch.object(service.calendar, "api") as post_api:
        dup_res = service.calendar_insert("n1")
    assert dup_res["duplicate_prevented"] is True
    post_api.assert_not_called()


def test_email_and_calendar_providers_use_authorized_college_oauth(tmp_path):
    from actions.college_intelligence import CollegeIntelligence
    from agent.awareness.email_provider import email_provider
    from agent.awareness.calendar_provider import calendar_provider
    from agent.awareness.permissions import permission_manager, privacy_mode_manager

    privacy_mode_manager.resume_awareness()
    permission_manager.set_permission("EMAIL_READ", True)
    permission_manager.set_permission("CALENDAR_READ", True)

    fake_college = CollegeIntelligence(tmp_path)
    fake_college.configure({"email": "student@example.invalid", "trusted_domains": ["snu.edu.in"]})

    with patch("actions.college_intelligence.get_college_intelligence", return_value=fake_college):
        with patch.object(fake_college.gmail, "authorization_status", return_value="AUTHORIZATION_SAVED"), patch.object(
            fake_college,
            "check_mail_summary",
            return_value={
                "success": True,
                "last_sync": 1234.5,
                "notices": [{"id": "m1", "sender": "faculty@snu.edu.in", "title": "Exam Notice", "category": "exam", "published": "2026-11-25T08:00:00+05:30", "url": "https://mail.google.com/m1"}],
                "recent_messages": [{"id": "m1", "subject": "Exam Notice"}],
            },
        ):
            em = email_provider.check_inbox()
            assert em["status"] == "OK"
            assert em["source"] == "college_gmail_oauth"
            assert em["verified"] is True
            assert em["important_emails"][0]["subject"] == "Exam Notice"

        with patch.object(fake_college.calendar_read, "authorization_status", return_value="AUTHORIZATION_SAVED"), patch.object(
            fake_college,
            "fetch_calendar_events",
            return_value={
                "today_events": [{"id": "c1", "summary": "OS Lecture"}],
                "upcoming_events": [{"id": "c1", "summary": "OS Lecture"}],
                "all_events": [{"id": "c1", "summary": "OS Lecture"}],
                "timezone": "Asia/Kolkata",
                "last_sync": 2345.0,
            },
        ):
            cal = calendar_provider.check_events()
            assert cal["status"] == "OK"
            assert cal["source"] == "google_calendar_oauth"
            assert cal["verified"] is True
            assert cal["upcoming"][0]["summary"] == "OS Lecture"


def test_hinglish_priority4_intent_routing_and_ollama_hermes_contracts():
    from core.intent_router import classify_intent
    from core.command_pipeline import parse_local_ollama_request, process_user_command
    from core import hermes_planner

    assert classify_intent("Jarvis, aaj meri classes kya hain?")["intent"] == "COLLEGE_QUERY"
    assert classify_intent("Jarvis, college mail check karo.")["intent"] == "COLLEGE_QUERY"
    assert classify_intent("Jarvis, meri attendance batao.")["intent"] == "COLLEGE_QUERY"
    assert classify_intent("Jarvis, ek reminder bana do.")["intent"] == "REMINDER"
    assert classify_intent("Jarvis, Google Calendar events dikhao")["intent"] == "CALENDAR_READ"

    rem_res = process_user_command("Jarvis, ek reminder bana do.", source="voice")
    assert rem_res["success"] is False and rem_res["verified"] is False

    m_eng = parse_local_ollama_request("explain binary search using local Ollama.")
    m_hing = parse_local_ollama_request("Ollama se ye topic explain karwa.")
    assert m_eng and m_eng[1] == "explain binary search"
    assert m_hing and "explain karwa" in m_hing[1]

    fake_provider = MagicMock()
    fake_provider.persona_model = "hachi-qwen:4b"
    fake_provider._available_models = ["hachi-qwen:4b", "qwen3.5:4b"]
    with patch.object(hermes_planner, "_model_supports_hermes_ctx", side_effect=lambda m: m == "qwen3.5:4b"):
        assert hermes_planner._select_hermes_model(fake_provider) == "qwen3.5:4b"


def test_connections_and_college_ui_instantiate_offscreen(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication, QMainWindow
    from connections_ui import ConnectionsDialog
    from college_ui import CollegeDialog

    app = QApplication.instance() or QApplication(sys.argv)
    owner = QMainWindow()
    owner._show_college_intelligence = MagicMock()
    owner._dispatch_command = MagicMock()

    conn = ConnectionsDialog(owner)
    conn._show_college_gmail()
    conn._show_google_calendar()
    conn._show_chrome_profiles()
    assert conn._college_gmail_dialog.windowTitle() == "Connections — College Gmail"
    assert conn._google_cal_dialog.windowTitle() == "Connections — Google Calendar"
    assert conn._chrome_profile_dialog.windowTitle() == "Connections — Chrome Profiles"

    col = CollegeDialog(owner)
    assert len(col.notification_categories) == 9
    conn.close()
    col.close()
    owner.close()


def test_chrome_profile_duplicate_display_names_require_stable_id_or_selection(monkeypatch, tmp_path):
    import json
    from unittest.mock import patch
    from actions.chrome_profile import (
        resolve_chrome_profile,
        set_selected_chrome_profile,
        get_selected_chrome_profile,
        clear_selected_chrome_profile,
        open_url_in_configured_chrome,
    )

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    user_data = tmp_path / "Google" / "Chrome" / "User Data"
    (user_data / "Default").mkdir(parents=True)
    (user_data / "Profile 5").mkdir(parents=True)
    local_state = {
        "profile": {
            "info_cache": {
                "Default": {
                    "name": "TestUser",
                    "gaia_name": "Test Student",
                    "user_name": "personal@example.com",
                    "gaia_id": "gaia-111",
                },
                "Profile 5": {
                    "name": "TESTUSER",
                    "gaia_name": "Test Student",
                    "user_name": "student@example.invalid",
                    "gaia_id": "gaia-222",
                },
            }
        }
    }
    (user_data / "Local State").write_text(json.dumps(local_state), encoding="utf-8")

    # Display name alone must reject ambiguity without silently opening a private profile
    ambig = resolve_chrome_profile("TestUser")
    assert ambig["verified"] is False
    assert ambig["status"] == "AMBIGUOUS_PROFILE"
    assert len(ambig["candidates"]) == 2
    with patch("subprocess.Popen") as popen:
        denied = open_url_in_configured_chrome("https://example.com")
        assert denied["success"] is False
        assert denied["verified"] is False
        popen.assert_not_called()

    # Stable identifiers resolve deterministically
    by_email = resolve_chrome_profile("student@example.invalid")
    assert by_email["verified"] is True and by_email["dir_name"] == "Profile 5"
    by_dir = resolve_chrome_profile("Default")
    assert by_dir["verified"] is True and by_dir["account_email"] == "personal@example.com"
    by_gaia = resolve_chrome_profile("", gaia_id="gaia-222")
    assert by_gaia["verified"] is True and by_gaia["dir_name"] == "Profile 5"

    # Explicit user selection stays isolated per JARVIS profile
    user_alpha = "11111111-1111-4111-8111-111111111111"
    user_beta = "22222222-2222-4222-8222-222222222222"
    saved = set_selected_chrome_profile(
        dir_name="Default",
        account_email="personal@example.com",
        gaia_id="gaia-111",
        jarvis_profile_id=user_alpha,
    )
    assert saved["success"] is True
    assert resolve_chrome_profile("TestUser", jarvis_profile_id=user_alpha)["dir_name"] == "Default"
    assert resolve_chrome_profile("TestUser", jarvis_profile_id=user_beta)["verified"] is False

    # Reassigned profile directory with a different gaia_id must not hijack selection
    local_state["profile"]["info_cache"]["Default"]["gaia_id"] = "gaia-999"
    (user_data / "Local State").write_text(json.dumps(local_state), encoding="utf-8")
    assert resolve_chrome_profile("TestUser", jarvis_profile_id=user_alpha)["verified"] is False
    clear_selected_chrome_profile(user_alpha)
    assert get_selected_chrome_profile(user_alpha) == {}


def test_erp_cdp_http_fallback_detects_sso_login_when_playwright_stalls():
    from actions.college_erp import snu_erp_sync
    targets = [{"id": "t1", "type": "page", "url": "https://prodweb.snu.in/psp/CSPROD/?cmd=login&languageCd=ENG&"}]
    with (
        patch("actions.browser_automation.is_cdp_active", return_value=True),
        patch.object(snu_erp_sync, "_cdp_erp_targets", return_value=targets),
    ):
        session = snu_erp_sync.check_erp_session()
        assert session == {"authenticated": False, "reason": "SSO_LOGIN_REQUIRED"}
        launched = snu_erp_sync.launch_portal_in_browser() if False else None
    def _stall(coro, **_kw):
        coro.close()
        raise RuntimeError("cdp stall")
    with (
        patch("actions.browser_automation.is_cdp_active", return_value=True),
        patch("actions.browser_automation.browser_automation_engine.run", side_effect=_stall),
        patch.object(snu_erp_sync, "_ensure_erp_tab_via_cdp_http", return_value=True),
    ):
        res = snu_erp_sync.launch_portal_in_browser()
        assert res["success"] is True and res["cdp_active"] is True
