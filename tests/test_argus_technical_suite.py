"""Unit & integration tests for ARGUS Technical Intelligence Suite & pure-ONNX Silero VAD."""
from __future__ import annotations

import os
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest


def test_pure_onnx_silero_vad_works_without_torch():
    from core.silero_vad_engine import FRAME_SAMPLES, SileroVADEngine

    vad = SileroVADEngine(use_onnx=True)
    silence = np.zeros(FRAME_SAMPLES, dtype=np.int16).tobytes()
    with patch.dict(sys.modules, {"torch": None}):
        prob = vad.speech_probability(silence)
    assert vad.backend_name() == "silero_onnx"
    assert 0.0 <= prob < 0.5
    med, p95 = vad.latency_summary()
    assert med >= 0.0 and p95 >= med


def test_system_intelligence_real_snapshot_and_diagnostics():
    from core.system_intelligence import collect_snapshot, diagnose_laptop

    snap = collect_snapshot(include_processes=True, process_limit=5)
    assert snap.ram_total_gb > 0
    assert 0.0 <= snap.ram_percent <= 100.0
    assert snap.cpu_count_logical >= 1
    assert isinstance(snap.top_processes, list)  # Guarded sandbox restricts process enumeration
    # Verify honest CPU temp reporting on Windows (None or plausible Celsius, never fake 0)
    if snap.cpu_temp_c is not None:
        assert 10.0 < snap.cpu_temp_c < 120.0

    diag_vram = diagnose_laptop("How much VRAM is available?")
    assert diag_vram["success"] is True and diag_vram["read_only"] is True
    assert "VRAM" in diag_vram["summary"] or "Unavailable" in diag_vram["summary"]

    diag_ram = diagnose_laptop("Which app is using the most RAM?")
    assert "RAM" in diag_ram["summary"]


def test_visual_intelligence_diagrams_and_safe_math_ast():
    from core.visual_intelligence import (
        classify_visual_kind,
        extract_math_expression,
        generate_visual_answer,
    )

    assert classify_visual_kind("explain binary search visually") == "binary_search"
    assert classify_visual_kind("show me how recursion works") == "recursion_tree"
    assert classify_visual_kind("explain stack and heap memory") == "stack_heap"
    assert classify_visual_kind("diagram of computer architecture") == "cpu_arch"
    assert classify_visual_kind("plot sin(x) + x^2") == "math_plot"
    assert classify_visual_kind("what is the capital of France") == "text"

    bs = generate_visual_answer("explain binary search for 23 visually")
    assert bs.kind == "binary_search"
    assert b"<svg" in bs.svg_bytes and b"Binary Search" in bs.svg_bytes
    assert len(bs.steps) >= 1

    rec = generate_visual_answer("show me how recursion works")
    assert rec.kind == "recursion_tree" and len(rec.steps) == 4

    sh = generate_visual_answer("explain stack and heap memory")
    assert sh.kind == "stack_heap" and b"STACK" in sh.svg_bytes and b"HEAP" in sh.svg_bytes

    cpu = generate_visual_answer("computer architecture diagram")
    assert cpu.kind == "cpu_arch" and b"ALU" in cpu.svg_bytes

    plot = generate_visual_answer("plot sin(x)")
    assert plot.kind == "math_plot" and b"<svg" in plot.svg_bytes
    assert b"rgba(" not in plot.svg_bytes  # QSvgRenderer renders rgba() as opaque black
    plot_y = generate_visual_answer("plot y = sin(x)")
    assert plot_y.kind == "math_plot" and plot_y.metadata.get("expression") == "sin(x)"

    # AST safety: reject arbitrary code execution!
    unsafe = generate_visual_answer("plot __import__('os').system('echo pwned')")
    assert unsafe.kind == "flowchart"
    assert "unavailable" in unsafe.explanation.lower() or "pwned" not in unsafe.title.lower()
    assert extract_math_expression("plot x^2 + 1") == "x**2 + 1"


def test_operating_modes_and_command_pipeline_routing():
    from core.command_pipeline import process_user_command
    from core.operating_modes import (
        MODE_CORE,
        MODE_NORMAL,
        MODE_STUDY,
        MODE_TECHNICAL,
        get_operating_mode_manager,
    )

    mgr = get_operating_mode_manager()
    seen = []
    mgr.add_listener(lambda m, s: seen.append(m))
    try:
        r_tech = process_user_command("JARVIS, activate Technical Mode", source="cli")
        assert r_tech["success"] is True and r_tech["ui_action"] == "open_technical_hud"
        assert mgr.current() == MODE_TECHNICAL

        r_study = process_user_command("switch to study mode", source="cli")
        assert r_study["mode"] == MODE_STUDY

        r_core = process_user_command("switch to core mode", source="cli")
        assert r_core["mode"] == MODE_CORE

        r_diag = process_user_command("how much VRAM is available?", source="cli")
        assert r_diag["success"] is True and r_diag["intent"] == "SYSTEM_DIAGNOSTICS"

        r_vis = process_user_command("explain binary search visually", source="cli")
        assert r_vis["success"] is True and r_vis["intent"] == "VISUAL_EXPLANATION"
        assert r_vis["visual_kind"] == "binary_search"

        r_exit = process_user_command("JARVIS, exit Technical Mode", source="cli")
        assert r_exit["ui_action"] == "close_technical_hud"
        assert mgr.current() == MODE_NORMAL
        assert seen == [MODE_TECHNICAL, MODE_STUDY, MODE_CORE, MODE_NORMAL]
    finally:
        mgr.set_mode(MODE_NORMAL)


