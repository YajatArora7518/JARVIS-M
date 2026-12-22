"""Regression coverage for conversational intelligence, multilingual STT confidence, and Windows operator parity."""
import io
import os
import sys
import warnings
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def test_phase1_case1_and_case2_casual_status_never_hit_web_search_or_windows_error():
    from core.intent_router import classify_intent
    from core.command_pipeline import process_user_command, reset_conversation_context

    reset_conversation_context()
    for prompt in (
        "Hey, what's up? What are you doing?",
        "What are you doing? Are you busy doing any work?",
        "Are you working on something?",
        "Is everything working?",
    ):
        cls = classify_intent(prompt)
        assert cls["intent"] == "PERSONAL_ASSISTANT_STATUS", f"Bad intent for {prompt!r}: {cls}"
        assert cls.get("tool") is None
        with patch("actions.web_search.web_search_structured", side_effect=AssertionError("web_search must not run")):
            res = process_user_command(prompt, source="voice")
        assert res["success"] is True and res["verified"] is True
        msg = res["message"].casefold()
        assert "requested windows/app action" not in msg
        assert "execute aur verify nahi hua" not in msg
        # Must not echo the status query itself as an active foreground task
        assert prompt.casefold() not in msg


def test_phase1_case3_hinglish_status_and_clock_combined():
    from core.intent_router import classify_intent
    from core.command_pipeline import process_user_command, reset_conversation_context

    reset_conversation_context()
    prompt = "Tu kya kar raha hai? Kaisa hai? Aur bata, abhi time kya ho raha hai?"
    cls = classify_intent(prompt)
    assert cls["intent"] == "PERSONAL_ASSISTANT_STATUS"
    assert cls.get("include_time") is True

    res = process_user_command(prompt, source="voice")
    assert res["success"] is True and res["verified"] is True
    assert res.get("intent") == "PERSONAL_ASSISTANT_STATUS"
    msg = res["message"]
    assert ("AM" in msg or "PM" in msg), f"Expected verified local clock time in {msg!r}"
    assert "Requested Windows/app action" not in msg


def test_phase3_routing_taxonomy_across_english_hindi_and_hinglish():
    from core.intent_router import classify_intent

    cases = [
        ("How are you?", "CASUAL_CONVERSATION", None),
        ("Kaisa hai bhai?", "CASUAL_CONVERSATION", None),
        ("Hey JARVIS", "CASUAL_CONVERSATION", None),
        ("Good evening", "CASUAL_CONVERSATION", None),
        ("Good morning", "MORNING_BRIEFING", None),
        ("What are you doing?", "PERSONAL_ASSISTANT_STATUS", None),
        ("What did I ask you to do?", "PERSONAL_ASSISTANT_STATUS", None),
        ("What time is it?", "CURRENT_TIME", "system_info"),
        ("Abhi time kya ho raha hai?", "CURRENT_TIME", "system_info"),
        ("Open Chrome", "WINDOWS_APPLICATION", "open_app"),
        ("Search Google for Python tutorials", "WEB_SEARCH", "web_search"),
        ("What is recursion?", "INFORMATIONAL_QUESTION", None),
        ("Can you explain pointers in C?", "INFORMATIONAL_QUESTION", None),
        ("Check my next class", "COLLEGE_QUERY", "college_mode"),
        ("What's my RAM usage?", "SYSTEM_TELEMETRY", "system_info"),
        ("Latest FFWS rankings", "WEB_SEARCH", "web_search"),
    ]
    for prompt, exp_intent, exp_tool in cases:
        got = classify_intent(prompt)
        assert got["intent"] == exp_intent, f"Prompt {prompt!r}: expected {exp_intent}, got {got}"
        if exp_tool is not None:
            assert got.get("tool") == exp_tool, f"Prompt {prompt!r}: expected tool {exp_tool}, got {got}"


def test_phase3_conceptual_questions_and_casual_never_call_web_search():
    from core.command_pipeline import process_user_command

    fake_ai = SimpleNamespace(
        generate_response=lambda prompt, **_kw: {
            "success": True,
            "text": "Recursion is when a function calls itself with a smaller subproblem until reaching a base case.",
            "model": "llama3.1:8b",
            "tier": "TIER_1_OLLAMA",
        },
        add_turn=lambda *a, **k: None,
    )
    with patch("actions.web_search.web_search_structured", side_effect=AssertionError("conceptual query hit web_search")), \
         patch("core.ai_multitier_engine.get_ai_engine", return_value=fake_ai):
        res = process_user_command("What is recursion?", source="voice")
    assert res["success"] is True and res["verified"] is True
    assert res["intent"] == "INFORMATIONAL_QUESTION"
    assert "recursion" in res["message"].lower()


def test_phase3_multi_turn_history_and_followup_context():
    from core.command_pipeline import process_user_command, reset_conversation_context

    reset_conversation_context()
    fake_ai = SimpleNamespace(
        generate_response=lambda prompt, **_kw: {
            "success": True,
            "text": "Hey! Doing great and ready to assist.",
            "model": "gemma3:4b",
            "tier": "TIER_1_OLLAMA",
        },
        add_turn=lambda *a, **k: None,
    )
    fake_chrome = {"success": True, "verified": True, "app": "Google Chrome", "message": "Opened Google Chrome."}
    fake_yt = {"success": True, "verified": True, "app": "YouTube", "message": "Opened https://www.youtube.com in Chrome."}

    with patch("core.ai_multitier_engine.get_ai_engine", return_value=fake_ai):
        process_user_command("How are you?", source="voice")
    with patch("actions.open_app.open_app_structured", side_effect=[fake_chrome, fake_yt]):
        r_chrome = process_user_command("Open Chrome.", source="voice")
        r_yt = process_user_command("Now open YouTube.", source="voice")

    assert r_chrome["success"] is True
    assert r_yt["success"] is True
    r_hist = process_user_command("What did I ask you to do?", source="voice")
    assert r_hist["success"] is True
    assert "Open Chrome." in r_hist["message"]
    assert "Now open YouTube." in r_hist["message"]


