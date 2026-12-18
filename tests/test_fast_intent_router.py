"""tests/test_fast_intent_router.py
Unit tests for Fast Deterministic Intent Router in English, Hindi, and Hinglish.
"""
from core.fast_intent_router import resolve_fast_intent, normalize_intent_text


def test_fast_intent_router_user_examples():
    commands = [
        ("Open my mail.", "mail", "open"),
        ("Meri mail kholo.", "mail", "open"),
        ("Show unread emails.", "mail", "open"),
        ("Meri attendance dikhao.", "attendance", "open"),
        ("Aaj meri classes kya hain?", "timetable", "open"),
        ("Open WhatsApp.", "whatsapp", "open"),
        ("Open Spotify.", "spotify", "launch_native"),
        ("Show my schedule.", "calendar", "open"),
        ("Start coding.", "coding", "open"),
        ("Open YouTube.", "youtube", "open"),
        ("Show my reminders.", "tasks", "open"),
        ("Open stock market.", "stock", "open"),
        ("Show my assignments.", "tasks", "open"),
        ("Open settings.", "settings", "open"),
        ("Start research.", "research", "open"),
        ("Close this panel.", "panel_close", "close"),
        ("Switch to calendar.", "calendar", "open"),
        ("Minimize Gmail.", "panel_minimize", "minimize"),
        ("Jarvis, good morning.", "morning_briefing", "open"),
    ]

    for cmd, expected_target, expected_action in commands:
        res = resolve_fast_intent(cmd)
        assert res.get("matched") is True, f"Command '{cmd}' failed to match!"
        assert res.get("target") == expected_target, f"'{cmd}' target expected {expected_target}, got {res.get('target')}"
        assert res.get("action") == expected_action, f"'{cmd}' action expected {expected_action}, got {res.get('action')}"
        assert len(res.get("voice_ack", "")) > 0


def test_fast_intent_router_non_matches():
    # Ambiguous or complex queries should return matched=False to allow LLM / multi-step execution
    non_matches = [
        "Why is the sky blue?",
        "Explain quantum entanglement",
        "Write a python script that parses a log file and aggregates status codes",
        "How do I fix a circular import in python?",
    ]
    for q in non_matches:
        res = resolve_fast_intent(q)
        assert res.get("matched") is False
