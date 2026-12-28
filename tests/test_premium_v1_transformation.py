"""tests/test_premium_v1_transformation.py
Verification suite for the Premium Desktop AI Transformation:
  - Approved Hedwig palette & Light/Dark/System theme persistence
  - Complete Stock Market removal
  - 5 Unified Modes aggregation (WRITE, ASK, SEE, ACT, ORGANIZE)
  - Thor Mjolnir RGBA cursor asset, 7 cursor designs, hotspot, DPI & persistence
  - Smart Selective Automation Visibility
  - VoiceOS Floating Pill (8 states) & dark charcoal contextual toast stack
  - 6-section WorkspaceWindow dashboard, optional legacy Golden Orb, collapsed Diagnostics
"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PIL import Image
from PyQt6.QtWidgets import QApplication

from core import ai_cursor, design_tokens, unified_modes
from core.boards_engine import DEFAULT_BOARD_SPECS
from core.frame_engine import FrameType
from core.floating_ui import ContextualNotificationManager, FloatingState, FloatingVoicePill


_APP_REF = None


def _qapp():
    global _APP_REF
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    _APP_REF = app
    return app


def test_approved_palette_and_theme_persistence(tmp_path, monkeypatch):
    monkeypatch.setattr(design_tokens, "profile_root", lambda: tmp_path)
    p = design_tokens.LIGHT_PALETTE
    assert p["app_bg"] == "#FFFFFF"
    assert p["secondary_bg"] == "#F6F8FB"
    assert p["floating_bg"] == "#1C1F26"
    assert p["text_primary"] == "#111827"
    assert p["accent"] == "#2563EB"

    saved = design_tokens.save_appearance_prefs({"theme": "dark", "reduced_motion": True, "show_legacy_orb": False})
    assert saved["theme"] == "dark"
    reloaded = design_tokens.load_appearance_prefs()
    assert reloaded["theme"] == "dark"
    assert reloaded["reduced_motion"] is True
    assert reloaded["show_legacy_orb"] is False

    qss_light = design_tokens.build_workspace_qss("light")
    qss_dark = design_tokens.build_workspace_qss("dark")
    assert "#FFFFFF" in qss_light
    assert "#2563EB" in qss_light
    assert "#111318" in qss_dark


def test_stock_market_completely_removed():
    root = Path(__file__).resolve().parent.parent
    assert not (root / "actions" / "stock_market.py").exists()
    assert not (root / "assets" / "icons" / "apps" / "stock.svg").exists()
    assert "stock_market" not in [f.value for f in FrameType]
    assert "market" not in [b["board_id"] for b in DEFAULT_BOARD_SPECS]

    from agent.standing_agents import DEFAULT_AGENT_SPECS, HERMES_30_CAPABILITIES
    assert "stock_market" not in [a["agent_id"] for a in DEFAULT_AGENT_SPECS]
    assert "existing_stock_watchlist_monitor" not in [c[0] for c in HERMES_30_CAPABILITIES]

    from core.morning_briefing import DEFAULT_BRIEFING_CONFIG
    assert "stocks" not in DEFAULT_BRIEFING_CONFIG["sections"]

    from core.fast_intent_router import resolve_fast_intent
    assert resolve_fast_intent("open stock market").get("target") != "stock"

    from core.intent_router import classify_intent
    assert classify_intent("/stock").get("intent") != "STOCK_MARKET"
    assert classify_intent("open stock market").get("intent") != "STOCK_MARKET"


def test_five_unified_modes_aggregation():
    modes = unified_modes.list_unified_modes()
    ids = [m["mode_id"] for m in modes]
    assert ids == ["WRITE", "ASK", "SEE", "ACT", "ORGANIZE"]
    assert unified_modes.classify_tool_mode("whatsapp") == "ACT"
    assert unified_modes.classify_tool_mode("visual_agent") == "SEE"
    assert unified_modes.classify_tool_mode("notes_manager") == "WRITE"
    assert unified_modes.classify_tool_mode("web_search") == "ASK"
    assert unified_modes.classify_tool_mode("college_mode") == "ORGANIZE"
    assert unified_modes.classify_intent_mode("NOTEPAD_WRITE") == "WRITE"


def test_mjolnir_asset_is_genuine_transparent_rgba():
    p = ai_cursor.get_mjolnir_asset_path()
    assert p.exists(), f"Missing Mjolnir asset: {p}"
    im = Image.open(p)
    assert im.mode == "RGBA"
    assert im.size == (256, 256)
    # All 4 outer corners must be fully transparent (alpha == 0)
    for cx, cy in ((0, 0), (255, 0), (0, 255), (255, 255)):
        assert im.getpixel((cx, cy))[3] == 0
    # Center-ish hammer pixels must be opaque
    alpha_hist = im.getchannel("A").histogram()
    assert alpha_hist[255] > 5000


def test_all_seven_cursor_designs_and_persistence(tmp_path, monkeypatch):
    _qapp()
    monkeypatch.setattr(ai_cursor, "profile_root", lambda: tmp_path)
    assert len(ai_cursor.CURSOR_DESIGNS) == 7
    assert ai_cursor.CURSOR_DESIGNS[0].cursor_id == "thor_mjolnir"

    for d in ai_cursor.CURSOR_DESIGNS:
        for dpr in (1.0, 2.0):
            pm = ai_cursor.render_cursor_pixmap(d.cursor_id, 38, dpr=dpr, tilt_deg=-8.0)
            assert not pm.isNull()
            assert pm.width() == int(round(38 * dpr))
        hx, hy = ai_cursor.get_hotspot_for_design(d.cursor_id, 38)
        assert 0.0 <= hx <= 38.0 and 0.0 <= hy <= 38.0

    # Persistence + clamp + reset
    ai_cursor.save_cursor_prefs({"design": "liquid_silver_arrow", "size_px": 99, "visible": False, "smart_visibility": False})
    loaded = ai_cursor.load_cursor_prefs()
    assert loaded["design"] == "liquid_silver_arrow"
    assert loaded["size_px"] == ai_cursor.MAX_CURSOR_SIZE
    assert loaded["visible"] is False
    assert loaded["smart_visibility"] is False

    reset = ai_cursor.reset_cursor_prefs()
    assert reset == {"design": "thor_mjolnir", "size_px": ai_cursor.DEFAULT_CURSOR_SIZE, "visible": True, "smart_visibility": True}


def test_smart_selective_visibility():
    for op in ("open_app", "search_contact", "select_result", "click_button", "type_document", "notepad_write", "enter_search", "switch_window"):
        assert ai_cursor.should_show_cursor(op, smart_visibility=True, cursor_visible=True) is True
    for op in ("ai_processing", "llm_inference", "api_request", "background_calc", "database_query", "tool_selection", "scheduler_tick"):
        assert ai_cursor.should_show_cursor(op, smart_visibility=True, cursor_visible=True) is False
    assert ai_cursor.should_show_cursor("open_app", smart_visibility=True, cursor_visible=False) is False


def test_floating_voice_pill_all_eight_states_and_toasts():
    _qapp()
    pill = FloatingVoicePill()
    try:
        pill.set_state(FloatingState.IDLE)
        assert pill.current_state() == FloatingState.IDLE
        assert pill.is_animating() is False

        pill.set_state(FloatingState.LISTENING, title="Listening...", detail="Call Rahul")
        assert pill.current_state() == FloatingState.LISTENING
        pill.push_audio_level(0.75)

        pill.set_state(FloatingState.THINKING, title="Thinking")
        assert pill.current_state() == FloatingState.THINKING

        pill.set_state(FloatingState.WRITING, title="Writing", detail="Leave application", target_app="Notepad", editable_text="Dear Principal,")
        assert pill.current_state() == FloatingState.WRITING

        pill.set_state(FloatingState.EXECUTING, title="Opening WhatsApp...")
        assert pill.current_state() == FloatingState.EXECUTING

        got = {}
        pill.set_state(
            FloatingState.CONFIRMATION,
            title="Call Rahul?",
            detail="Voice call via WhatsApp Desktop",
            target_app="WhatsApp",
            editable_text="Rahul Sharma",
            on_confirm=lambda v: got.setdefault("val", v),
        )
        pill.param_edit.setText("Rahul Kumar")
        pill.confirm_btn.click()
        assert got["val"] == "Rahul Kumar"

        pill.set_state(FloatingState.COMPLETED, title="Verified")
        assert pill.current_state() == FloatingState.COMPLETED

        pill.set_state(FloatingState.ERROR, title="Action failed", detail="Target not found")
        assert pill.current_state() == FloatingState.ERROR
        pill.cancel_btn.click()
        assert pill.current_state() == FloatingState.IDLE
    finally:
        pill.deleteLater()

    mgr = ContextualNotificationManager()
    try:
        t1 = mgr.push("executing", "Opening WhatsApp...")
        t_dup = mgr.push("executing", "Opening WhatsApp...")
        assert t1 is not None and t_dup is None  # deduplicated
        mgr.push("searching", "Searching for Rahul...")
        mgr.push("completed", "Contact verified.")
        assert mgr.active_count() == 2  # bounded max 2
    finally:
        mgr.clear_all()


def test_workspace_six_nav_items_and_cursor_settings(tmp_path, monkeypatch):
    _qapp()
    monkeypatch.setenv("JARVIS_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr(design_tokens, "profile_root", lambda: tmp_path)
    monkeypatch.setattr(ai_cursor, "profile_root", lambda: tmp_path)
    from workspace_ui import WorkspaceWindow

    win = WorkspaceWindow()
    try:
        assert win.NAV_SECTIONS == ["Home", "Chats", "Actions", "Activity", "Connections", "Settings"]
        assert len(win._rail_buttons) == 6
        assert win.golden_orb.isVisible() is False  # Optional legacy orb off by default
        assert win.floating_pill is not None
        assert win.toast_manager is not None
        assert win.ai_cursor is not None
        assert hasattr(win, "appearance_card")
        assert win.diag_toggle_btn.isChecked() is False

        # Switch live theme Light -> Dark -> Light
        win.apply_appearance_theme("dark")
        assert win._dark_mode is True
        win.apply_appearance_theme("light")
        assert win._dark_mode is False
    finally:
        if win.ai_cursor is not None:
            win.ai_cursor.cancel_and_hide()
            win.ai_cursor.deleteLater()
        if win.floating_pill is not None:
            win.floating_pill.set_state("idle")
            win.floating_pill.deleteLater()
        if win.toast_manager is not None:
            win.toast_manager.clear_all()
        win.close()
        win.deleteLater()
