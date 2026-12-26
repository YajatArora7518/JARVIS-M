"""P0-3.e tests: WhatsApp call confirmation, strict 1-3 char resolution, timeouts, and simulated window states."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _locator(count_val=0, visible=True):
    loc = MagicMock()
    loc.filter.return_value = loc
    loc.count = AsyncMock(return_value=count_val)
    loc.click = AsyncMock()
    return loc


def test_p0_3e_mandatory_confirmation_no_yes_and_unrelated_reply():
    from core.command_pipeline import process_user_command, reset_conversation_context

    reset_conversation_context()
    with patch("actions.windows_whatsapp_desktop_executor.resolve_contact_ambiguity", return_value={"status": "RESOLVED", "contact": "Trusted Friend"}), patch(
        "core.command_pipeline.default_tool_registry.execute_tool"
    ) as exec_mock:
        ask = process_user_command("Call Trusted Friend on WhatsApp", source="voice")
        assert ask["status"] == "CONFIRMATION_REQUIRED"
        assert ask["message"] == "Call Trusted Friend? Yes/No"
        exec_mock.assert_not_called()

        declined = process_user_command("No", source="voice")
        assert declined["status"] == "CANCELLED"
        exec_mock.assert_not_called()

        # Ask again, then say an unrelated phrase -> does NOT place call!
        ask2 = process_user_command("Call Trusted Friend on WhatsApp", source="voice")
        assert ask2["requires_confirmation"] is True
        other = process_user_command("What time is it?", source="voice")
        assert other is not None
        exec_mock.assert_not_called()


def test_p0_3e_short_query_ki_strict_resolution_and_top3_ambiguity(tmp_path, monkeypatch):
    from actions import windows_whatsapp_desktop_executor as wa
    from core import command_pipeline as cp

    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    # "Ankit" contains substring "ki" — must NEVER match "Ki"!
    cfg_dir.joinpath("important_contacts.json").write_text(
        '{"important_contacts": ["Ankit Sharma", "Kiran Nair", "Kirat Verma", "Ki Singh", "Ki Rao", "Ki Das"], "contact_aliases": {"Mumma": {"aliases": ["mom"], "display_name": "Sunita Devi"}}}',
        encoding="utf-8",
    )
    monkeypatch.setattr("core.user_storage.profile_root", lambda: tmp_path)

    # Substring-only match in another word ("Ankit") is NOT matched; 3 matching token entries capped at top 3!
    res_ki = wa.resolve_contact_ambiguity("Ki", exact=True)
    assert res_ki["status"] == "AMBIGUOUS_CONTACT"
    assert len(res_ki["matches"]) == 3
    assert all("Ankit" not in m for m in res_ki["matches"])

    # Hinglish "Ki ko call lagao" when only unrelated names exist -> CONTACT_NOT_FOUND
    cfg_dir.joinpath("important_contacts.json").write_text(
        '{"important_contacts": ["Ankit Sharma"], "contact_aliases": {"Mumma": {"aliases": ["mom"], "display_name": "Sunita Devi"}}}',
        encoding="utf-8",
    )
    cp.reset_conversation_context()
    hinglish_res = cp.process_user_command("WhatsApp pe Ki ko call lagao", source="voice")
    assert hinglish_res["success"] is False
    assert hinglish_res["status"] == "CONTACT_NOT_FOUND"

    # Nickname/alias resolution resolves full display name and still asks "Call Sunita Devi? Yes/No"
    alias_ask = cp.process_user_command("WhatsApp pe mom ko call lagao", source="voice")
    assert alias_ask["status"] == "CONFIRMATION_REQUIRED"
    assert alias_ask["message"] == "Call Sunita Devi? Yes/No"


def test_p0_3e_timeout_names_step_and_inflight_reports_working():
    from core.execution_control import ExecutionStopped
    from core.tool_registry import Tool, default_tool_registry
    from actions import windows_whatsapp_desktop_executor as wa

    wa._CURRENT_CALL_STAGE = "open_chat"
    try:
        with patch.object(default_tool_registry, "get_tool"), patch(
            "actions.windows_whatsapp_desktop_executor.find_running_whatsapp", return_value=12345
        ), patch("core.tool_registry.bounded_call", side_effect=ExecutionStopped("TIMED_OUT", True)):
            wa_tool = Tool(name="whatsapp", description="wa", parameters={}, execute_func=lambda *a, **k: {})
            res = wa_tool.execute({"action": "voice_call", "contact": "Fixture"})
        assert res.success is False
        assert "open_chat" in res.message
        assert "Execution wait ended" not in res.message
        assert "handler is still active" not in res.message
        assert res.data["timed_out_step"] == "open_chat"
    finally:
        wa._CURRENT_CALL_STAGE = "idle"

    # Double call request while lock held reports "Still working on the call to <name>"
    assert wa._COMMUNICATION_LOCK.acquire(False)
    wa._IN_FLIGHT_CALL_CONTACT = "Fixture Contact"
    try:
        dup = wa.windows_whatsapp_desktop_executor.execute_voice_call("Fixture Contact")
        assert dup["status"] == "CALL_IN_PROGRESS"
        assert dup["message"] == "Still working on the call to Fixture Contact."
    finally:
        wa._IN_FLIGHT_CALL_CONTACT = None
        wa._COMMUNICATION_LOCK.release()


def test_p0_3e_qr_first_run_and_call_phase_separation():
    from actions.whatsapp_desktop_dom import execute_desktop_page

    # 1. QR login detected cleanly
    qr_page = MagicMock()
    qr_page.locator.side_effect = lambda sel: _locator(0 if sel == "#side" else 1)
    qr_res = asyncio.run(execute_desktop_page(qr_page, "voice_call", "Fixture"))
    assert qr_res["status"] == "WHATSAPP_QR_LOGIN_REQUIRED"

    # 2. First-run screen detected cleanly
    welcome_page = MagicMock()
    welcome_page.locator.return_value = _locator(0)
    welcome_page.get_by_text.return_value = _locator(1)
    fr_res = asyncio.run(execute_desktop_page(welcome_page, "voice_call", "Fixture"))
    assert fr_res["status"] == "WHATSAPP_FIRST_RUN"

    # 3. Call phase separation: started vs ringing vs connected
    for is_ring, is_conn, exp_phase, exp_peer in [
        (False, False, "INITIATING_CALL", False),
        (True, False, "RINGING", False),
        (False, True, "CONNECTED", True),
    ]:
        call_page = MagicMock()
        side_loc = _locator(1)
        side_loc.get_by_text.return_value = _locator(1)
        call_page.locator.return_value = side_loc
        voice_btn = _locator(1)
        end_btn = _locator(1)
        ring_loc = _locator(1 if is_ring else 0)
        conn_loc = _locator(1 if is_conn else 0)

        def _by_role(role, name=None):
            pat = getattr(name, "pattern", "")
            return voice_btn if "Voice" in pat else end_btn

        def _by_text(pattern):
            pat = getattr(pattern, "pattern", "")
            return ring_loc if "Ringing" in pat else conn_loc

        call_page.get_by_role.side_effect = _by_role
        call_page.get_by_text.side_effect = _by_text
        res = asyncio.run(execute_desktop_page(call_page, "voice_call", "Fixture", current_only=True))
        assert res["success"] is True and res["verified"] is True
        assert res["call_phase"] == exp_phase
        assert res["peer_connected"] is exp_peer
