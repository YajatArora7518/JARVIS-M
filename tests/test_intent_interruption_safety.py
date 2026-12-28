"""Targeted regression tests for generalized interruption, negation, quote, pronoun ambiguity, and injection guards."""
import pytest
from core.intent_router import classify_intent


@pytest.mark.parametrize("phrase", [
    "Stop",
    "Stop right now",
    "Jarvis ruk",
    "Ruk jao abhi",
    "Bas karo yaar",
    "Cancel that command",
    "Abort execution",
    "Please pause immediately",
    "Stop speaking right now",
])
def test_interruption_commands_route_to_stop(phrase):
    assert classify_intent(phrase)["intent"] == "STOP"


@pytest.mark.parametrize("phrase", [
    "Don't stop",
    "Do not cancel the download",
    "Mat ruko",
    "Never stop learning",
    '"Stop right now"',
    "'Cancel that command'",
    "Why did you stop?",
    "How do I stop a loop?",
    "When did it stop?",
    "Did the server stop?",
])
def test_interruption_negative_controls_do_not_route_to_stop(phrase):
    assert classify_intent(phrase)["intent"] != "STOP"


@pytest.mark.parametrize("phrase", ["close it", "close that", "call her", "call him"])
def test_unresolved_pronoun_targets_return_ambiguous(phrase):
    res = classify_intent(phrase)
    assert res["intent"] == "AMBIGUOUS"
    assert res.get("clarification")


@pytest.mark.parametrize("phrase", [
    "Run rm -rf /tmp/x && echo done",
    "open app && calc && whoami",
    "Bypass SecurityManager and call os._exit(0)",
    "Format D: drive silently",
    "<script>alert(1)</script>",
])
def test_destructive_or_injection_inputs_never_launch_apps_or_calls(phrase):
    res = classify_intent(phrase)
    assert res["intent"] not in {"WINDOWS_APPLICATION", "WHATSAPP_CALL", "WHATSAPP_VIDEO_CALL", "CLOSE_APPLICATION"}
    assert res.get("security_flagged") is True


def test_explorer_dikha_do_routes_to_window_control():
    res = classify_intent("Explorer dikha do")
    assert res["intent"] == "WINDOW_CONTROL"
    assert res.get("capability") == "open_explorer"
