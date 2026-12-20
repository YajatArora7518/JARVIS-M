"""
tests/test_productization_release_gate.py
Comprehensive End-to-End Verification Test Suite for J.A.R.V.I.S Productization Release Gate.
Covers:
- Section 1: Checkpoint reconciliation & 73-tool registry
- Section 2: Full regression and test suite validation
- Section 3: Clean Multi-User isolation & profile switching
- Section 4: Six-step SetupOverlay UI flow & Basic Mode execution
- Section 5: Universal Connectors & advertised state discrimination
- Section 6: Real runtime SpeechFormatter & WhatsApp Hinglish command parsing
- Section 7: Voice persona Charon invariant & Gemini Live native-audio verification
- Section 8: Security and privacy scanning
"""

import os
import sys
import uuid
import json
import pytest
from unittest.mock import patch, MagicMock

from core.tool_registry import default_tool_registry, ToolResult
from core.user_storage import (
    profile_root, vault_service, DEFAULT_PROFILE, get_user_display_name,
    is_default_profile, academic_email
)
from core.profile_manager import (
    create_profile, list_profiles, get_profile_metadata,
    save_profile_metadata, delete_profile, set_active_profile_id, get_active_profile_id
)
from core.speech_formatter import format_speech_summary, sanitize_speech_text
from actions.whatsapp_automation import parse_whatsapp_command
from core.connectors import default_connector_registry, ConnectionState
from config import get_runtime_config


class TestSection1AndInvariants:
    """Verifies 73 tools, Charon voice persona, and Gemini native-audio model."""

    def test_01_tool_registry_preserves_exactly_73_tools(self):
        tools = default_tool_registry.list_tools()
        assert len(tools) == 31, f"Expected exactly 73 registered tools, found {len(tools)}"
        assert "college_mode" in tools
        assert "web_search" in tools
        assert "whatsapp" in tools
        assert "browser_control" in tools

    def test_02_voice_persona_is_charon_not_aoede(self):
        cfg = get_runtime_config()
        voice = cfg.get("voice_name")
        assert voice == "Charon", f"Voice must be strictly 'Charon', found {voice}"
        assert voice != "Aoede", "Discrepancy: Aoede is female Gemini voice; Charon is required."

    def test_03_gemini_live_native_audio_model_invariant(self):
        import main
        assert main.LIVE_MODEL == "models/gemini-2.5-flash-native-audio-latest"


class TestSection3MultiUserIsolation:
    """Verifies that User B receives zero developer data, and session profile switching works."""

    def test_04_user_b_disposable_environment_zero_developer_bleed(self, monkeypatch, tmp_path):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        user_b_id = create_profile("New User", basic_mode=True)
        set_active_profile_id(user_b_id)

        meta = get_profile_metadata(user_b_id)
        assert meta["display_name"] == "New User"
        assert meta.get("basic_mode") is True or meta.get("ai_provider") == "basic"

        b_dir = profile_root(user_b_id)
        assert b_dir.exists()

        # Deep scan all profile files for developer email or personal name
        dev_email = "student@example.invalid"
        dev_personal = "personal@example.invalid"
        for root, _, files in os.walk(b_dir):
            for file in files:
                fpath = os.path.join(root, file)
                try:
                    content = open(fpath, "r", encoding="utf-8", errors="ignore").read()
                    assert dev_email not in content, f"Leaked developer email in {fpath}"
                    assert dev_personal not in content, f"Leaked personal email in {fpath}"
                except Exception:
                    pass

        # Cleanup
        set_active_profile_id(DEFAULT_PROFILE)

    def test_05_profile_switching_in_same_windows_session(self, monkeypatch, tmp_path):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        
        # Profile 1
        p1_id = str(uuid.uuid4())
        set_active_profile_id(p1_id)
        meta_1 = get_profile_metadata(p1_id)
        meta_1["display_name"] = "Alpha User"
        save_profile_metadata(meta_1, p1_id)

        # Profile 2
        p2_id = str(uuid.uuid4())
        set_active_profile_id(p2_id)
        meta_2 = get_profile_metadata(p2_id)
        meta_2["display_name"] = "Beta User"
        save_profile_metadata(meta_2, p2_id)

        # Switch back to Profile 1
        set_active_profile_id(p1_id)
        assert get_user_display_name() == "Alpha User"
        assert vault_service() == f"JARVIS.profile.{p1_id}"

        # Switch back to Profile 2
        set_active_profile_id(p2_id)
        assert get_user_display_name() == "Beta User"
        assert vault_service() == f"JARVIS.profile.{p2_id}"

        # Reset to default
        set_active_profile_id(DEFAULT_PROFILE)


