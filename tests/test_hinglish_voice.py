import importlib
import queue
import threading
from unittest.mock import Mock

import pytest

from core.anika_voice import VoiceSettings, saved_voice_settings, save_voice_settings
from core.hinglish_voice import HinglishVoice


def test_hinglish_selection_is_saved_per_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", "default")
    assert save_voice_settings(VoiceSettings(voice="hinglish", volume=75))
    assert saved_voice_settings() == VoiceSettings(voice="hinglish", volume=75)


def test_provider_returns_only_valid_pcm():
    backend = HinglishVoice()
    backend.process = Mock()
    backend.messages = queue.Queue()
    backend.messages.put('{"pcm":"AAE="}')
    assert backend.synthesize("नमस्ते", threading.Event()) == b"\x00\x01"
    backend.messages.put('{"pcm":"AAAAAA=="}')
    with pytest.raises(ValueError, match="Invalid OmniVoice PCM"):
        backend.synthesize("Hello", threading.Event())
    assert backend.process is None


def test_cancel_prevents_a_new_generation():
    backend = HinglishVoice()
    backend._start = Mock()
    stop = threading.Event()
    stop.set()
    with pytest.raises(InterruptedError):
        backend.synthesize("Stop", stop)
    backend._start.assert_not_called()


def test_hinglish_blocks_native_audio(monkeypatch):
    import asyncio
    from core import anika_voice

    main = importlib.import_module("main")
    monkeypatch.setattr(anika_voice, "active_voice", lambda: "hinglish")
    live = main.JarvisLive.__new__(main.JarvisLive)
    asyncio.run(live._receive_audio())
    asyncio.run(live._play_audio())
