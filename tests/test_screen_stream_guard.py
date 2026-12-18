import io
import json
import threading
from types import SimpleNamespace

import pytest

from core import local_view, ollama_provider


def test_commit_pressure_and_busy_vision_never_launch_inference(monkeypatch):
    from core import smart_model_router
    router = smart_model_router.get_smart_model_router()
    monkeypatch.setattr(smart_model_router, "read_system_memory_pressure",
                        lambda: {"commit_free_bytes": 100})
    monkeypatch.setattr(local_view, "_vision_stream", lambda *_: pytest.fail("model load"))
    assert router.acquire_slot(timeout=0)
    try:
        with pytest.raises(local_view.VisionUnavailable, match="busy"):
            list(local_view.vision_answer("test", b"png", threading.Event()))
    finally:
        router.release_slot()
    with pytest.raises(local_view.VisionUnavailable, match="commit"):
        list(local_view.vision_answer("test", b"png", threading.Event()))
    assert router.acquire_slot(timeout=0)
    router.release_slot()


def test_already_stopped_vision_does_no_discovery(monkeypatch):
    stop = threading.Event()
    stop.set()
    monkeypatch.setattr(ollama_provider, "get_ollama_provider",
                        lambda: pytest.fail("Cancelled vision attempted discovery"))
    assert list(local_view.vision_answer("test", b"png", stop)) == []


@pytest.mark.parametrize("reply", ["", "  ", "Settings"])
def test_empty_stream_is_not_success(monkeypatch, reply):
    # Exercise the stream parser under a deterministic healthy device budget.
    # Commit-starvation rejection is exercised separately above.
    monkeypatch.setattr("core.smart_model_router.read_system_memory_pressure",
                        lambda: {"commit_free_bytes": 8 * 1024**3})
    monkeypatch.setattr(ollama_provider, "get_ollama_provider",
                        lambda: SimpleNamespace(base_url="http://localhost:11434"))
    monkeypatch.setattr(ollama_provider, "get_available_ollama_models", lambda _: ["gemma3:4b"])
    responses = iter([{"capabilities": ["vision"]}, {"models": []},
                      {"message": {"content": reply}, "done": True}])
    monkeypatch.setattr(ollama_provider, "open_local_inference",
                        lambda *_: io.BytesIO(json.dumps(next(responses)).encode()))
    monkeypatch.setattr(local_view.subprocess, "check_output", lambda *a, **k: b"7800")
    monkeypatch.setattr(local_view, "vision_budget", lambda *_: (4096, 400))
    stream = local_view.vision_answer("test", b"png", threading.Event())
    if reply.strip():
        assert "".join(stream) == reply
    else:
        with pytest.raises(RuntimeError, match="empty"):
            list(stream)
