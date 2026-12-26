"""
tests/test_multi_user_productization.py
Verification test suite for Master Productization, Multi-User Isolation, and Runtime Reliability.
"""
import os
import uuid
import json
import pytest
from unittest.mock import patch, MagicMock

from core.user_storage import profile_root, vault_service, DEFAULT_PROFILE, get_user_display_name
from core.profile_manager import create_profile, list_profiles, get_profile_metadata, save_profile_metadata, delete_profile
from core.speech_formatter import format_speech_summary, sanitize_speech_text
from core.tool_registry import ToolResult, default_tool_registry
from actions.whatsapp_automation import parse_whatsapp_command
from core.connectors import default_connector_registry, ConnectionState


class TestMultiUserProfileIsolation:
    """Verifies complete data, memory, credential, and identity isolation across profiles."""

    def test_01_user_b_fresh_profile_has_zero_developer_data(self, monkeypatch, tmp_path):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        user_b_id = str(uuid.uuid4())
        monkeypatch.setenv("JARVIS_PROFILE_ID", user_b_id)

        meta = get_profile_metadata(user_b_id)
        assert meta["display_name"] == "User"
        assert meta["is_default"] is False
        assert user_b_id in str(profile_root())

        # Verify no notes exist for User B
        notes_path = profile_root() / "memory" / "notes.json"
        assert not notes_path.exists()

        # Verify no academic schedule or student email exists
        from core.user_storage import academic_email
        assert academic_email() == ""

    def test_02_vault_service_isolation_between_profiles(self, monkeypatch):
        user_a_id = str(uuid.uuid4())
        user_b_id = str(uuid.uuid4())

        monkeypatch.setenv("JARVIS_PROFILE_ID", user_a_id)
        service_a = vault_service()
        assert service_a == f"JARVIS.profile.{user_a_id}"

        monkeypatch.setenv("JARVIS_PROFILE_ID", user_b_id)
        service_b = vault_service()
        assert service_b == f"JARVIS.profile.{user_b_id}"
        assert service_a != service_b

    def test_search_and_tone_settings_preserve_default_only_and_isolate_writes(self, monkeypatch, tmp_path):
        from actions import search_preferences as search
        from core import conversation_style as style

        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
        monkeypatch.setenv("JARVIS_PROFILE_ID", DEFAULT_PROFILE)
        search_legacy = tmp_path / "search.json"
        search_config = search._default_config()
        search_config["global"]["chrome_google_only"] = True
        search_legacy.write_text(json.dumps(search_config), encoding="utf-8")
        tone_legacy = tmp_path / "tone.json"
        tone_legacy.write_text('{"banter":"unfiltered","other":true}', encoding="utf-8")
        monkeypatch.setattr(search, "_LEGACY_CONFIG", search_legacy)
        monkeypatch.setattr(style, "_LEGACY_PREFERENCES", tone_legacy)

        assert get_user_display_name() == "User"
        assert search.get_search_preferences()["global"]["chrome_google_only"] is True
        assert style.get_banter_mode() == "unfiltered"
        search.update_search_preferences(global_settings={"result_limit": 7})
        assert style.handle_banter_command("respectful mode")["success"]
        settings = profile_root() / "settings"
        assert json.loads((settings / "conversation.json").read_text(encoding="utf-8"))["other"] is True

        monkeypatch.setenv("JARVIS_PROFILE_ID", str(uuid.uuid4()))
        assert search.get_search_preferences()["global"].get("chrome_google_only") is not True
        assert style.get_banter_mode() == "respectful"
        assert style.handle_banter_command("unfiltered mode")["success"]
        search.update_search_preferences(global_settings={"result_limit": 3})

        monkeypatch.setenv("JARVIS_PROFILE_ID", DEFAULT_PROFILE)
        assert search.get_search_preferences()["global"]["result_limit"] == 7
        assert style.get_banter_mode() == "respectful"
        assert json.loads(tone_legacy.read_text(encoding="utf-8"))["banter"] == "unfiltered"

    def test_malformed_default_metadata_falls_back_to_generic_name(self, monkeypatch, tmp_path):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        monkeypatch.setenv("JARVIS_PROFILE_ID", DEFAULT_PROFILE)
        metadata = profile_root() / "settings" / "profile.json"
        metadata.parent.mkdir(parents=True)
        metadata.write_text("[]", encoding="utf-8")

        assert get_user_display_name() == "User"
        assert get_profile_metadata()["display_name"] == "User"
        assert metadata.read_text(encoding="utf-8") == "[]"

    def test_03_profile_crud_operations(self, monkeypatch, tmp_path):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        new_id = create_profile(
            display_name="Sarah",
            assistant_nickname="JARVIS",
            language_preference="English",
            basic_mode=True
        )
        assert new_id != DEFAULT_PROFILE
        meta = get_profile_metadata(new_id)
        assert meta["display_name"] == "Sarah"
        assert meta["basic_mode"] is True

        all_profs = list_profiles()
        assert any(p["profile_id"] == new_id for p in all_profs)

        # Deletion
        assert delete_profile(new_id) is True
        assert not profile_root(new_id).exists()


