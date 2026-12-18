import asyncio
import json
import wave
from unittest.mock import AsyncMock, Mock

import pytest

from core import anika_voice, tts_engine


def _preview(path, samples=b"\x00\x20" * 960):
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        output.writeframes(samples)
    return samples


def test_voice_save_is_profile_scoped_and_applies_at_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", "default")
    assert anika_voice.active_voice() == "original"
    anika_voice.save_voice_settings(anika_voice.VoiceSettings("anika", "preview.wav", 65))
    assert anika_voice.active_voice() == "original"
    assert anika_voice.saved_voice_settings().voice == "anika"
    anika_voice._session_voice.cache_clear()
    assert anika_voice.active_voice() == "anika"
    monkeypatch.setenv("JARVIS_PROFILE_ID", "bd41dcf2-af26-4793-96a6-cbe29a196f87")
    assert anika_voice.active_voice() == "original"
    assert anika_voice.saved_voice_settings().preview == ""


def test_damaged_voice_settings_keep_alternate_voices_off(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    settings = anika_voice._settings_path()
    settings.parent.mkdir(parents=True)
    settings.write_text('{"voice": "ani', encoding="utf-8")
    assert anika_voice.active_voice() == "original"


def test_preview_uses_riff_header_and_rejects_unsupported_data(tmp_path):
    path = tmp_path / "reference.mp3"
    samples = _preview(path)
    assert anika_voice.read_preview(path) == (samples, 24000)
    path.write_bytes(path.read_bytes()[:-2])
    with pytest.raises(ValueError, match="truncated"):
        anika_voice.read_preview(path)
    path.write_bytes(b"ID3" + b"\x00" * 128)
    with pytest.raises(wave.Error):
        anika_voice.read_preview(path)


@pytest.fixture
def engine(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    path = anika_voice._settings_path()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"voice": "anika"}), encoding="utf-8")
    native = Mock(side_effect=AssertionError("Original TTS must stay off"))
    monkeypatch.setattr(tts_engine.UniversalTTSEngine, "_init_sapi", native)
    monkeypatch.setattr(tts_engine.UniversalTTSEngine, "_speak_natural", native)
    monkeypatch.setattr(tts_engine.UniversalTTSEngine, "_speak_sapi", native)
    instance = tts_engine.UniversalTTSEngine()
    yield instance
    instance.shutdown()
    native.assert_not_called()


@pytest.mark.parametrize("source", ["startup", "Ollama", "Hermes", "TIER_2_GEMINI",
                                    "college", "reminder", "proactive", "general"])
def test_selected_anika_never_falls_through_to_original(engine, source):
    notice = Mock()
    engine.set_callbacks(on_notice=notice)
    assert engine.speak("Haan, bolo. CPU usage 12%.", source=source)
    engine._speech_queue.join()
    diagnostic = engine.diagnostics()
    assert diagnostic["generation_error"] == anika_voice.ANIKA_UNAVAILABLE
    assert diagnostic["provider"] is None
    assert diagnostic["state"] == "Idle"
    assert diagnostic["last_request"]["source"] == source
    assert notice.call_count == 1


def test_reference_cancel_stops_stale_frames_and_next_test_can_play(engine, tmp_path, monkeypatch):
    import sounddevice
    preview = tmp_path / "preview.mp3"
    _preview(preview)
    streams = []

    def open_output(**settings):
        stream = Mock()
        stream.__enter__ = Mock(return_value=stream)
        stream.__exit__ = Mock(return_value=None)
        stream.write.return_value = False
        if not streams:
            stream.write.side_effect = lambda _: engine.stop()
        streams.append(stream)
        return stream

    monkeypatch.setattr(sounddevice, "RawOutputStream", open_output)
    assert engine.play_local_voice_test(preview=preview)
    engine._speech_queue.join()
    assert streams[0].write.call_count == 1
    streams[0].abort.assert_called_once()
    assert engine.diagnostics()["provider"] is None

    assert engine.play_local_voice_test()
    engine._speech_queue.join()
    assert streams[1].write.call_count == 13
    assert engine.diagnostics()["provider"] == "Speaker test tone"


def test_gemini_native_audio_is_bypassed_with_local_recognition(engine, monkeypatch):
    import main
    import core.ai_policy
    native = Mock(side_effect=AssertionError("Native Gemini must stay off"))
    monkeypatch.setattr(main, "_get_api_key", native)
    monkeypatch.setattr(main, "genai", Mock(Client=native))
    monkeypatch.setattr(core.ai_policy, "is_cloud_ai_allowed", lambda: True)
    live = main.JarvisLive.__new__(main.JarvisLive)
    live.ui = Mock()
    live.set_speaking = Mock()
    live._show_ready_voice_state = Mock()
    live._listen_audio = AsyncMock()
    live._local_stt_loop = AsyncMock()
    asyncio.run(live.run())
    asyncio.run(live._receive_audio())
    asyncio.run(live._play_audio())
    live._listen_audio.assert_awaited_once()
    live._local_stt_loop.assert_awaited_once()
    native.assert_not_called()