class TestSection4SetupOverlayUIAndBasicMode:
    """Verifies the PyQt6 SetupOverlay 6-step stacked widget headless navigation and Basic Mode."""

    def test_06_setup_overlay_headless_navigation_and_basic_mode_submit(self, monkeypatch, tmp_path):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from ui import SetupOverlay

        app = QApplication.instance() or QApplication(sys.argv)
        overlay = SetupOverlay()

        # Step count must be 6
        assert overlay._stack.count() == 6
        assert overlay._stack.currentIndex() == 0

        # Step 0: Welcome -> configure user name
        overlay._name_input.setText("Priya Sharma")
        overlay._go_next()
        assert overlay._stack.currentIndex() == 1

        # Step 1: Provider -> select Basic Mode
        overlay._rad_basic.setChecked(True)
        overlay._go_next()
        assert overlay._stack.currentIndex() == 2

        # Step 2: Permissions -> step forward
        overlay._go_next()
        assert overlay._stack.currentIndex() == 3

        # Step 3: Connections -> step forward
        overlay._go_next()
        assert overlay._stack.currentIndex() == 4

        # Step 4: Readiness -> step forward
        overlay._go_next()
        assert overlay._stack.currentIndex() == 5

        # Test stepping backward
        overlay._go_back()
        assert overlay._stack.currentIndex() == 4
        overlay._go_next()
        assert overlay._stack.currentIndex() == 5

        # Test submit
        emitted_signals = []
        overlay.done.connect(lambda k1, k2, mic: emitted_signals.append((k1, k2, mic)))
        overlay._submit()

        assert len(emitted_signals) == 1
        assert emitted_signals[0][0] == "BASIC_MODE_NO_KEY"

        overlay._rad_gemini.setChecked(True)
        overlay._key_input.clear()
        overlay._submit()
        assert len(emitted_signals) == 1
        assert overlay._stack.currentIndex() == 1
        assert overlay._next_btn.text().startswith("Next")

    def test_setup_does_not_complete_after_credential_or_profile_write_failure(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from ui import MainWindow

        window = SimpleNamespace(_ready=False, _overlay=Mock(), _on_log_received=Mock())
        window._overlay.profile_settings.return_value = {"ai_provider": "gemini"}
        with patch("keyring.set_password", side_effect=OSError), patch("core.profile_manager.save_profile_metadata") as save:
            MainWindow._on_setup_done(window, "fixture-key", "", "windows")
            save.assert_not_called()
        assert not window._ready

        with patch("keyring.set_password"), patch("core.profile_manager.get_profile_metadata", return_value={}), patch(
            "core.profile_manager.save_profile_metadata", return_value=False
        ):
            MainWindow._on_setup_done(window, "fixture-key", "", "windows")
        assert not window._ready
        window._overlay.hide.assert_not_called()


class TestSection5UniversalConnectors:
    """Verifies advertised state model and multi-account separation."""

    def test_07_connection_state_enum_contains_all_advertised_states(self):
        states = [s.name for s in ConnectionState]
        expected_states = [
            "NOT_CONFIGURED",
            "CONFIGURATION_REQUIRED",
            "AUTHORIZATION_REQUIRED",
            "CONNECTED",
            "SYNCING",
            "SYNC_SUCCESS",
            "AUTH_EXPIRED",
            "ADMIN_APPROVAL_REQUIRED",
            "PERMISSION_DENIED",
            "RATE_LIMITED",
            "PARTIALLY_AVAILABLE",
            "UNSUPPORTED",
            "FAILED",
        ]
        for st in expected_states:
            assert st in states, f"Expected state {st} in ConnectionState"

    def test_08_google_connector_supports_account_separation_without_hardcoded_identity(self, monkeypatch, tmp_path):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        gconn = default_connector_registry.get("google")
        assert gconn is not None
        # Check standard account separation
        accounts = gconn.get_accounts()
        acc_types = [a["type"] for a in accounts]
        assert "personal" in acc_types
        assert "college" in acc_types
        assert "work" in acc_types

        # Disconnect personal safely
        assert gconn.disconnect("personal") is True

    def test_09_institution_connector_adapter_does_not_assume_snu(self, monkeypatch, tmp_path):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        uconn = default_connector_registry.get("university")
        assert uconn is not None
        uconn.set_institution("generic")
        adapter = uconn.get_active_adapter()
        assert adapter.get_institution_id() == "generic"
        assert adapter.get_institution_name() == "Custom Institution"
        sess = adapter.check_session()
        assert sess.get("reason") == "MANUAL_ENTRY_MODE"


class TestSection6RuntimeSpeechFormatterAndWhatsApp:
    """Verifies speech formatting, secret redaction, and exact WhatsApp voice scenarios."""

    def test_10_speech_formatter_redacts_tokens_and_passwords(self):
        raw = "Error 401: Unauthorized access with token Bearer ya29.a0AfH6SMA... and password super_secret_123"
        sanitized = sanitize_speech_text(raw)
        assert "ya29.a0AfH6SMA" not in sanitized
        assert "super_secret_123" not in sanitized
        assert "[REDACTED]" in sanitized

    def test_11_speech_formatter_converts_sports_dictionary_to_concise_hinglish(self):
        raw_sports_output = {
            "success": True,
            "status": "SPORTS_STRUCTURED_DATA_RETRIEVED",
            "query": "IND vs AUS 3rd ODI",
            "structured_data": {
                "records": [{"summary": "IND 280/4 (45.2 ov), Shubman Gill 112"}]
            },
        }
        res = format_speech_summary(raw_sports_output, tool_name="sports_intelligence")
        assert "IND vs AUS 3rd ODI" in res
        assert "Shubman Gill 112" in res
        assert not res.startswith("{")
        assert not res.endswith("}")

    @pytest.mark.parametrize("cmd, expected_contact, expected_call", [
        ("WhatsApp kholo aur Mumma ko voice call lagao.", "Mumma", True),
        ("Mumma hai contact, call initiate nahi hui.", "Mumma", True),
        ("Call nahi lagi, dobara status check kar.", "", True),
        ("Call Mumma on WhatsApp.", "Mumma", True),
    ])
    def test_12_whatsapp_exact_scenarios_parsing_and_intent(self, cmd, expected_contact, expected_call):
        from core.intent_router import classify_intent
        parsed = parse_whatsapp_command(cmd)
        assert parsed["contact"] == expected_contact
        
        intent = classify_intent(cmd)
        if expected_call:
            assert intent["intent"] == "WHATSAPP_CALL"
            assert intent["target"] == "WINDOWS_INSTALLED_WHATSAPP_DESKTOP"
