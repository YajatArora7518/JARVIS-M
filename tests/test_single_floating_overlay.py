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

        # Driving voice state to LISTENING must show ONLY the new FloatingVoicePill, never the legacy beacon
        win._display_runtime_state("LISTENING")
        comp.set_voice("LISTENING")
        app.processEvents()
        assert win.floating_pill.isVisible() is True
        assert comp.orb.isVisible() is False
        assert comp.pill.isVisible() is False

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
