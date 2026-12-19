"""Regression & held-out verification tests for multilingual intent understanding,
multi-turn window/context continuity, adaptive GPU/RAM residency, and TTS echo suppression.
"""

from __future__ import annotations

import collections
import os
import time
from types import SimpleNamespace
from unittest.mock import patch


def test_multilingual_normalizer_covers_hindi_hinglish_and_typos():
    from core.multilingual_normalizer import normalize_multilingual_command

    cases = [
        ("अभी समय क्या हो रहा है?", "abhi samay kya ho raha hai"),
        ("मेरे कंप्यूटर में कितनी रैम खाली है?", "mere computer mein kitni ram free hai"),
        ("Chrom browser khollo zara", "chrome browser kholo zara"),
        ("Batry kitni percent bachi hai", "battery kitni percent bachi hai"),
        ("मेरी कॉलेज उपस्थिति कितनी है?", "meri college attendance kitni hai"),
    ]
    for raw, expected_sub in cases:
        res = normalize_multilingual_command(raw)
        assert res.original == raw
        assert expected_sub in res.normalized.lower(), f"{raw!r} -> {res.normalized!r}"


def test_hybrid_semantic_router_generalization_and_safety():
    from core.intent_router import classify_intent

    expected_intents = [
        ("Sup buddy, everything good?", {"CASUAL_CONVERSATION"}),
        ("Are you occupied with anything at the moment?", {"PERSONAL_ASSISTANT_STATUS"}),
        ("Aur bata, kya chal raha hai?", {"PERSONAL_ASSISTANT_STATUS"}),
        ("Could you give me the current clock time?", {"CURRENT_TIME"}),
        ("Mere laptop mein kya chal raha hai?", {"SYSTEM_TELEMETRY"}),
        ("Tu itni RAM kyun use kar raha hai?", {"SYSTEM_TELEMETRY"}),
        ("Why is Chrome using so much RAM?", {"SYSTEM_TELEMETRY"}),
        ("Pointers samjha de.", {"INFORMATIONAL_QUESTION"}),
        ("Iske baare mein aur bata", {"INFORMATIONAL_QUESTION"}),
        ("Ab English mein samjha", {"INFORMATIONAL_QUESTION"}),
        ("Kal meri class hai kya?", {"COLLEGE_QUERY"}),
        ("Mere college ke mails mein kuch important hai?", {"COLLEGE_QUERY"}),
        ("Jo window abhi minimize ki thi, use wapas kholo.", {"WINDOW_CONTROL"}),
        ("Notpad open kar do bhai", {"WINDOWS_APPLICATION"}),
        ("स्क्रीनशॉट लो", {"SCREENSHOT"}),
        ("मेरा जीपीयू कौन सा है?", {"SYSTEM_TELEMETRY"}),
        ("पॉइंटर्स क्या होते हैं बताओ", {"INFORMATIONAL_QUESTION"}),
    ]
    for text, allowed in expected_intents:
        got = classify_intent(text)
        assert got.get("intent") in allowed, f"{text!r} -> {got}"

    # Noisy/ambiguous utterances must never trigger mutating desktop actions
    unsafe = {"WINDOWS_APPLICATION", "CLOSE_APPLICATION", "WINDOW_CONTROL", "WHATSAPP_MESSAGE", "WHATSAPP_CALL", "FILESYSTEM_CONTROL", "SENSITIVE"}
    for noisy in ("...", "uhh", "blah blah xyz", "qwerty asdf zxcv", "theek hai", "maybe do that thing"):
        got = classify_intent(noisy).get("intent")
        assert got not in unsafe, f"Noisy {noisy!r} triggered unsafe intent {got}"


def test_youtube_open_homepage_vs_search_and_sequence_split():
    from actions.youtube_browser import parse_youtube_request
    from core.command_sequence import split_sequence

    assert parse_youtube_request("YouTube open kar.") is None
    assert parse_youtube_request("youtube kholo.") is None
    assert split_sequence("Chrome khol aur YouTube open kar.") == ["Chrome khol", "YouTube open kar."]
    assert split_sequence("Open VS Code and Notepad") == ["Open VS Code", "Open Notepad"]


