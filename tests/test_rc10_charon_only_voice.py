"""Tests enforcing the rc.10 Charon-only voice requirement and per-turn language matching."""
from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_non_charon_modules_and_vexyl_script_removed() -> None:
    for rel in (
        "scripts/start_vexyl_indic_tts.py",
        "core/indic_speech_engine.py",
        "core/hinglish_voice.py",
        "core/hinglish_voice_worker.py",
    ):
        assert not (ROOT / rel).exists(), f"Non-Charon TTS file must be removed: {rel}"

    tts_code = "\n".join(
        ln for ln in (ROOT / "core" / "tts_engine.py").read_text(encoding="utf-8").splitlines()
        if not ln.lstrip().startswith("#")
    )
    for forbidden in ("SAPI.SpVoice", "pyttsx3", "HinglishVoice", "IndicSpeechEngine", "_speak_sapi", "_speak_hinglish", "_speak_indic", "_handle_anika"):
        assert forbidden not in tts_code, f"Forbidden non-Charon symbol in core/tts_engine.py: {forbidden}"

    rem_src = (ROOT / "actions" / "reminder.py").read_text(encoding="utf-8")
    assert "SAPI.SpVoice" not in rem_src

    cfg = json.loads((ROOT / "config" / "runtime.json").read_text(encoding="utf-8"))
    assert cfg["voice_name"] == "Charon"
    assert cfg["local_speech_fallback"] is False
    assert cfg["allow_robotic_voice_fallback"] is False
    assert cfg["voice_use_windows_when_charon_unavailable"] is False
    assert cfg["prefer_indic_voice"] is False


