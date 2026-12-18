from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest


@pytest.mark.parametrize("provider, expected", [("basic", False), ("local_ai", False), ("gemini", True)])
def test_completed_setup_drives_provider_policy(monkeypatch, provider, expected):
    from core.ai_policy import is_cloud_ai_allowed

    monkeypatch.delenv("JARVIS_CLOUD_AI", raising=False)
    with patch("core.profile_manager.get_profile_metadata", return_value={"setup_completed": True, "ai_provider": provider}):
        assert is_cloud_ai_allowed() is expected
        monkeypatch.setenv("JARVIS_CLOUD_AI", "false")
        assert is_cloud_ai_allowed() is False


def test_read_only_tool_shortcut_uses_registry_and_other_shortcuts_require_details():
    from core.command_pipeline import process_user_command
    from core.tool_registry import ToolResult, default_tool_registry

    fixture = ToolResult(True, "system_info", "System fixture", verification={"verified": True})
    with patch.object(default_tool_registry, "execute_tool", return_value=fixture) as execute:
        reply = process_user_command("Run tool system_info", source="chat")
        assert reply["verified"] and reply["message"] == "System fixture"
        execute.assert_called_once_with("system_info", {})
        assert process_user_command("Run tool open_app", source="chat")["status"] == "TOOL_DETAILS_REQUIRED"
        assert process_user_command("Run tool unknown_fixture", source="chat")["status"] == "TOOL_NOT_FOUND"
        assert execute.call_count == 1


def test_manual_college_mail_fetch_does_not_resume_monitoring_or_deliver_alerts(tmp_path):
    from actions.college_intelligence import CollegeIntelligence

    gmail = Mock()
    gmail.api.return_value = {"messages": []}
    gmail.token_file.exists.return_value = False
    college = CollegeIntelligence(tmp_path, gmail=gmail)
    college.configure({"email": "student@example.edu", "trusted_domains": ["example.edu"]})
    with patch.object(college, "permitted") as permitted, patch.object(college, "deliver_pending") as deliver:
        assert college.check_mail() == {"status": "OK", "processed": 0}
        assert permitted.called
        deliver.assert_not_called()
    gmail.api.assert_called_once()
    assert college.state()["paused"] is True
    assert college.config()["enabled"] is False
    assert college.state()["last_sync"] is not None


def test_college_grant_status_checks_account_without_network(tmp_path):
    from agent.awareness.college_google import GoogleCollegeAccount

    transport = Mock()
    account = GoogleCollegeAccount("gmail", tmp_path, transport)
    with patch.object(account, "client"), patch("agent.awareness.college_google.load_secret", return_value={
        "email": "student@example.edu", "refresh_token": "fixture"
    }):
        assert account.authorization_status("student@example.edu") == "AUTHORIZATION_SAVED"
        assert account.authorization_status("other@example.edu") == "ACCOUNT_MISMATCH"
    transport.request.assert_not_called()


def test_google_sync_uses_college_service_and_only_reports_complete_reads():
    from core.connectors.google_connector import GoogleConnector

    connector = GoogleConnector()
    service = Mock()
    service.state.return_value = {"last_sync": 42}
    service.check_mail.side_effect = [{"status": "PARTIAL", "processed": 2}, {"status": "OK", "processed": 0}]
    with patch("actions.college_intelligence.get_college_intelligence", return_value=service):
        assert connector.sync()["status"] == "UNSUPPORTED"
        assert connector.sync("college")["verified"] is False
        response = connector.sync("college")
        assert response["status"] == "SYNC_SUCCESS" and response["last_sync"] == 42
    assert service.check_mail.call_count == 2


def test_whatsapp_connector_checks_session_and_opens_existing_desktop_route():
    from core.connectors.base import ConnectionState
    from core.connectors.whatsapp_connector import WhatsAppConnector

    connector = WhatsAppConnector()
    with patch.object(connector, "_is_desktop_installed", return_value=True), patch(
        "actions.browser_automation.browser_automation_engine.check_service_auth_sync"
    ) as auth, patch("actions.open_app.open_app_structured", return_value={"success": True}) as open_app:
        auth.return_value = {"authenticated": False, "status": "TAB_NOT_OPEN"}
        assert connector.get_status() == ConnectionState.PARTIALLY_AVAILABLE
        auth.return_value = {"authenticated": True, "status": "LIVE_VERIFIED"}
        assert connector.get_status() == ConnectionState.CONNECTED
        assert connector.connect()["success"]
        open_app.assert_called_once_with("WhatsApp")
    assert connector.disconnect() is False


def test_ui_waits_for_saved_setup_or_window_close():
    from ui import JarvisUI

    app = SimpleNamespace(_win=SimpleNamespace(_setup_ready=Mock(), _ready=True))
    assert JarvisUI.wait_for_setup(app) is True
    app._win._setup_ready.wait.assert_called_once_with()
    app._win._ready = False
    assert JarvisUI.wait_for_setup(app) is False


def test_college_permissions_persist_and_do_not_cross_profiles(monkeypatch, tmp_path):
    from uuid import uuid4
    from agent.awareness.permissions import PermissionManager

    first, second = str(uuid4()), str(uuid4())
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", first)
    manager = PermissionManager()
    assert manager.set_permission("CALENDAR_WRITE", True)
    assert manager.set_permission("COLLEGE_CALL", True)
    restarted = PermissionManager()
    assert restarted.is_granted("CALENDAR_WRITE") and restarted.is_granted("COLLEGE_CALL")
    monkeypatch.setenv("JARVIS_PROFILE_ID", second)
    assert not restarted.is_granted("CALENDAR_WRITE") and not restarted.is_granted("COLLEGE_CALL")
    monkeypatch.setenv("JARVIS_PROFILE_ID", first)
    assert restarted.is_granted("CALENDAR_WRITE") and restarted.is_granted("COLLEGE_CALL")