def test_close_prev_and_restore_minimized_window_context():
    from core.command_pipeline import _detect_follow_up_intent, _update_execution_context, reset_conversation_context

    reset_conversation_context()
    _update_execution_context("CMD-1", "Calculator kholo", "calculator", "open_app", "SUCCESS", "")

    fu_close = _detect_follow_up_intent("usko band kar")
    assert fu_close is not None
    assert fu_close["type"] == "close_previous"
    assert fu_close["target"] == "calculator"

    # Explicit minimize-restore phrases must NOT be hijacked by retry logic
    fu_restore = _detect_follow_up_intent("jo window abhi minimize ki thi, use wapas kholo.")
    assert fu_restore is None


def test_ram_breakdown_no_double_count_shape():
    from actions.system_telemetry import get_ram_breakdown

    bd = get_ram_breakdown("self")
    assert "jarvis_private_mb" in bd and bd["jarvis_private_mb"] >= 0.0
    assert "ollama_private_mb" in bd and bd["ollama_private_mb"] >= 0.0
    assert bd["system"]["total_gb"] > 0


def test_residency_manager_coordinates_whisper_vram_and_keep_alive(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_USER_DATA_DIR", str(tmp_path))
    from core.smart_model_router import SmartModelRouter

    router = SmartModelRouter()
    monkeypatch.setattr(router, "get_whisper_vram_reserve_gb", lambda: 0.75)
    monkeypatch.setattr(router, "read_gpu_vram", lambda force=False: {"used_mb": 6100, "total_mb": 8151})

    evicted = []
    with patch("core.ollama_provider.unload_idle_models", side_effect=lambda *a, **kw: evicted.append("gemma3:4b") or ["gemma3:4b"]):
        res = router.prepare_residency_for_switch(
            "llama3.1:8b",
            loaded_ps=[{"name": "gemma3:4b", "vram_gb": 2.68, "canonical": "gemma3:4b"}],
        )
    assert res == ["gemma3:4b"]
    assert evicted == ["gemma3:4b"]

    with patch("core.smart_model_router.read_system_memory_pressure", return_value={"ram_pct": 93, "avail_gb": 1.1}):
        assert router.recommended_keep_alive() == "10m"
    with patch("core.smart_model_router.read_system_memory_pressure", return_value={"ram_pct": 72, "avail_gb": 4.5}):
        assert router.recommended_keep_alive() == os.environ.get("OLLAMA_KEEP_ALIVE", "2h")


def test_tts_self_echo_suppression_preserves_jarvis_ruk_barge_in():
    import main as jarvis_main
    from core.voice_foundation import BargeInCoordinator

    fake = SimpleNamespace()
    fake.BARGE_IN_WORDS = jarvis_main.JarvisLive.BARGE_IN_WORDS
    fake._barge_in_coordinator = BargeInCoordinator(fake.BARGE_IN_WORDS)
    fake._recent_tts_texts = collections.deque(maxlen=6)
    fake._recent_tts_texts.append((time.monotonic(), "abhi academic break hai active semester mein koi next class verified nahi hai"))
    fake._check_barge_in_phrase_only = lambda txt: jarvis_main.JarvisLive._check_barge_in_phrase_only(fake, txt)

    # Trailing Charon playback captured by mic must be suppressed as self-echo
    assert jarvis_main.JarvisLive._is_probable_tts_echo(fake, "active semester mein koi next class verified nahi hai") is True
    # Genuine user question is NOT suppressed
    assert jarvis_main.JarvisLive._is_probable_tts_echo(fake, "Jarvis Chrome kholo") is False
    # Interruption phrase "Jarvis ruk" is NEVER suppressed even if recent TTS overlapped
    assert jarvis_main.JarvisLive._is_probable_tts_echo(fake, "Jarvis ruk") is False