class TestSpeechFormatterAndToolResultContract:
    """Verifies no raw technical dictionaries or JSON payloads are delivered to voice."""

    def test_04_sports_dictionary_formatted_to_concise_spoken_text(self):
        raw_sports_output = {
            "success": True,
            "status": "SPORTS_STRUCTURED_DATA_RETRIEVED",
            "query": "India vs New Zealand score",
            "structured_data": {
                "records": [{"summary": "India 285/4, New Zealand 280 all out"}]
            },
            "results": [{"title": "IND vs NZ Live Score", "snippet": "India won by 5 runs"}],
            "searches": [{"query": "IND vs NZ"}],
        }
        spoken = format_speech_summary(raw_sports_output, tool_name="sports_intelligence")
        assert isinstance(spoken, str)
        assert "India" in spoken
        # Must not contain dictionary formatting braces
        assert not spoken.startswith("{")
        assert not spoken.endswith("}")

    def test_05_whatsapp_call_state_formatted_truthfully(self):
        call_output = {
            "success": False,
            "verified": False,
            "action": "whatsapp_call",
            "status": "CALL_UI_OPEN",
            "recipient": "Mumma",
            "message": "Call window opened but unverified"
        }
        spoken = format_speech_summary(call_output, tool_name="whatsapp_voice_call")
        assert "Mumma" in spoken
        assert "confirm nahi hui" in spoken

    def test_06_secrets_are_redacted_from_speech(self):
        leak_text = "Boss, token ya29.a0AfH6SMA839482934234 aur API key AIzaSyA12345678901234567890123456789012 hai."
        sanitized = sanitize_speech_text(leak_text)
        assert "AIzaSy" not in sanitized
        assert "ya29." not in sanitized
        assert "[REDACTED]" in sanitized

    def test_07_tool_result_carries_spoken_summary_and_diagnostics(self):
        res = ToolResult(
            success=True,
            tool="test_tool",
            message="Action completed",
            spoken_summary="Boss, test action ho gaya hai.",
            data={"internal_id": 12345},
            diagnostics={"raw_status": "COMPLETED"}
        )
        d = res.to_dict()
        assert d["spoken_summary"] == "Boss, test action ho gaya hai."
        assert d["diagnostics"]["raw_status"] == "COMPLETED"


class TestWhatsAppReliabilityAndClarification:
    """Verifies intent vs contact separation, multi-intent commands, and user corrections."""

    def test_08_multi_intent_strips_coordinating_prefix(self):
        parsed = parse_whatsapp_command("WhatsApp kholo aur Mumma ko voice call lagao")
        assert parsed["contact"].strip().casefold() == "mumma"
        assert parsed["message"] == ""

    def test_09_user_clarification_parses_contact_correctly(self):
        parsed = parse_whatsapp_command("Mumma hai contact call initiated nhi hai")
        assert parsed["contact"].strip().casefold() == "mumma"

    def test_10_negative_keyword_candidates_rejected(self):
        parsed = parse_whatsapp_command("call initiated nhi hai")
        assert parsed["contact"] != "initiated nhi hai"


class TestUniversalConnectors:
    """Verifies modular connector interface, multi-account Google, and university adapters."""

    def test_11_connector_registry_contains_core_connectors(self):
        conns = default_connector_registry.list_connectors()
        ids = [c.provider_id for c in conns]
        assert "google" in ids
        assert "university" in ids
        assert "whatsapp" in ids

    def test_12_google_connector_multi_account_status(self):
        gconn = default_connector_registry.get("google")
        assert gconn is not None
        accounts = gconn.get_accounts()
        acc_types = [a["type"] for a in accounts]
        assert "personal" in acc_types
        assert "college" in acc_types
        assert "work" in acc_types

    def test_13_university_connector_adapter_switching(self):
        uconn = default_connector_registry.get("university")
        assert uconn is not None
        uconn.set_institution("generic")
        assert uconn.get_active_adapter().get_institution_id() == "generic"
        uconn.set_institution("snu")
        assert uconn.get_active_adapter().get_institution_id() == "snu"


class TestFirstRunSetupWizardAndBasicMode:
    """Verifies basic mode deterministic operation without cloud keys."""

    def test_14_basic_mode_profile_configuration(self, monkeypatch, tmp_path):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        user_c_id = str(uuid.uuid4())
        monkeypatch.setenv("JARVIS_PROFILE_ID", user_c_id)

        meta = get_profile_metadata(user_c_id)
        meta["basic_mode"] = True
        meta["ai_provider"] = "basic"
        meta["setup_completed"] = True
        save_profile_metadata(meta, user_c_id)

        from config import get_api_key
        # Key is empty in basic mode
        assert get_api_key("gemini_api_key") == ""
        # Profile marks basic mode true
        loaded = get_profile_metadata(user_c_id)
        assert loaded["basic_mode"] is True