def test_connection_command_reports_real_gateway_state_and_college_grants():
    from actions.mobile_pc_gateway import get_unified_connection_status

    college = Mock()
    college.status.return_value = {
        "gmail_authorization": "AUTHORIZATION_SAVED",
        "calendar_authorization": "AUTHORIZATION_REQUIRED",
    }
    with (
        patch("actions.mobile_pc_gateway.android_device_manager.discover_devices", return_value={}),
        patch("actions.chrome_profile.is_chrome_running", return_value=True),
        patch("actions.chrome_profile.check_service_session_health", return_value={"status": "UNKNOWN"}),
        patch("actions.college_intelligence.get_college_intelligence", return_value=college),
        patch("actions.windows_whatsapp_desktop_executor.is_whatsapp_installed_or_running",
              return_value=(True, True, "")),
    ):
        result = get_unified_connection_status()

    assert result["details"]["gateway"] == "DISCONNECTED"
    assert result["details"]["whatsapp_desktop"] == "RUNNING"
    assert result["details"]["whatsapp"] == "UNKNOWN"
    assert result["details"]["college_gmail"] == "AUTHORIZATION_SAVED"
    assert result["details"]["college_calendar"] == "AUTHORIZATION_REQUIRED"
    assert "COLLEGE GMAIL: AUTHORIZATION_SAVED" in result["message"]


def test_chrome_presence_does_not_verify_social_authentication():
    from actions.chrome_profile import check_service_session_health

    with (
        patch("actions.chrome_profile.is_chrome_running", return_value=True),
        patch("actions.browser_automation.browser_automation_engine.check_service_auth_sync") as verify,
    ):
        verify.return_value = {"authenticated": False, "status": "TAB_NOT_OPEN"}
        result = check_service_session_health("whatsapp")
        assert result["status"] == "TAB_NOT_OPEN" and not result["authenticated"]
        verify.return_value = {"authenticated": True, "status": "LIVE_VERIFIED"}
        result = check_service_session_health("whatsapp")
        assert result["status"] == "AUTHENTICATED" and result["authenticated"]


@pytest.mark.parametrize('command', ["WhatsApp call failed", "WhatsApp call status", "Call nahi lagi"])
def test_call_failure_and_status_do_not_dispatch(command):
    from core.command_pipeline import process_user_command

    with patch('core.tool_registry.default_tool_registry.execute_tool') as execute:
        result = process_user_command(command, source='chat')
    assert result['status'] == 'LAST_RECORDED_STATE'
    assert result['new_call_attempted'] is False
    execute.assert_not_called()


def test_calendar_read_records_separate_sync_with_minimal_fields(tmp_path):
    from actions.college_intelligence import CollegeIntelligence

    service = CollegeIntelligence(tmp_path)
    service.configure({'email':'student@example.edu'})
    with patch.object(service, 'permitted') as authorize, patch.object(
        service.calendar_read, 'api', return_value={'items':[{'id':'event-test'}]}
    ) as api:
        result = service.check_google_data('calendar_read')
    authorize.assert_called_once_with('CALENDAR_READ')
    assert api.call_args.args == ('GET','calendars/primary/events','student@example.edu')
    assert result['item_count'] == 1 and result['status'] == 'READ_VERIFIED'
    assert service.state()['calendar_last_sync'] == result['last_sync']


def test_google_client_import_encrypts_secrets_without_copying_source(tmp_path):
    import json
    from agent.awareness.college_google import GoogleCollegeAccount

    fixture = tmp_path / 'fixture.json'
    fixture.write_text(json.dumps({'installed':{'client_id':'fixture.apps.googleusercontent.com',
                                                 'client_secret':'fixture-client-secret'}}), encoding='utf-8')
    service = GoogleCollegeAccount('calendar_read', tmp_path / 'academic')
    service.save_desktop_client(fixture)
    blob = service.client_file.with_suffix('.dpapi.json').read_text(encoding='utf-8')
    assert 'fixture-client-secret' not in blob and not service.client_file.exists()
    assert service.client()['client_secret'] == 'fixture-client-secret'


def test_voice_transcript_number_words_stay_in_safe_calculator():
    from core.command_pipeline import process_user_command
    from core.safe_calculator import calculate

    result = process_user_command('Jarvis, calculate nine times nineteen.', source='voice')
    assert result['success'] and '171' in result['message']
    assert calculate('calculate twenty-one plus thirty two')['result'] == 53
    assert not calculate('calculate open(one)')['success']


def test_whatsapp_message_status_only_reads_current_session_receipt():
    from actions.windows_whatsapp_desktop_executor import WindowsWhatsAppDesktopExecutor
    from core.command_pipeline import process_user_command

    with patch('actions.windows_whatsapp_desktop_executor.windows_whatsapp_desktop_executor',
               WindowsWhatsAppDesktopExecutor()), patch('core.tool_registry.default_tool_registry.execute_tool') as execute:
        result = process_user_command('Jarvis, WhatsApp message status batao.', source='chat')
    execute.assert_not_called()
    assert result['status'] == 'NO_MESSAGE_RECEIPT' and result['verified'] is False
