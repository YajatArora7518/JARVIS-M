"""Regression tests guaranteeing final approved Aurora Glass floating interface,
single authoritative controller (zero duplicate overlays), real mic mute/unmute sync,
Talk to JARVIS button, and realistic Thor Mjolnir cursor transparency."""
from __future__ import annotations

import os
import sys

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
        assert win.floating_pill is not None
        assert comp._legacy_overlay_enabled() is False
        assert comp.orb.isVisible() is False
        assert comp.pill.isVisible() is False
        assert not comp.orb._anim_timer.isActive()

        # Unmuted LISTENING shows ONLY Aurora Glass capsule
        win.muted = False
        win._display_runtime_state("LISTENING")
        comp.set_voice("LISTENING")
        app.processEvents()
        assert win.floating_pill.isVisible() is True
        assert win.floating_pill.current_state().value == "listening"
        assert win.floating_pill.status_lbl.text() == "Listening..."
        assert comp.orb.isVisible() is False
        assert comp.pill.isVisible() is False

        # Muting prevents Listening and shows "Mic muted" cleanly
        win._display_mute(True)
        win.muted = True
        win._display_runtime_state("LISTENING")
        app.processEvents()
        assert win.floating_pill.current_state().value == "muted"
        assert win.floating_pill.status_lbl.text() == "Mic muted"
        assert not win.floating_pill.is_animating()
        assert win.floating_pill.mic_btn.is_muted() is True
        assert "Mic muted" in win.talk_to_jarvis_btn.text()

        # Unmuting returns cleanly to Ready
        win.muted = False
        win._display_mute(False)
        app.processEvents()
        assert win.floating_pill.current_state().value == "ready"
        assert win.talk_to_jarvis_btn.text() == "Talk to JARVIS"
        comp.shutdown()
    finally:
        win.floating_pill.set_state("idle")
        win.close()
        app.processEvents()


def test_home_hero_has_talk_to_jarvis_and_clean_dashboard(tmp_path, monkeypatch):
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
        assert hasattr(win, "talk_to_jarvis_btn")
        assert win.talk_to_jarvis_btn.text() in ("Talk to JARVIS", "Talk to JARVIS (Mic muted)")
        assert win.chat_sidebar.isHidden() is True
        assert win.right_frames_pane.isHidden() is True

        win._open_chat()
        app.processEvents()
        assert win._force_home_hero is False
        assert win.chat_sidebar.isHidden() is False

        win._rail_buttons[0].click()
        app.processEvents()
        assert win._force_home_hero is True
        assert win._has_welcome_hero is True
        assert win.chat_sidebar.isHidden() is True
    finally:
        win.close()
        app.processEvents()


def test_aurora_glass_tokens_waveform_and_all_states():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _qapp()
    from core.floating_ui import (
        ACCENT_LAVENDER,
        AURORA_CENTER,
        AURORA_LEFT,
        AURORA_RIGHT,
        FloatingState,
        FloatingVoicePill,
        MUTED_BG,
        MUTED_ICON,
        TEXT_PRIMARY,
    )

    # Exact approved Aurora Glass color freeze
    assert AURORA_LEFT.name().lower() == "#e2f5ff"
    assert AURORA_CENTER.name().lower() == "#f2e7ff"
    assert AURORA_RIGHT.name().lower() == "#e6faf0"
    assert ACCENT_LAVENDER.name().lower() == "#8475ba"
    assert TEXT_PRIMARY.lower() == "#42465c"
    assert MUTED_BG.name().lower() == "#fadde2"
    assert MUTED_ICON.name().lower() == "#bd5867"

    pill = FloatingVoicePill()
    try:
        assert pill.capsule.width() == 336 and pill.capsule.height() == 52

        # Listening stays 0 Hz when quiet and tracks real mic amplitude
        pill.set_state(FloatingState.LISTENING, title="Listening...")
        assert not pill.is_animating()
        assert all(v <= 0.08 for v in pill.wave._levels)
        pill.push_audio_level(0.75)
        assert max(pill.wave._levels) == pytest.approx(0.75, abs=0.01)

        # Writing without real % uses honest indeterminate range (0, 0)
        pill.set_state(FloatingState.WRITING, title="Preparing text...", target_app="Notepad")
        assert pill.progress.minimum() == 0 and pill.progress.maximum() == 0
        pill.set_state(FloatingState.WRITING, title="Preparing text...", target_app="Notepad", progress=45)
        assert pill.progress.maximum() == 100 and pill.progress.value() == 45

        # Muted state blocks Listening and stops waveform
        pill.set_muted(True)
        pill.set_state(FloatingState.LISTENING)
        assert pill.current_state() == FloatingState.MUTED
        assert pill.status_lbl.text() == "Mic muted"
        assert not pill.is_animating()
        pill.push_audio_level(0.95)
        assert all(v <= 0.08 for v in pill.wave._levels)
        pill.set_muted(False)

        # All other states render cleanly
        for st in (
            FloatingState.READY,
            FloatingState.THINKING,
            FloatingState.SEARCHING,
            FloatingState.TRANSCRIBING,
            FloatingState.EXECUTING,
            FloatingState.CONFIRMATION,
            FloatingState.SPEAKING,
            FloatingState.COMPLETED,
            FloatingState.ERROR,
            FloatingState.CANCELLED,
            FloatingState.IDLE,
        ):
            pill.set_state(st)
            assert pill.current_state() == st
        assert pill.isVisible() is False
        assert not pill.is_animating()
    finally:
        pill.set_state(FloatingState.IDLE)
        pill.deleteLater()


def test_mjolnir_cursor_genuine_transparency_and_no_checkerboard():
    from PIL import Image
    from core.ai_cursor import CURSOR_DESIGNS, get_hotspot_for_design, get_mjolnir_asset_path

    assert len(CURSOR_DESIGNS) == 7
    p = get_mjolnir_asset_path()
    assert p.exists()
    img = Image.open(p).convert("RGBA")
    w, h = img.size
    for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        assert img.getpixel((x, y))[3] == 0, f"Corner ({x},{y}) not transparent!"
    hx, hy = get_hotspot_for_design("thor_mjolnir", 38)
    assert 0 <= hx <= 38 and 0 <= hy <= 38
