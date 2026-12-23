"""Regression tests guaranteeing a single authoritative floating voice interface
and faithful dashboard / overlay / cursor invariants."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

_APP_REF = None


def _qapp():
    global _APP_REF
    from PyQt6.QtWidgets import QApplication
    _APP_REF = QApplication.instance() or QApplication(sys.argv)
    return _APP_REF


def test_single_floating_overlay_suppresses_legacy_beacon(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_SMOKE_ISOLATED", "1")
    app = _qapp()
    from workspace_ui import WorkspaceWindow
    from core.orb_companion import Companion

    win = WorkspaceWindow()
    try:
        comp = Companion(win)
        win.companion = comp
        comp.prefs["visible"] = True
        comp.apply()
        # Legacy black/gold beacon pill MUST be suppressed when FloatingVoicePill is active!
        assert win.floating_pill is not None
        assert comp._legacy_overlay_enabled() is False
        assert comp.orb.isVisible() is False
        assert comp.pill.isVisible() is False
        assert not comp.orb._anim_timer.isActive()

        # Driving voice state to LISTENING must show ONLY the new VoiceOS notch/floating UI, never the legacy beacon
        win._display_runtime_state("LISTENING")
        comp.set_voice("LISTENING")
        app.processEvents()
        assert win.floating_pill.isVisible() is True
        assert win.floating_pill.current_state().value == "compact_listening"
        assert win.floating_pill.notch.isVisible() is True
        assert win.floating_pill.siri_panel.isVisible() is False
        assert comp.orb.isVisible() is False
        assert comp.pill.isVisible() is False

        # Alt+Space / toggle expands compact notch into classic macOS Siri panel
        win._toggle_floating_listening()
        app.processEvents()
        assert win.floating_pill.current_state().value == "listening"
        assert win.floating_pill.siri_panel.isVisible() is True
        assert win.floating_pill.notch.isVisible() is False

        # Partial speech transitions cleanly to translucent blue Transcribing card
        win._on_orb_partial_ui("open notepad")
        app.processEvents()
        assert win.floating_pill.current_state().value == "transcribing"
        assert win.floating_pill.card.isVisible() is True
        assert win.floating_pill.transcript_lbl.text() == "open notepad"

        # Switching to IDLE hides the floating pill cleanly with zero idle animation
        win._display_runtime_state("IDLE")
        comp.set_voice("IDLE")
        app.processEvents()
        assert win.floating_pill.isVisible() is False
        assert not win.floating_pill.is_animating()
        assert comp.orb.isVisible() is False
        comp.shutdown()
    finally:
        win.close()
        app.processEvents()


def test_home_hero_forces_clean_dashboard_even_with_old_chats(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_SMOKE_ISOLATED", "1")
    app = _qapp()
    from workspace_ui import WorkspaceWindow

    win = WorkspaceWindow()
    try:
        assert win._force_home_hero is True
        assert win._has_welcome_hero is True
        assert len(win._rail_buttons) == 6
        assert win.chat_sidebar.isHidden() is True
        assert win.right_frames_pane.isHidden() is True

        # Clicking Chats opens the chat view with sidebar
        win._open_chat()
        app.processEvents()
        assert win._force_home_hero is False
        assert win.chat_sidebar.isHidden() is False

        # Clicking Home button returns to the clean "What can I help with?" dashboard
        win._rail_buttons[0].click()
        app.processEvents()
        assert win._force_home_hero is True
        assert win._has_welcome_hero is True
        assert win.chat_sidebar.isHidden() is True
        assert win.right_frames_pane.isHidden() is True
    finally:
        win.close()
        app.processEvents()


def test_floating_waveform_stays_flat_when_quiet_and_moves_with_real_audio():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _qapp()
    from core.floating_ui import FloatingState, FloatingVoicePill

    pill = FloatingVoicePill()
    try:
        pill.set_state(FloatingState.LISTENING, title="Listening...", detail="Test transcript")
        # Quiet listening does NOT run a fake timer loop
        assert not pill.is_animating()
        assert all(v <= 0.08 for v in pill.wave._levels)
        pill.push_audio_level(0.75)
        assert max(pill.wave._levels) == pytest.approx(0.75, abs=0.01)

        # Writing without real % uses honest indeterminate range (0, 0)
        pill.set_state(FloatingState.WRITING, title="Writing...", target_app="Notepad (Active)")
        assert pill.progress.minimum() == 0 and pill.progress.maximum() == 0

        # Real measurable progress switches cleanly to determinate (0, 100)
        pill.set_state(FloatingState.WRITING, title="Writing...", target_app="Notepad (Active)", progress=45)
        assert pill.progress.maximum() == 100 and pill.progress.value() == 45
    finally:
        pill.set_state(FloatingState.IDLE)


def test_floating_all_11_states_notch_siri_and_blue_cards():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _qapp()
    from core.floating_ui import (
        FloatingState,
        FloatingVoicePill,
        NOTCH_BG,
        SUCCESS_GREEN,
        TEXT_PRIMARY,
    )

    assert len(list(FloatingState)) == 11
    assert NOTCH_BG.name().lower() == "#101012"
    assert SUCCESS_GREEN.lower() == "#34a873"
    assert TEXT_PRIMARY.lower() == "#f5f7fa"

    pill = FloatingVoicePill()
    try:
        # Compact VoiceOS black notch: no permanent text/buttons, hover reveals controls
        pill.set_state(FloatingState.COMPACT_LISTENING, target_app="VS Code")
        assert pill.notch.isVisible() is True
        assert pill.notch.expand_btn.isVisible() is False
        assert pill.notch.close_btn.isVisible() is False
        assert not pill.is_animating()
        pill.notch.set_hovered(True)
        assert pill.notch.expand_btn.isVisible() is True
        assert pill.notch.close_btn.isVisible() is True
        pill.notch.set_hovered(False)
        pill.push_audio_level(0.68)
        assert max(pill.notch.notch_wave._levels) == pytest.approx(0.68, abs=0.01)

        # Classic macOS Siri expanded panel: quiet resting stays 0 Hz, real audio moves ribbon
        pill.set_state(FloatingState.LISTENING, title="Go ahead, I’m listening...")
        assert pill.siri_panel.isVisible() is True
        assert pill.siri_title_lbl.text() == "Go ahead, I’m listening..."
        assert not pill.is_animating()
        pill.push_audio_level(0.82)
        assert max(pill.wave._levels) == pytest.approx(0.82, abs=0.01)
        assert pill.wave.is_active_motion() is True

        # Translucent blue Transcribing card
        pill.set_state(FloatingState.TRANSCRIBING, target_app="Notepad", detail="Write a short note")
        assert pill.card.isVisible() is True
        assert pill.transcript_lbl.text() == "Write a short note"

        # Cancelled dismisses cleanly
        pill.set_state(FloatingState.CANCELLED, title="Action Cancelled")
        assert pill.current_state() == FloatingState.CANCELLED
        pill.set_state(FloatingState.IDLE)
        assert pill.isVisible() is False
        assert not pill.is_animating()
    finally:
        pill.set_state(FloatingState.IDLE)
        pill.deleteLater()


def test_mjolnir_cursor_genuine_transparency_and_no_checkerboard():
    from PIL import Image
    from core.ai_cursor import get_mjolnir_asset_path, get_hotspot_for_design, CURSOR_DESIGNS

    assert len(CURSOR_DESIGNS) == 7
    p = get_mjolnir_asset_path()
    assert p.exists()
    img = Image.open(p).convert("RGBA")
    w, h = img.size
    for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        assert img.getpixel((x, y))[3] == 0, f"Corner ({x},{y}) not transparent!"
    hx, hy = get_hotspot_for_design("thor_mjolnir", 38)
    assert 0 <= hx <= 38 and 0 <= hy <= 38
