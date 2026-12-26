from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_smart_router_auto_classification_and_anti_thrash(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    from core.smart_model_router import SmartModelRouter

    router = SmartModelRouter()
    installed = ["gemma3:4b", "llama3.1:8b", "qwen2.5:7b"]

    # 1. Cold start -> Fast lightweight goes to gemma3:4b
    d_fast = router.select_model("Hi, what is RAM?", installed_models=installed, loaded_models=[])
    assert d_fast["model"] == "gemma3:4b"
    assert d_fast["routing_reason"] == "auto_fast_gemma"

    # 2. Coding/structured -> qwen2.5:7b
    d_code = router.select_model("Debug this Python function traceback please", installed_models=installed, loaded_models=["gemma3:4b"])
    assert d_code["model"] == "qwen2.5:7b"
    assert d_code["routing_reason"] == "auto_coding_qwen"
    assert d_code["will_switch"] is True

    # 3. Deep reasoning -> llama3.1:8b
    d_deep = router.select_model(
        "Compare TCP congestion control vs UDP reliability trade-offs step by step in detail for an exam",
        installed_models=installed,
        loaded_models=["gemma3:4b"],
    )
    assert d_deep["model"] == "llama3.1:8b"
    assert d_deep["routing_reason"] == "auto_general_llama"

    # 4. Anti-thrash follow-up: quick query while llama3.1:8b is already GPU-resident avoids 14s switch
    d_sticky = router.select_model("Okay thanks, got it", installed_models=installed, loaded_models=["llama3.1:8b"])
    assert d_sticky["model"] == "llama3.1:8b"
    assert d_sticky["routing_reason"] == "sticky_loaded_llama_avoid_switch"
    assert d_sticky["will_switch"] is False


def test_manual_pinning_persistence_and_unavailable_guard(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    from core.smart_model_router import SmartModelRouter, MODE_QWEN, MODE_GEMMA, MODE_AUTO

    r1 = SmartModelRouter()
    assert r1.get_mode() == MODE_AUTO
    r1.set_mode(MODE_QWEN, persist=True)
    assert r1.get_mode() == MODE_QWEN

    # Simulate process restart with new SmartModelRouter instance
    r2 = SmartModelRouter()
    assert r2.get_mode() == MODE_QWEN
    dec_ok = r2.select_model("Hi there", installed_models=["gemma3:4b", "llama3.1:8b", "qwen2.5:7b"], loaded_models=[])
    assert dec_ok["model"] == "qwen2.5:7b"
    assert dec_ok["pinned"] is True

    # If pinned model missing & substitution NOT authorized -> must refuse silent substitution
    dec_missing = r2.select_model("Hi there", installed_models=["gemma3:4b", "llama3.1:8b"], loaded_models=[], allow_substitution=False)
    assert dec_missing["model"] is None
    assert dec_missing["error"] == "PINNED_MODEL_UNAVAILABLE"

    # Prewarm chooses ONLY 1 model: pinned in pinned mode, llama3.1:8b in auto mode (owner rc.8 decision)
    assert r2.get_preferred_prewarm_model(["gemma3:4b", "llama3.1:8b", "qwen2.5:7b"]) == "qwen2.5:7b"
    r2.set_mode(MODE_GEMMA, persist=True)
    assert r2.get_preferred_prewarm_model(["gemma3:4b", "llama3.1:8b", "qwen2.5:7b"]) == "gemma3:4b"
    r2.set_mode(MODE_AUTO, persist=True)
    assert r2.get_preferred_prewarm_model(["gemma3:4b", "llama3.1:8b", "qwen2.5:7b"]) == "llama3.1:8b"


def test_local_only_cloud_policy_never_overridden(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    monkeypatch.delenv("JARVIS_CLOUD_AI", raising=False)
    from core.smart_model_router import SmartModelRouter, CLOUD_LOCAL_ONLY
    from core.ai_policy import is_cloud_ai_allowed
    from core.ai_multitier_engine import get_ai_engine

    router = SmartModelRouter()
    router.set_cloud_policy(CLOUD_LOCAL_ONLY, persist=True)
    assert is_cloud_ai_allowed() is False

    eng = get_ai_engine()
    with patch("core.ollama_provider.is_ollama_available", return_value=False), patch(
        "google.genai.Client", side_effect=AssertionError("Cloud Gemini must never be invoked in Local Only mode")
    ):
        res = eng.generate_response("Hello offline", prefer_cloud=True)
    assert res["success"] is False
    assert res["tier"] == "LOCAL_ZERO_CLOUD_GATE"


def test_busy_model_protected_from_unload_and_stats_tracked(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    from core.smart_model_router import get_smart_model_router
    from core.ollama_provider import unload_idle_models

    router = get_smart_model_router()
    router.begin_request("llama3.1:8b", routing_reason="test_busy")

    class _FakeResp:
        def __init__(self, payload):
            self._payload = json.dumps(payload).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return self._payload

    ps_payload = {"models": [{"name": "llama3.1:8b", "size_vram": 4900000000}]}
    calls = []

    def fake_urlopen(req, timeout=1.5):
        calls.append(req.full_url)
        if req.full_url.endswith("/api/ps"):
            return _FakeResp(ps_payload)
        return _FakeResp({"done": True})

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        skipped = unload_idle_models()
        assert skipped == []  # Busy model MUST NOT be unloaded mid-request

        router.finish_request("llama3.1:8b", success=True, total_ms=420.0, ttft_ms=85.0, tok_per_sec=62.5)
        unloaded = unload_idle_models()
        assert unloaded == ["llama3.1:8b"]

    snap = router.get_dashboard_snapshot(live_probe=False)
    llama_row = next(m for m in snap["models"] if m["name"] == "llama3.1:8b")
    assert llama_row["last_inference_ms"] == 420.0
    assert llama_row["last_ttft_ms"] == 85.0
    assert llama_row["last_tok_per_sec"] == 62.5
    assert llama_row["request_state"] == "IDLE"


def test_settings_ai_models_dashboard_ui_controls(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    from PyQt6.QtWidgets import QApplication
    from workspace_ui import WorkspaceWindow
    from core.smart_model_router import get_smart_model_router

    app = QApplication.instance() or QApplication([])
    win = WorkspaceWindow()
    try:
        win.switch_section(13)
        win._refresh_diagnostics_ui()
        assert set(win.ai_mode_buttons.keys()) == {"auto", "gemma", "llama", "qwen"}
        assert set(win.cloud_policy_buttons.keys()) == {"local_only", "hybrid"}
        assert win.ai_models_table.rowCount() == 3

        row_names = [win.ai_models_table.item(r, 0).text() for r in range(3)]
        assert any("gemma3:4b" in t for t in row_names)
        assert any("llama3.1:8b" in t for t in row_names)
        assert any("qwen2.5:7b" in t for t in row_names)

        # Switch to Gemma via UI button handler & verify persistence
        win._select_ai_model_mode_ui("gemma")
        assert get_smart_model_router().get_mode() == "gemma"
        assert "PINNED (GEMMA)" in win.ai_models_telemetry_lbl.text()

        # Restore Auto cleanly
        win._select_ai_model_mode_ui("auto")
        assert get_smart_model_router().get_mode() == "auto"
    finally:
        win._prepare_app_shutdown()
        win.close()
        win.deleteLater()
        app.processEvents()


def test_prepare_residency_for_switch_respects_8gb_vram_and_busy(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    from core.smart_model_router import SmartModelRouter

    router = SmartModelRouter()
    unloaded_calls = []

    def fake_unload(base_url, keep_models=None):
        keep = set(keep_models or set())
        busy = router.busy_model_names()
        dropped = [m for m in ("llama3.1:8b",) if m not in keep and m not in busy]
        unloaded_calls.append((set(keep), dropped))
        return dropped

    router._vram_cache = (9e12, {"used_mb": 4868, "total_mb": 8151})
    ps_loaded = [{"name": "llama3.1:8b", "vram_gb": 4.67, "canonical": "llama3.1:8b"}]
    with patch("core.ollama_provider.unload_idle_models", side_effect=fake_unload):
        # Switching to qwen2.5:7b (4.32 GB) when llama3.1:8b (4.67 GB) is loaded exceeds 8 GB -> unloads idle llama
        res = router.prepare_residency_for_switch("qwen2.5:7b", loaded_ps=ps_loaded)
        assert res == ["llama3.1:8b"]

        # When llama3.1:8b is actively generating, busy guard prevents unloading it
        router.begin_request("llama3.1:8b", routing_reason="test")
        res_busy = router.prepare_residency_for_switch("qwen2.5:7b", loaded_ps=ps_loaded)
        assert res_busy == []
        router.finish_request("llama3.1:8b", success=True, total_ms=100.0)


def test_streaming_cancellation_and_resident_ctx_preservation(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    import io
    from core import ollama_provider as ollama
    from core.smart_model_router import SmartModelRouter

    router = SmartModelRouter()
    router._ps_cache = (9e12, [{"name": "qwen2.5:7b", "vram_gb": 4.3, "context_length": 2048}])
    router._vram_cache = (9e12, {"used_mb": 4600, "total_mb": 8151})

    # Medium budget (896) and normal prompt must keep resident 2048 ctx instead of reloading 4096
    ctx, _ = ollama._adaptive_ctx_and_gpu("qwen2.5:7b", 896, router, prompt_len=400)
    assert ctx == 2048

    # Streaming response aborts immediately when execution_cancelled turns True mid-stream
    class _CancellingStream:
        def __init__(self):
            self._lines = [
                b'{"response":"Hello "}\n',
                b'{"response":"world"}\n',
                b'{"done":true,"response":""}\n',
            ]
            self._idx = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def __iter__(self):
            return self

        def __next__(self):
            if self._idx >= len(self._lines):
                raise StopIteration
            line = self._lines[self._idx]
            self._idx += 1
            return line

    calls = {"count": 0}

    def _cancel_after_first_chunk():
        calls["count"] += 1
        # Initial entry check returns False; after first chunk loop iterations return True
        return calls["count"] >= 3

    with patch.object(ollama, "ensure_ollama_ready", return_value={"ready": True, "models": ["qwen2.5:7b"]}), \
         patch.object(ollama, "open_local_inference", return_value=_CancellingStream()), \
         patch("core.execution_control.execution_cancelled", side_effect=_cancel_after_first_chunk):
        res = ollama.generate_ollama_response("Explain caching", model="qwen2.5:7b", num_predict=128)
    assert res["success"] is False
    assert res["status"] == "CANCELLED"

