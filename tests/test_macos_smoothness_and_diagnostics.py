from __future__ import annotations

import math
import os
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _ensure_offscreen_app(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_golden_orb_hz_invariant_timing_and_render_diagnostics(monkeypatch, tmp_path):
    app = _ensure_offscreen_app(monkeypatch, tmp_path)
    from core.orb_widget import GoldenOrbWidget

    orb60 = GoldenOrbWidget()
    orb144 = GoldenOrbWidget()
    try:
        orb60.set_display_refresh_rate(60.0)
        orb144.set_display_refresh_rate(144.0)

        assert orb60._anim_timer.interval() == 17
        assert orb144._anim_timer.interval() == 7

        orb60.show()
        orb144.show()
        orb60.set_state("SPEAKING", "Charon ready")
        orb144.set_state("SPEAKING", "Charon ready")
        app.processEvents()

        # Simulate equal elapsed wall-clock delta (50 ms) as 1x50ms vs 5x10ms ticks
        orb60._phase = 0.0
        orb144._phase = 0.0
        orb60._current_speed = 0.14
        orb144._current_speed = 0.14
        monkeypatch.setattr(orb60._tick_clock, "nsecsElapsed", lambda: 50_000_000)
        monkeypatch.setattr(orb144._tick_clock, "nsecsElapsed", lambda: 10_000_000)

        orb60._on_tick()
        for _ in range(5):
            orb144._on_tick()

        diag = orb144.render_diagnostics()
        for key in ("hz_target", "frame_budget_ms", "total_frames", "dropped_frames", "p50_ms", "p95_ms", "p99_ms"):
            assert key in diag
        assert diag["hz_target"] == 144.0
        assert math.isclose(orb60._phase, orb144._phase, rel_tol=0.08, abs_tol=0.05)
    finally:
        orb60.detach()
        orb144.detach()
        orb60.close()
        orb144.close()
        orb60.deleteLater()
        orb144.deleteLater()
        app.processEvents()


def test_legacy_golden_orb_lazy_timer_lifecycle(monkeypatch, tmp_path):
    app = _ensure_offscreen_app(monkeypatch, tmp_path)
    from core.golden_orb import JarvisGoldenOrbWidget

    w = JarvisGoldenOrbWidget()
    assert not w._timer.isActive()
    w.set_display_refresh_rate(144.0)
    w.show()
    app.processEvents()
    assert w._timer.isActive()
    w.pause()
    assert not w._timer.isActive()
    w.detach()
    w.close()
    w.deleteLater()
    app.processEvents()


def test_workspace_lazy_academic_motion_and_rapid_navigation_stress(monkeypatch, tmp_path):
    app = _ensure_offscreen_app(monkeypatch, tmp_path)
    from workspace_ui import WorkspaceWindow

    t0 = time.perf_counter()
    win = WorkspaceWindow()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 5000.0
    assert win._academic is None  # Deferred out of cold startup critical path

    # Rapid 28-step navigation + multi-resolution resize stress
    for i in range(28):
        win.switch_section(i % 14, defer_refresh=True)
        app.processEvents()
    for w_px, h_px in ((1280, 720), (1366, 768), (1920, 1080)):
        win.resize(w_px, h_px)
        app.processEvents()

    diag = win._motion.diagnostics()
    for k in ("hz", "frame_budget_ms", "tick_interval_ms", "p50_ms", "p95_ms", "p99_ms", "avg_frame_ms", "dropped_frames"):
        assert k in diag
    assert win.center_stack.currentWidget().graphicsEffect() is None

    # Property initializes Academic lazily on demand
    acad = win.academic
    assert acad is not None
    assert win._academic is acad

    win._motion.pause_all()
    win._prepare_app_shutdown()
    win.close()
    win.deleteLater()
    app.processEvents()


def test_diagnostics_card_auth_required_and_secret_redaction(monkeypatch, tmp_path):
    app = _ensure_offscreen_app(monkeypatch, tmp_path)
    from workspace_ui import WorkspaceWindow
    from core.runtime_supervisor import get_runtime_supervisor

    win = WorkspaceWindow()
    win._cached_google_details = (
        {"status": "RECONNECT_REQUIRED", "email": "testuser@gmail.com"},
        {"status": "CONNECTED", "email": "testuser@snu.edu.in"},
        "UNCONFIGURED",
        time.monotonic(),
    )
    sup = get_runtime_supervisor()
    try:
        sup.record_failure(
            "CLOUD PROVIDER",
            offline=False,
            error_msg="Bearer tok_secret_abc1234567890 AIzaSyDummySecretValue12345678901234",
            category="TEST_AUTH",
        )
        win._refresh_diagnostics_ui()
        txt = win.diag_summary_lbl.text()
        assert "Overall:" in txt
        assert "Tools: 31" in txt
        assert "Voice: Charon" in txt
        assert "Google Personal: RECONNECT_REQUIRED" in txt
        assert "Display:" in txt
        assert "AIzaSyDummySecretValue" not in txt
        assert "token" not in txt.lower()
    finally:
        sup.reset_circuit_breaker("CLOUD PROVIDER")
        sup.record_success("CLOUD PROVIDER", provider="Gemini", latency_ms=10.0)
        win._prepare_app_shutdown()
        win.close()
        win.deleteLater()
        app.processEvents()


def test_ollama_num_ctx_consistency_and_coding_single_llm_pass(monkeypatch):
    from core.command_pipeline import process_user_command
    from core.ai_multitier_engine import get_ai_engine
    from core.ollama_provider import get_ollama_provider

    eng = get_ai_engine()
    eng._warmed_models.clear()
    monkeypatch.setattr(eng, "llm_provider", "ollama")
    monkeypatch.setattr(eng, "ollama_enabled", True)
    monkeypatch.setattr(eng, "prefer_cloud", False)

    seen_calls = []

    def fake_gen_ollama(**kwargs):
        seen_calls.append(kwargs)
        return {"success": True, "text": "def fact(n): return 1", "model_used": "qwen2.5:7b"}

    prov = get_ollama_provider()
    with patch("core.command_pipeline.is_ollama_available", return_value=True), patch(
        "core.ollama_provider.is_ollama_available", return_value=True
    ), patch("core.ollama_provider.generate_ollama_response", side_effect=fake_gen_ollama), patch.object(
        prov, "generate_structured_action", side_effect=AssertionError("Must not double-call planner for pure coding QA")
    ):
        res = process_user_command("Write a Python function to compute factorial of n", source="cli")

    assert res["success"] is True
    assert len(seen_calls) == 1
    assert "qwen2.5:7b" in eng._warmed_models


def test_app_icon_disk_png_cache_and_dwm_telemetry_safe(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication, QMainWindow
    from core import app_icons
    from workspace_ui import _DisplayMotionController

    app = QApplication.instance() or QApplication([])
    app_icons._ICON_CACHE.clear()
    app_icons._PIXMAP_CACHE.clear()
    ico = app_icons.get_app_icon("settings", size=18)
    assert not ico.isNull()
    cached_pngs = list((tmp_path / "local" / "JARVIS" / "cache" / "icons_v1").glob("settings_*.png"))
    assert cached_pngs

    # Clear memory cache and verify second load reads from cached PNG cleanly
    app_icons._ICON_CACHE.clear()
    app_icons._PIXMAP_CACHE.clear()
    ico2 = app_icons.get_app_icon("settings", size=18)
    assert not ico2.isNull()

    win = QMainWindow()
    try:
        mc = _DisplayMotionController(win)
        diag = mc.diagnostics()
        assert diag["hz"] > 0
        assert isinstance(diag["dwm"], dict)
    finally:
        win.close()
        win.deleteLater()
        app.processEvents()
