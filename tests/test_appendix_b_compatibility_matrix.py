"""Appendix B 73-name compatibility matrix verification (15 unchanged, 16 changed, 32 grouped, 10 retired)."""
from __future__ import annotations

import importlib
from unittest.mock import patch

import pytest

from core.intent_router import classify_intent
from core.register_tools import CANONICAL_TOOL_NAMES, EXPECTED_TOOL_COUNT, default_tool_registry


RETIRED_10 = (
    "weather_report",
    "game_updater",
    "flight_finder",
    "telegram",
    "make_call",
    "read_call_log",
    "send_sms",
    "read_sms",
    "mobile_gateway",
    "model_3d",
)


def test_appendix_b_registry_count_and_retired_tools_refuse_fake_success():
    names = default_tool_registry.list_tool_names()
    assert len(names) == EXPECTED_TOOL_COUNT == 31
    assert tuple(names) == CANONICAL_TOOL_NAMES

    for tool_name in RETIRED_10:
        assert tool_name not in names
        res = default_tool_registry.execute_tool(tool_name, {"query": "test"})
        assert res.success is False
        assert "Unregistered tool" in (res.error or "")

    # Ensure phone call log / SMS do NOT silently redirect to initiating a WhatsApp voice call
    cal_log_intent = classify_intent("read my phone call log")
    assert cal_log_intent.get("intent") != "WHATSAPP_CALL"
    sms_intent = classify_intent("send sms to Papa saying Hi")
    assert sms_intent.get("intent") != "WHATSAPP_CALL"

    # Retired module files remain absent
    for mod in (
        "actions.weather_report",
        "actions.game_updater",
        "actions.flight_finder",
        "actions.telegram",
        "actions.universal_calls_sms",
        "actions.model_3d",
    ):
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module(mod)


def test_appendix_b_grouped_and_changed_canonical_adapters_with_fake_transports(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    # 1. windows_system_controller absorbs computer_settings, computer_control, desktop_control, windows_startup
    with patch("actions.computer_control._hotkey", return_value="Hotkey: win+d"):
        r_desk = default_tool_registry.execute_tool("windows_system_controller", {"action": "show_desktop"})
    assert r_desk.success is True

    # 2. system_info absorbs cpu_info..capability_info
    r_cap = default_tool_registry.execute_tool("system_info", {"metric": "capabilities"})
    assert r_cap.success is True

    # 3. unified_connection_status absorbs service_discovery (offline/no crash)
    r_conn = default_tool_registry.execute_tool("unified_connection_status", {})
    assert r_conn.success is True

    # 4. whatsapp safety confirmation gate for grouped whatsapp_send_message
    r_wa = default_tool_registry.execute_tool(
        "whatsapp",
        {"action": "send_message", "recipient": "Tester", "message": "Hello", "force_send": False},
    )
    assert r_wa.success is False
    assert (r_wa.data or {}).get("requires_confirmation") is True or "confirm" in r_wa.message.lower()

    # 5. read_notifications reports honest failure when no live notifications source is connected
    r_notif = default_tool_registry.execute_tool("read_notifications", {"only_important": True})
    assert r_notif.success is False
    assert (r_notif.data or {}).get("status") == "NOTIFICATION_SOURCE_UNAVAILABLE"

    # 6. notes_manager & personal_profile isolated in tmp profile
    r_note = default_tool_registry.execute_tool(
        "notes_manager",
        {"action": "add", "title": "Compatibility note", "content": "Safe isolated test"},
    )
    assert r_note.success is True
    r_prof = default_tool_registry.execute_tool(
        "personal_profile",
        {"action": "set", "key": "favorite_ide", "value": "VSCode"},
    )
    assert r_prof.success is True
