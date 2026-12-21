"""P1-2 tests: latency stage timings, memory/VRAM telemetry, short-turn sticky preference, cancellation, and Orb frame budget."""
import io
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest


def test_p1_2_ollama_records_stage_timings_and_memory_vram_snapshot():
    from core import ollama_provider as op

    fake_lines = [
        json.dumps({"response": "Hi ", "done": False}).encode("utf-8") + b"\n",
        json.dumps({"response": "Boss!", "done": True, "done_reason": "stop", "load_duration": 150_000_000, "eval_count": 4, "eval_duration": 60_000_000}).encode("utf-8") + b"\n",
    ]
    fake_resp = io.BytesIO(b"".join(fake_lines))
    fake_resp.__enter__ = lambda s: s
    fake_resp.__exit__ = lambda s, *a: False

    with patch("core.ollama_provider.ensure_ollama_ready", return_value={"ready": True, "models": ["llama3.1:8b"]}), patch(
        "core.ollama_provider.open_local_inference", return_value=fake_resp
    ), patch("core.smart_model_router.SmartModelRouter.read_gpu_vram", return_value={"used_mb": 4800, "total_mb": 8192}):
        out = op.generate_ollama_response("hello", model="llama3.1:8b")

    assert out["success"] is True
    assert out["text"] == "Hi Boss!"
    assert "queue_ms" in out["stage_timings"]
    assert out["stage_timings"]["load_ms"] == 150.0
    assert out["stage_timings"]["gen_ms"] == 60.0
    assert "free_ram_gb" in out["resource_snapshot"]
    assert out["resource_snapshot"]["vram_used_mb"] == 4800


def test_p1_2_short_turn_prefers_resident_model_and_keeps_qwen_for_coding():
    from core.smart_model_router import MODE_AUTO, SmartModelRouter

    router = SmartModelRouter()
    router._mode = MODE_AUTO
    installed = ["gemma3:4b", "llama3.1:8b", "qwen2.5:7b"]

    # When gemma3:4b is resident, short general turn stays sticky to avoid ~12s switch
    sel_gemma = router.select_model("Hey Jarvis, how are you?", installed_models=installed, loaded_models=["gemma3:4b"])
    assert sel_gemma["canonical"] == "gemma3:4b" and sel_gemma["will_switch"] is False

    # When llama3.1:8b is resident, short fast turn stays sticky on llama3.1:8b
    sel_llama = router.select_model("Okay thanks", installed_models=installed, loaded_models=["llama3.1:8b"])
    assert sel_llama["canonical"] == "llama3.1:8b" and sel_llama["will_switch"] is False

    # Coding prompts route on-demand to qwen2.5:7b
    sel_qwen = router.select_model("Write a Python function to merge two sorted lists", installed_models=installed, loaded_models=["llama3.1:8b"])
    assert sel_qwen["canonical"] == "qwen2.5:7b"


def test_p1_2_stale_inference_cancels_cleanly_before_work():
    from core import ollama_provider as op

    with patch("core.execution_control.execution_cancelled", return_value=True):
        out = op.generate_ollama_response("stale query", model="llama3.1:8b")
    assert out["success"] is False and out["status"] == "CANCELLED"


def test_p1_2_orb_paint_budget_under_144hz_target():
    from PyQt6.QtWidgets import QApplication
    from core.orb_widget import GoldenOrbWidget

    app = QApplication.instance() or QApplication([])
    orb = GoldenOrbWidget()
    orb.show()
    orb.set_state("SPEAKING")
    orb.set_audio_level(0.7)
    app.processEvents()
    # Repaint cost stays well under 144 Hz frame budget (6.94 ms) while timer runs at 33 ms (30 Hz) to save GPU/CPU
    import time
    t0 = time.perf_counter()
    for _ in range(30):
        orb.repaint()
    avg_paint_ms = ((time.perf_counter() - t0) * 1000.0) / 30.0
    assert avg_paint_ms < 6.94, f"Orb paint exceeded 144Hz 6.94ms budget: {avg_paint_ms:.2f}ms"
    assert orb._anim_timer.interval() >= 30  # Explicitly <= ~33Hz; never claims 200 FPS
    orb.close()
    orb.deleteLater()