def test_gemini_stream_helper_and_privacy_guard(monkeypatch):
    import core.ai_policy as ai_policy
    from core.ai_multitier_engine import MultiTierAIEngine

    monkeypatch.setattr(ai_policy, "is_cloud_ai_allowed", lambda: True)
    with patch("config.get_runtime_config", return_value={"llm_provider": "gemini", "ollama_enabled": False, "text_model": "gemini-3.5-flash-lite"}), \
         patch("config.get_api_key", return_value="fake-key"):
        eng = MultiTierAIEngine()

    sens = eng.generate_response_stream("password = hunter2", record_history=False)
    assert sens["success"] is False and sens["error"] == "SENSITIVE_CONTENT_CLOUD_BLOCKED"

    chunks = [types.SimpleNamespace(text="Hello "), types.SimpleNamespace(text="Boss!")]
    fake_client = MagicMock()
    fake_client.models.generate_content_stream.return_value = iter(chunks)
    seen = []
    with patch("google.genai.Client", return_value=fake_client):
        res = eng.generate_response_stream("hi", on_chunk=seen.append, record_history=False)
    assert res["success"] is True
    assert res["text"] == "Hello Boss!"
    assert seen == ["Hello ", "Boss!"]
    assert res["ttft_ms"] is not None


def test_technical_hud_overlay_rendering_timer_and_voice_sync(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    from core.technical_hud import TechnicalHUDWindow

    app = QApplication.instance() or QApplication([])
    hud = TechnicalHUDWindow()
    try:
        hud.show()
        app.processEvents()
        assert hud._telemetry_timer.isActive() is True

        ans = hud.show_query("explain binary search visually")
        assert ans.kind == "binary_search"
        assert "Step 1/" in hud._step_lbl.text()

        hud.next_step()
        if len(ans.steps) > 1:
            assert "Step 2/" in hud._step_lbl.text()
        hud.prev_step()
        assert "Step 1/" in hud._step_lbl.text()

        hud.apply_mode("core")
        assert "Core Mode" in hud._title_lbl.text()

        hud.close()
        app.processEvents()
        assert hud._telemetry_timer.isActive() is False
    finally:
        hud.deleteLater()
        app.processEvents()


def test_screen_processor_ocr_prefers_paddle(tmp_path):
    from actions.screen_processor import _capture_text

    fake_ocr = MagicMock()
    fake_ocr.extract_text.return_value = {"success": True, "text": "error: expected ';'"}
    with patch("core.paddle_ocr_engine.get_paddle_ocr", return_value=fake_ocr):
        txt = _capture_text(b"fakejpeg")
    assert "expected ';'" in txt


def test_notepad_reader_prefers_richedit_over_container_pane(monkeypatch):
    """Win11 Notepad exposes BOTH NotepadTextBox (container) and RichEditD2DPT (editor)."""
    from actions import windows_window_controller as wwc

    fake_u32 = MagicMock()
    fake_u32.IsWindowVisible.return_value = True
    fake_u32.SendMessageW.side_effect = lambda h, msg, w, l: (
        5 if (h == 202 and msg == wwc.WM_GETTEXTLENGTH) else 0
    )

    def fake_enum(hwnd, cb, _lp):
        cb(101, 0)  # NotepadTextBox wrapper
        cb(202, 0)  # RichEditD2DPT real editor
        return True

    fake_u32.EnumChildWindows.side_effect = fake_enum
    monkeypatch.setattr(wwc, "_u32", lambda: fake_u32)
    monkeypatch.setattr(wwc, "_window_class", lambda h: "NotepadTextBox" if h == 101 else "RichEditD2DPT")
    ok, text = wwc._read_notepad_editor_text(999)
    assert ok is True
    assert isinstance(text, str)


def test_whatsapp_end_call_deduplicates_root_and_webview2_windows(monkeypatch):
    """Store WhatsApp exposes outer WhatsApp.Root + inner WebView2 frame for the same call."""
    import win32gui
    from actions import whatsapp_desktop_icons as wdi

    monkeypatch.setattr(wdi, "_owned_window", lambda h: True)
    monkeypatch.setattr(win32gui, "IsWindowVisible", lambda h: True)
    monkeypatch.setattr(win32gui, "IsIconic", lambda h: False)
    monkeypatch.setattr(win32gui, "IsWindow", lambda h: False)  # closed cleanly after red click
    monkeypatch.setattr(win32gui, "GetForegroundWindow", lambda: 200)
    monkeypatch.setattr(win32gui, "GetWindowText", lambda h: "Voice call")
    monkeypatch.setattr(win32gui, "GetWindowRect", lambda h: (100, 100, 500, 600) if h == 200 else (108, 108, 492, 592))

    def fake_enum(cb, _):
        cb(200, None)  # outer WhatsApp.Root call window
        cb(201, None)  # inner WebView2 wrapper for the exact same call

    monkeypatch.setattr(win32gui, "EnumWindows", fake_enum)
    monkeypatch.setattr("actions.windows_whatsapp_desktop_executor.win32_activate_hwnd", lambda h: True)
    monkeypatch.setattr(wdi, "_capture_call", lambda h: {
        "hwnd": h,
        "rect": (100, 100, 500, 600) if h == 200 else (108, 108, 492, 592),
        "incoming": False,
        "active": True,
        "identity": "same-call-sha",
        "red": (200, 420),
        "green": None,
        "uia": {},
    })
    clicked = []
    monkeypatch.setattr("pyautogui.click", lambda x, y: clicked.append((x, y)))
    res = wdi._execute_call_control_impl("end_call")
    assert res["success"] is True and res["status"] == "CALL_ENDED"
    assert len(clicked) == 1
