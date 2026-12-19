"""Targeted regression checks for jarvis-0.12.3-rc.8 (shutdown gate, llama3.1:8b prewarm, Qt isolation)."""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_shutdown_jarvis_registered_security_gated_and_logs_exit(caplog):
    from core.exit_audit import is_explicit_jarvis_shutdown_phrase
    from core.register_tools import initialize_all_tools
    from core.security import RiskLevel, SecurityManager
    from core.tool_registry import ToolRegistry, default_tool_registry

    initialize_all_tools()
    # Registered in ToolRegistry, HIGH risk, excluded from 31 capability count
    assert default_tool_registry.has_tool("shutdown_jarvis")
    assert default_tool_registry.get_tool("shutdown_jarvis").risk_level == RiskLevel.HIGH
    assert len(default_tool_registry.list_tools()) == 31
    assert "shutdown_jarvis" in default_tool_registry.list_tools(include_lifecycle=True)

    # No os._exit anywhere in main.py
    main_src = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "os._exit(" not in main_src

    # False-positive phrases & background chatter must NEVER be accepted as explicit shutdown
    for fp in ("bye", "goodbye", "good night", "see you later", "thanks", "stop talking", "chup", "ruk", "bas", "hello there", ""):
        assert is_explicit_jarvis_shutdown_phrase(fp) is False, fp
    for ok_p in ("shut down JARVIS", "quit jarvis", "JARVIS band karo", "exit the assistant"):
        assert is_explicit_jarvis_shutdown_phrase(ok_p) is True, ok_p

    # Isolated registry with SecurityManager confirmation gate
    sm = SecurityManager()
    reg = ToolRegistry(security_manager=sm)
    reg.register(default_tool_registry.get_tool("shutdown_jarvis"))

    exits = []

    class _FakeUI:
        def write_log(self, msg):
            pass

        def request_exit(self, trigger):
            exits.append(trigger)

    ui = _FakeUI()

    # 1. Unconfirmed (no callback) -> BLOCKED, no exit
    sm.set_confirmation_callback(None)
    r_nocb = reg.execute_tool("shutdown_jarvis", {"trigger": "voice_phrase", "phrase": "quit jarvis"}, player=ui)
    assert r_nocb.success is False
    assert exits == []

    # 2. User declines confirmation -> BLOCKED, no exit
    sm.set_confirmation_callback(lambda _prompt: False)
    r_deny = reg.execute_tool("shutdown_jarvis", {"trigger": "voice_phrase", "phrase": "quit jarvis"}, player=ui)
    assert r_deny.success is False
    assert exits == []

    # 3. False-positive phrase even WITH callback -> REJECTED, no exit
    sm.set_confirmation_callback(lambda _prompt: True)
    r_fp = reg.execute_tool("shutdown_jarvis", {"trigger": "voice_phrase", "phrase": "goodbye"}, player=ui)
    assert r_fp.success is False
    assert r_fp.data.get("error") == "FALSE_POSITIVE_PHRASE_REJECTED" or r_fp.error == "FALSE_POSITIVE_PHRASE_REJECTED"
    assert exits == []

    # 4. Explicit phrase + user confirmation -> queued main-thread quit + timestamped [EXIT] log
    with caplog.at_level(logging.INFO, logger="JARVIS.ExitAudit"):
        r_ok = reg.execute_tool("shutdown_jarvis", {"trigger": "voice_phrase", "phrase": "shut down JARVIS"}, player=ui, confirmed=True)
    assert r_ok.success is True
    assert r_ok.verified if hasattr(r_ok, "verified") else r_ok.verification.get("verified") is True
    assert exits == ["voice_phrase"]
    assert any("[EXIT] ts=" in rec.message and "trigger=voice_phrase" in rec.message for rec in caplog.records)


def test_auto_prewarm_and_cold_general_use_llama_with_long_keep_alive(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    monkeypatch.delenv("OLLAMA_KEEP_ALIVE", raising=False)
    from core.ai_multitier_engine import MultiTierAIEngine
    from core.smart_model_router import SmartModelRouter

    router = SmartModelRouter()
    installed = ["gemma3:4b", "llama3.1:8b", "qwen2.5:7b"]

    assert router.get_preferred_prewarm_model(installed) == "llama3.1:8b"
    d_cold = router.select_model(
        "Compare TCP congestion control vs UDP reliability trade-offs step by step for my exam",
        installed_models=installed,
        loaded_models=[],
    )
    assert d_cold["model"] == "llama3.1:8b"
    assert d_cold["routing_reason"] == "auto_general_llama"

    with patch("core.smart_model_router.read_system_memory_pressure", return_value={"ram_pct": 55.0, "avail_gb": 7.0}):
        assert router.recommended_keep_alive() == "2h"

    monkeypatch.setenv("OLLAMA_KEEP_ALIVE", "4h")
    with patch("core.smart_model_router.read_system_memory_pressure", return_value={"ram_pct": 55.0, "avail_gb": 7.0}):
        assert router.recommended_keep_alive() == "4h"

    eng = MultiTierAIEngine()
    events = []
    eng.set_warmup_listener(lambda st, mod: events.append((st, mod)))
    with patch("core.ollama_provider.is_ollama_available", return_value=True), \
         patch("core.ollama_provider.get_available_ollama_models", return_value=installed), \
         patch("core.smart_model_router.read_system_memory_pressure", return_value={"ram_pct": 55.0, "commit_free_bytes": 8_000_000_000}), \
         patch("core.smart_model_router.defer_background_load", return_value=False), \
         patch("core.ollama_provider.generate_ollama_response", return_value={"success": True, "model_used": "llama3.1:8b"}) as gen:
        eng._prewarm_lock.acquire()
        eng._prewarm_worker()

    assert gen.call_args.kwargs["model"] == "llama3.1:8b"
    assert events == [("WARMING", "llama3.1:8b"), ("READY", "llama3.1:8b")]


def test_workspace_warmup_badge_and_no_global_shared_opengl_contexts(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    src_text = (ROOT / "workspace_ui.py").read_text(encoding="utf-8")
    assert "AA_ShareOpenGLContexts, True" not in src_text
    assert "WA_NativeWindow, True" in src_text
    assert "WA_DontCreateNativeAncestors, True" in src_text

    from PyQt6.QtWidgets import QApplication
    from workspace_ui import WorkspaceWindow

    app = QApplication.instance() or QApplication([])
    win = WorkspaceWindow()
    try:
        win.set_model_warmup_state("WARMING", "llama3.1:8b")
        app.processEvents()
        assert "Warming up" in win.model_warmup_lbl.text()
        assert "llama3.1:8b" in win.model_warmup_lbl.text()
        win.set_model_warmup_state("READY", "llama3.1:8b")
        app.processEvents()
        assert "Model ready" in win.model_warmup_lbl.text()
    finally:
        win._prepare_app_shutdown()
        win.close()
        win.deleteLater()
        app.processEvents()
