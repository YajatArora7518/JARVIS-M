"""Tests for core/language_policy.py and per-turn same-language matching."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.language_policy import (
    detect_turn_language,
    language_instruction,
    parse_explicit_language_request,
)
from core.voice_conversation import natural_action_reply
from core.conversation_style import get_conversation_style


def test_detects_english_questions_and_technical_terms():
    for text in (
        "Jarvis, what is my next class?",
        "Explain binary search complexity O(log n)",
        "Fix main.py crash in menu",
        "Check system under par",
        "Open Chrome",
    ):
        d = detect_turn_language(text)
        assert d.language == "english", f"Expected english for {text!r}, got {d}"


def test_detects_devanagari_hindi():
    for text in (
        "मेरा आज का शेड्यूल क्या है?",
        "जार्विस, क्रोम खोल दो",
        "आज का मौसम कैसा है?",
    ):
        d = detect_turn_language(text)
        assert d.language == "hindi", f"Expected hindi for {text!r}, got {d}"


def test_detects_natural_hinglish():
    for text in (
        "Jarvis, aaj meri classes kab hain?",
        "Chrome khol do bhai",
        "Binary search samjhao yaar",
        "Mera timetable check karo",
    ):
        d = detect_turn_language(text)
        assert d.language == "hinglish", f"Expected hinglish for {text!r}, got {d}"


def test_explicit_language_overrides_and_consecutive_turn_switching():
    assert parse_explicit_language_request("Reply in English please") == "english"
    assert parse_explicit_language_request("Hindi mein baat karo") == "hindi"
    assert parse_explicit_language_request("Hinglish mein bolo") == "hinglish"

    d1 = detect_turn_language("Jarvis, aaj kya plan hai?")
    d2 = detect_turn_language("Summarize this research paper.")
    d3 = detect_turn_language("अगली क्लास कब है?")
    d4 = detect_turn_language("Ab Hinglish mein batao")
    d5 = detect_turn_language("Jarvis")

    assert d1.language == "hinglish"
    assert d2.language == "english"
    assert d3.language == "hindi"
    assert d4.language == "hinglish"
    assert d5.language == "hinglish"  # bare wake preserves most recent


def test_natural_action_reply_matches_user_language():
    res = {"success": True, "verified": True, "message": "Opened Chrome."}
    assert natural_action_reply(res) == "Chrome khol diya, bhai."
    assert natural_action_reply(res, user_text="Reply in English: open Chrome") == "Opened Chrome."
    assert natural_action_reply(res, user_text="क्रोम खोल दो") == "Chrome खोल दिया।"
    assert natural_action_reply(res, user_text="Chrome khol do") == "Chrome khol diya, bhai."


def test_conversation_style_appends_language_rule_only_when_user_text_given():
    base = get_conversation_style()
    assert "[TURN LANGUAGE RULE:" not in base

    en = get_conversation_style(user_text="What is my next lecture?")
    assert "[TURN LANGUAGE RULE: ENGLISH]" in en
    assert "CSD 1001" not in en or "English" in en

    hi = get_conversation_style(user_text="आज क्या काम है?")
    assert "[TURN LANGUAGE RULE: HINDI]" in hi
    assert "[TURN LANGUAGE RULE: HINGLISH]" in language_instruction("Kal ka plan batao")


def test_canonical_three_language_college_schedule_responses():
    from actions.college_mode import college_mode
    from core.intent_router import classify_intent

    q_en = "Jarvis, what is my next class?"
    q_hi = "जार्विस, मेरी अगली क्लास कब है?"
    q_hg = "Jarvis, meri next class kab hai?"

    assert classify_intent(q_en)["intent"] == "COLLEGE_QUERY"
    assert classify_intent(q_hi)["intent"] == "COLLEGE_QUERY"
    assert classify_intent(q_hg)["intent"] == "COLLEGE_QUERY"

    r_en = college_mode({"query": q_en})
    r_hi = college_mode({"query": q_hi})
    r_hg = college_mode({"query": q_hg})

    assert r_en["success"] and ("next class is" in r_en["message"].lower() or "right now you have" in r_en["message"].lower() or "no further classes" in r_en["message"].lower())
    assert r_hi["success"] and any("\u0900" <= ch <= "\u097f" for ch in r_hi["message"])
    assert r_hg["success"] and ("next class" in r_hg["message"].lower() or "class chal rahi" in r_hg["message"].lower() or "scheduled nahi" in r_hg["message"].lower())
