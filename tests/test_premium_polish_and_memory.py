import os
import sys
import uuid
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QSize
from PyQt6.QtGui import QResizeEvent
from PyQt6.QtWidgets import QApplication

from core.connectors.google_connector import GoogleConnector
from core.ollama_provider import DEFAULT_KEEP_ALIVE
from core.search_index import list_user_memories, sanitize_excerpt
from memory.memory_manager import load_memory, save_memory


_TEST_APP = None


def _ensure_app():
    global _TEST_APP
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    _TEST_APP = app
    return app


def test_memory_redacts_tokens_secrets_and_key_names(tmp_path, monkeypatch):
    prof_id = str(uuid.uuid4())
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", prof_id)

    save_memory(
        {
            "identity": {"name": {"value": "TestUser"}, "api_key": {"value": "AIzaSyD12345678901234567890123"}},
            "preferences": {"note": {"value": "Bearer super_secret_token_987654"}},
            "projects": {},
            "relationships": {},
            "wishes": {},
            "notes": {"wifi_password": {"value": "MySecretPass123"}, "otp": {"value": "998811"}},
        }
    )

    mems = list_user_memories()
    assert mems["identity"]["name"]["value"] == "TestUser"
    assert mems["identity"]["api_key"]["value"] == "[REDACTED_SECRET]"
    assert "[REDACTED" in mems["preferences"]["note"]["value"]
    assert mems["notes"]["wifi_password"]["value"] == "[REDACTED_SECRET]"
    assert mems["notes"]["otp"]["value"] == "[REDACTED_SECRET]"
    assert "[REDACTED" in sanitize_excerpt("GOCSPX-abcdef1234567890 ya29.abcdefghijklmnop 1//04abcdef1234567890")


def test_memory_profile_isolation_across_uuids(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    prof_a = str(uuid.uuid4())
    prof_b = str(uuid.uuid4())

    monkeypatch.setenv("JARVIS_PROFILE_ID", prof_a)
    save_memory({"identity": {"name": {"value": "Alice"}}, "preferences": {}, "projects": {}, "relationships": {}, "wishes": {}, "notes": {}})

    monkeypatch.setenv("JARVIS_PROFILE_ID", prof_b)
    loaded_b = load_memory()
    assert loaded_b["identity"] == {}

    save_memory({"identity": {"name": {"value": "Bob"}}, "preferences": {}, "projects": {}, "relationships": {}, "wishes": {}, "notes": {}})
    monkeypatch.setenv("JARVIS_PROFILE_ID", prof_a)
    assert load_memory()["identity"]["name"]["value"] == "Alice"


def test_search_workspace_empty_state_collapsible_memory_and_responsive_sizes(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", str(uuid.uuid4()))
    app = _ensure_app()

    from workspace_ui import WorkspaceWindow

    win = WorkspaceWindow()
    try:
        # Saved memory must start collapsed for privacy
        assert win.memory_drawer.isVisible() is False
        assert win.memory_toggle_btn.isChecked() is False

        # Empty state guidance must be visible on Search page before query
        win.switch_section(11)
        assert win.search_empty_card.isHidden() is False
        assert win.web_search_btn.isEnabled() is False

        win.research_query_input.setText("quantum notes")
        assert win.web_search_btn.isEnabled() is True

        # Local Ctrl+K search renders HTML cards without dumping full Saved Memory tree
        win.search_input.setText("nonexistent_local_query")
        win.run_unified_search()
        assert win.search_empty_card.isHidden() is True
        assert "Local Workspace Search (Ctrl+K)" in win.search_results_view.toPlainText()
        assert "redacted_memories" not in win.search_results_view.toPlainText()

        # Toggling Saved Memory expands drawer cleanly
        win.memory_toggle_btn.setChecked(True)
        assert win.memory_drawer.isHidden() is False

        # Responsive sizing across 1280x720, 1366x768, 1920x1080, and narrow 1000x700 (when Chats view sidebars are enabled)
        win._open_chat()
        win._frames_hidden = False
        win.right_frames_pane.setVisible(True)
        for w, h in ((1280, 720), (1366, 768), (1920, 1080)):
            prev = win.size()
            win.resize(w, h)
            win.resizeEvent(QResizeEvent(QSize(w, h), prev))
            assert win.chat_sidebar.isHidden() is False
            assert win.right_frames_pane.isHidden() is False
        prev = win.size()
        win.resize(1000, 700)
        win.resizeEvent(QResizeEvent(QSize(1000, 700), prev))
        assert win.chat_sidebar.isHidden() is True
    finally:
        win.close()
        QApplication.processEvents()


def test_ollama_keep_alive_and_google_reconnect_plan():
    if "OLLAMA_KEEP_ALIVE" not in os.environ:
        assert DEFAULT_KEEP_ALIVE == "2h"

    gc = GoogleConnector()
    fake_detail = {
        "email": "personal@example.invalid",
        "status": "PARTIALLY_AVAILABLE",
        "services": {
            "Gmail": "READ_VERIFIED",
            "Calendar": "OAUTH_INVALID_SCOPE",
            "Drive": "RECONNECT_ACCOUNT_REQUIRED",
        },
    }
    with patch.object(gc, "get_account_detail", return_value=fake_detail):
        plan = gc.get_reconnect_plan("personal")
    assert plan["preserved"] == ["gmail"]
    assert set(plan["needs_reconnect"]) == {"calendar_read", "drive"}


def test_crash_safe_json_read_recovers_nul_corruption_and_bak(tmp_path):
    from actions.contact_directory import _read, _save

    target = tmp_path / "college_intelligence.user.json"
    _save(target, {"notices": {"n1": {"title": "Exam"}}, "paused": True})
    assert _read(target)["notices"]["n1"]["title"] == "Exam"

    # Second save creates .bak before writing new contents
    _save(target, {"notices": {"n1": {"title": "Exam"}, "n2": {"title": "Quiz"}}, "paused": False})
    bak = target.with_suffix(".json.bak")
    assert bak.exists()

    # Simulate OS restart leaving NUL bytes in primary file -> recovers cleanly from .bak
    target.write_bytes(b"\x00" * 4096)
    recovered = _read(target)
    assert recovered["notices"]["n1"]["title"] == "Exam"

    # Without .bak either, returns {} cleanly instead of raising JSONDecodeError
    bak.unlink()
    assert _read(target) == {}


def test_oauth_partial_scope_grant_flags_invalid_scope_instead_of_saved(tmp_path, monkeypatch):
    from agent.awareness.college_google import GoogleCollegeAccount, save_secret

    acc = GoogleCollegeAccount("calendar_read", tmp_path, personal=True)
    save_secret(acc.client_file.with_suffix(".dpapi.json"), {"client_id": "123-abc.apps.googleusercontent.com", "client_secret": "sec"})
    save_secret(
        acc.token_file,
        {
            "email": "user@gmail.com",
            "refresh_token": "1//dummy",
            "access_token": "ya29.dummy",
            "expires_at": 9999999999.0,
            "scope": "https://www.googleapis.com/auth/userinfo.email openid",
        },
    )
    assert acc.authorization_status("user@gmail.com") == "OAUTH_INVALID_SCOPE"

    save_secret(
        acc.token_file,
        {
            "email": "user@gmail.com",
            "refresh_token": "1//dummy",
            "access_token": "ya29.dummy",
            "expires_at": 9999999999.0,
            "scope": "https://www.googleapis.com/auth/calendar.events.readonly https://www.googleapis.com/auth/userinfo.email",
        },
    )
    assert acc.authorization_status("user@gmail.com") == "AUTHORIZATION_SAVED"
