"""
tests/test_indic_voice.py
Unit tests verifying the Indic & Hinglish Speech Engine integration in JARVIS.
Ensures Vexyl Indic-Parler-TTS, Neural Indic streaming, and UniversalTTSEngine wiring
operate with zero robotic SAPI fallbacks and full barge-in support.
"""

import threading
import numpy as np
import pytest
from unittest.mock import MagicMock, patch

from core.indic_speech_engine import IndicSpeechEngine, get_indic_speech_engine
from core.tts_engine import UniversalTTSEngine


def test_indic_engine_singleton():
    e1 = get_indic_speech_engine()
    e2 = get_indic_speech_engine()
    assert e1 is e2
    assert isinstance(e1, IndicSpeechEngine)


def test_indic_cache_retrieval_and_barge_in():
    engine = IndicSpeechEngine()
    fake_samples = (np.sin(np.linspace(0, 1, 4410)) * 1000).astype(np.int16)
    fake_sr = 44100
    cache_key = engine._get_cache_key("test prompt", "default")
    engine._cache[cache_key] = (fake_samples, fake_sr, "Mock Provider")

    stop_event = threading.Event()
    stop_event.set()  # Simulate barge-in before playback

    ok, provider = engine.synthesize_and_play("test prompt", stop_event=stop_event)
    assert not ok
    assert "Cancelled" in provider


def test_indic_vexyl_status_handles_offline_gracefully():
    engine = IndicSpeechEngine(vexyl_url="http://127.0.0.1:9999")  # Unused port
    assert engine.check_vexyl_status() is False


def test_universal_tts_routes_to_indic_without_robot_sapi(monkeypatch):
    engine = UniversalTTSEngine.__new__(UniversalTTSEngine)
    engine._lock = threading.Lock()
    engine._stop_requested = threading.Event()
    engine._is_speaking = False
    engine._is_playing = False
    engine._sapi_voice = MagicMock()
    engine._last_speech_provider = None
    engine._last_output_format = None
    engine._last_playback_error = None

    # Mock Indic engine to succeed
    mock_indic = MagicMock()
    mock_indic.synthesize_and_play.return_value = (True, "Neural Indic (hi-IN-MadhurNeural)")
    monkeypatch.setattr("core.indic_speech_engine.get_indic_speech_engine", lambda: mock_indic)

    result = engine._speak_indic("Sab systems online hain.")
    assert result is True
    assert engine._last_speech_provider == "Neural Indic (hi-IN-MadhurNeural)"
    # SAPI was never called!
    assert engine._sapi_voice.Speak.call_count == 0


def test_neural_indic_synthesis_produces_audio(monkeypatch):
    import io
    import wave

    payload = io.BytesIO()
    with wave.open(payload, "wb") as audio:
        audio.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        audio.writeframes(b"\x01\x10" * 240)

    class EdgeFixture:
        def __init__(self, text, voice):
            assert (text, voice) == ("Haan boss", "hi-IN-MadhurNeural")

        async def stream(self):
            yield {"type": "audio", "data": payload.getvalue()}

    monkeypatch.setattr("edge_tts.Communicate", EdgeFixture)
    engine = IndicSpeechEngine()
    res = engine._synthesize_neural_sync("Haan boss", voice="hi-IN-MadhurNeural")
    assert res is not None
    samples, sr = res
    assert len(samples) > 0
    assert sr in (24000, 44100, 48000)