def test_phase4_stt_rejects_low_confidence_greek_and_rescores_to_english():
    from core.local_stt import LocalSTTEngine

    eng = LocalSTTEngine.__new__(LocalSTTEngine)
    eng._lock = __import__("threading").Lock()
    eng._is_ready = True
    eng._device = "cuda"
    eng._compute_type = "float16"
    eng._last_latency_ms = 0.0
    eng._allowed_languages = {"en", "hi", "ur"}
    eng._min_lang_prob = 0.45
    eng._last_meta = {}

    call_langs = []

    def _fake_transcribe(_audio, **kw):
        lang = kw.get("language")
        call_langs.append(lang)
        if lang is None:
            seg = SimpleNamespace(text="Τα αλετήρα.", no_speech_prob=0.12, avg_logprob=-0.9)
            info = SimpleNamespace(language="el", language_probability=0.14)
            return [seg], info
        if lang == "en":
            seg = SimpleNamespace(text="What are you doing?", no_speech_prob=0.05, avg_logprob=-0.25)
            info = SimpleNamespace(language="en", language_probability=0.92)
            return [seg], info
        seg = SimpleNamespace(text="", no_speech_prob=0.9, avg_logprob=-1.9)
        return [seg], SimpleNamespace(language="hi", language_probability=0.1)

    eng._model = SimpleNamespace(transcribe=_fake_transcribe)
    text, _ms = eng.transcribe(b"\x00\x01" * 1600)
    meta = eng.get_last_meta()
    assert text == "What are you doing?"
    assert meta["second_pass"] is True
    assert meta["initial_detected_lang"] == "el"
    assert None in call_langs and "en" in call_langs


def test_phase4_stt_rejects_unintelligible_greek_noise_instead_of_executing_garbage():
    from core.local_stt import LocalSTTEngine

    eng = LocalSTTEngine.__new__(LocalSTTEngine)
    eng._lock = __import__("threading").Lock()
    eng._is_ready = True
    eng._device = "cpu"
    eng._compute_type = "int8"
    eng._last_latency_ms = 0.0
    eng._allowed_languages = {"en", "hi", "ur"}
    eng._min_lang_prob = 0.45
    eng._last_meta = {}

    def _fake_noise(_audio, **kw):
        lang = kw.get("language")
        if lang is None:
            return [SimpleNamespace(text="Τα αλετήρα.", no_speech_prob=0.82, avg_logprob=-1.5)], SimpleNamespace(language="el", language_probability=0.14)
        return [], SimpleNamespace(language=lang, language_probability=0.1)

    eng._model = SimpleNamespace(transcribe=_fake_noise)
    text, _ms = eng.transcribe(b"\x00\x01" * 1600)
    meta = eng.get_last_meta()
    assert text == ""
    assert str(meta.get("rejected_reason") or "").startswith("low_confidence:el:0.14")


def test_phase5_llm_fallback_never_attaches_windows_error_to_casual_question():
    from core.command_pipeline import process_user_command

    fake_prov = MagicMock()
    fake_prov.persona_model = "gemma3:4b"
    fake_ai = SimpleNamespace(
        generate_response=lambda prompt, **_kw: {
            "success": True,
            "text": "I'm doing great! I've opened Chrome previously in examples, nothing active right now.",
            "model": "gemma3:4b",
            "tier": "TIER_1_OLLAMA",
        },
        add_turn=lambda *a, **k: None,
    )
    with patch("core.ollama_provider.is_ollama_available", return_value=True), \
         patch("core.ollama_provider.get_ollama_provider", return_value=fake_prov), \
         patch("core.ai_multitier_engine.get_ai_engine", return_value=fake_ai):
        # Use an OTHER-routed conversational prompt (non-action)
        res = process_user_command("Tell me a tiny motivational line for studying", source="voice")
    assert res["success"] is True
    assert "Requested Windows/app action" not in res["message"]


def test_phase9_win11_notepad_textpattern_readback():
    from actions.windows_window_controller import _read_notepad_editor_text

    doc = SimpleNamespace(
        is_visible=lambda: True, has_keyboard_focus=lambda: True,
        iface_text=SimpleNamespace(DocumentRange=SimpleNamespace(GetText=lambda _n: "Dear Sir,\nLeave letter.\n")),
        window_text=lambda: "",
    )
    fake_win = SimpleNamespace(descendants=lambda control_type=None, depth=None: [doc] if control_type == "Document" else [])
    fake_app = MagicMock()
    fake_app.connect.return_value.window.return_value = fake_win
    u32_mock = MagicMock()
    u32_mock.EnumChildWindows.return_value = 0

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with patch("actions.windows_window_controller._u32", return_value=u32_mock), \
             patch("pywinauto.Application", return_value=fake_app):
            readable, txt = _read_notepad_editor_text(12345)
            doc.is_visible = lambda: False
            assert _read_notepad_editor_text(12345) == (False, "")
    assert readable is True and "Leave letter." in txt