def test_anika_voice_shim_always_pins_charon(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", "default")
    from core.anika_voice import VoiceSettings, active_voice, read_preview, save_voice_settings, saved_voice_settings

    settings_file = tmp_path / "JARVIS" / "profiles" / "default" / "settings" / "voice.json"
    settings_file.parent.mkdir(parents=True, exist_ok=True)
    settings_file.write_text(json.dumps({"voice": "hinglish", "preview": "x.wav", "volume": 65}), encoding="utf-8")
    assert active_voice() == "original"
    sv = saved_voice_settings()
    assert sv.voice == "original"
    assert sv.preview == ""
    assert sv.volume == 65

    save_voice_settings(VoiceSettings(voice="anika", preview="y.wav", volume=80))
    assert saved_voice_settings() == VoiceSettings(voice="original", preview="", volume=80)
    with pytest.raises(ValueError, match="removed"):
        read_preview("x.wav")


def test_charon_language_matching_english_hinglish_hindi_mixed_and_switch() -> None:
    from core.language_policy import charon_tts_style_instruction
    from core.tts_engine import UniversalTTSEngine

    # Standalone detection checks
    lang_en, style_en = charon_tts_style_instruction("Sure, it is 4 PM.", user_text="What time is it right now?")
    assert lang_en == "english" and "English" in style_en

    lang_hi, style_hi = charon_tts_style_instruction("Abhi 4 baje hain bhai.", user_text="Jarvis, abhi kitne baj rahe hain?")
    assert lang_hi == "hinglish" and "Hinglish" in style_hi

    lang_dev, style_dev = charon_tts_style_instruction("अभी चार बजे हैं।", user_text="अभी समय क्या है?")
    assert lang_dev == "hindi" and "Hindi" in style_dev

    lang_mix, style_mix = charon_tts_style_instruction("CPU usage 35% hai.", user_text="Mera laptop ka CPU usage check karo")
    assert lang_mix == "hinglish" and "Hinglish" in style_mix

    # Multi-turn language-switch tracking on TTS engine
    eng = UniversalTTSEngine.__new__(UniversalTTSEngine)
    eng._lock = threading.Lock()
    eng._last_user_text = ""
    eng._last_turn_language = "english"
    assert eng.set_turn_language("Open Chrome please.") == "english"
    assert eng.set_turn_language("Bhai Chrome band karo.") == "hinglish"
    assert eng.set_turn_language("What is my battery level?") == "english"
    assert eng.set_turn_language("मेरी बैटरी कितनी है?") == "hindi"


def test_charon_unavailable_shows_text_notice_and_never_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    from core.ai_policy import CloudAIBlocked, assert_reply_voice_allowed
    from core.tts_engine import UniversalTTSEngine

    eng = UniversalTTSEngine()
    notices: list[str] = []
    done_ev = threading.Event()
    results: list[bool] = []
    eng.set_callbacks(on_notice=lambda msg: notices.append(msg))
    try:
        # 1) Local Only ON blocks outbound Charon completely and emits notice
        monkeypatch.setenv("JARVIS_CLOUD_AI", "false")
        with pytest.raises(CloudAIBlocked):
            assert_reply_voice_allowed()
        eng.speak("Hello Boss, local reply only.", interrupt=True, user_text="Hello?", on_complete=lambda ok: (results.append(ok), done_ev.set()))
        assert done_ev.wait(timeout=5.0)
        assert results[-1] is False
        assert eng._last_speech_provider is None
        assert any("Voice unavailable" in n and "no fallback voice" in n for n in notices)
        assert any("Local Only" in n for n in notices)

        # 2) Cloud allowed, but missing Gemini API key -> silent + notice, NO fallback voice
        notices.clear()
        done_ev.clear()
        monkeypatch.setenv("JARVIS_CLOUD_AI", "true")
        with patch("config.get_api_key", return_value=""), patch("core.ai_policy.is_explicit_local_only", return_value=False):
            eng.speak("Second reply with missing key.", interrupt=True, user_text="Second?", on_complete=lambda ok: (results.append(ok), done_ev.set()))
            assert done_ev.wait(timeout=5.0)
        assert results[-1] is False
        assert eng._last_speech_provider is None
        assert any("Voice unavailable" in n and "no fallback voice" in n for n in notices)

        # 3) Cloud allowed, key present, HTTP 429 quota -> silent + notice, NO fallback voice
        notices.clear()
        done_ev.clear()
        resp_429 = MagicMock(status_code=429, headers={})
        resp_429.json.return_value = {"error": {"message": "Quota exceeded"}}
        err_429 = Exception("429")
        err_429.response = resp_429
        fake_client = MagicMock()
        fake_client.__aenter__ = AsyncMock(return_value=fake_client)
        fake_client.__aexit__ = AsyncMock(return_value=False)
        fake_client.post = AsyncMock(side_effect=err_429)
        eng._persist_cooldowns = False
        eng._tts_model_cooldowns = {}
        with patch("config.get_api_key", return_value="fake-key"), \
             patch("config.get_runtime_config", return_value={"voice_name": "Charon", "natural_chat_voice": True, "natural_voice_backend": "gemini_tts", "natural_voice_live_fallback": False, "tts_model": "gemini-3.8-flash-lite-tts", "tts_fallback_models": []}), \
             patch("core.ai_policy.is_explicit_local_only", return_value=False), \
             patch("core.ai_policy.reply_voice_allowed", return_value=True), \
             patch("httpx.AsyncClient", return_value=fake_client):
            eng.speak("Third reply hitting quota.", interrupt=True, user_text="Third?", on_complete=lambda ok: (results.append(ok), done_ev.set()))
            assert done_ev.wait(timeout=5.0)
        assert results[-1] is False
        assert eng._last_speech_provider is None
        assert any("Voice unavailable" in n and "no fallback voice" in n for n in notices)
    finally:
        eng.shutdown()


def test_workspace_voice_label_explains_silence_in_local_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", "00000000-0000-4000-8000-000000000099")
    from PyQt6.QtWidgets import QApplication
    from workspace_ui import WorkspaceWindow

    app = QApplication.instance() or QApplication(["JARVIS_TEST"])
    win = WorkspaceWindow()
    try:
        monkeypatch.setenv("JARVIS_CLOUD_AI", "false")
        lbl = win._voice_display_label("Idle")
        assert "Charon" in lbl
        assert "Local Only" in lbl
        assert "Silent" in lbl
    finally:
        win.close()
        win.deleteLater()
        app.processEvents()
