"""Regression checks for installed-model routing and local inference boundaries."""
import io
import json
from unittest.mock import patch

import pytest

from core import ollama_provider as ollama


def provider():
    with patch.object(ollama, "get_available_ollama_models", return_value=["fixture:4b"]):
        return ollama.OllamaProvider()


def test_unlisted_installed_model_selected_for_both_roles():
    ai = provider()
    assert ai.persona_model == ai.tool_model == "fixture:4b"


def test_local_inference_rejects_external_endpoint():
    with patch("urllib.request.build_opener") as opener:
        with pytest.raises(ValueError, match="loopback"):
            ollama.open_local_inference("http://localhost.example.invalid", None, 1)
        opener.assert_not_called()


def test_unknown_structured_capability_rejected():
    result = {"response": json.dumps({"capability": "unknown"})}
    with patch.object(ollama, "open_local_inference", return_value=io.BytesIO(json.dumps(result).encode())):
        assert not provider().generate_structured_action("test", ["current_time"])["success"]


def test_incomplete_stream_is_a_failure():
    with patch.object(ollama, "open_local_inference", return_value=io.BytesIO(b'{"response":"partial"}\n')):
        with pytest.raises(RuntimeError, match="interrupted"):
            list(provider().chat_stream("test"))


def test_two_profiles_get_separate_context(monkeypatch, tmp_path):
    from core.ai_multitier_engine import get_ai_engine
    from agent.daily_planner import get_daily_planner
    from memory.memory_manager import save_memory, load_memory
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", "10916149-64b5-428c-9071-cfdfeef677d0")
    first = get_ai_engine()
    first.add_turn("user", "private fixture")
    save_memory({"notes": {"fixture": {"value": "private fixture"}}})
    planner = get_daily_planner()
    monkeypatch.setenv("JARVIS_PROFILE_ID", "5d392bd2-28de-4c7c-aa63-980971a982f9")
    second = get_ai_engine()
    assert first.memory_path != second.memory_path
    assert second.get_history_formatted() == ""
    assert load_memory()["notes"] == {}
    assert get_daily_planner().path != planner.path


def test_hermes_explicit_requests_limit_tools_and_remove_duplicates():
    from core.hermes_planner import requested_observations
    assert requested_observations("Hermes, check CPU and RAM and CPU") == ["cpu_info", "memory_info"]
    assert requested_observations("Hermes check RAM and send a text") == []


@pytest.mark.parametrize("proposal", [["cpu_info", "cpu_info"], ["run_script"], {"tool": "cpu_info"}])
def test_hermes_rejects_changed_tool_plan(proposal):
    from core import hermes_planner
    from subprocess import CompletedProcess
    worker = CompletedProcess([], 0, stdout="JARVIS_PLAN=" + json.dumps(json.dumps(proposal)))
    with patch.object(hermes_planner, "installed_python", return_value="fixture"), patch(
        "core.ollama_provider.get_ollama_provider", return_value=provider()
    ), patch("subprocess.run", return_value=worker):
        with pytest.raises(ValueError, match="requested observations"):
            hermes_planner.propose(["cpu_info", "memory_info"])


def test_hermes_denied_observation_never_reaches_executor():
    from core import hermes_planner
    with patch.object(hermes_planner, "propose", return_value=["cpu_info"]), patch(
        "core.security.default_security_manager.validate_and_authorize", return_value=(False, "blocked")
    ), patch("agent.task_planner.default_task_planner.execute_plan") as execute:
        assert hermes_planner.run_observations(["cpu_info"], "chat", "fixture")["status"] == "DENIED"
        execute.assert_not_called()


def test_windows_encrypted_connectors_round_trip(monkeypatch, tmp_path):
    import actions.contact_directory as contacts
    from agent.awareness.college_google import save_secret, load_secret
    secret = {"refresh_token": "synthetic-acceptance-value"}
    monkeypatch.setattr(contacts, "TOKEN", tmp_path / "contacts.json")
    contacts._store_token(secret)
    assert contacts._load_token() == secret
    file = tmp_path / "college.json"
    save_secret(file, secret)
    assert load_secret(file) == secret
    assert all(secret["refresh_token"] not in path.read_text() for path in (contacts.TOKEN, file))


def test_downloads_preview_is_never_executed():
    from core.command_pipeline import process_user_command
    with patch("core.hermes_planner.propose", return_value=["Review groups", "Suggest folders"]), patch(
        "core.tool_registry.default_tool_registry.execute_tool"
    ) as execute:
        out = process_user_command("Downloads organize karne ka plan banao, files move mat karna.")
        assert out["status"] == "PLAN_ONLY" and out["executed_tools"] == []
        execute.assert_not_called()


def test_call_correction_reads_last_state_without_dialling():
    from core.command_pipeline import process_user_command
    with patch("core.tool_registry.default_tool_registry.execute_tool") as execute:
        out = process_user_command("Call nahi lagi, status check karo.")
        assert out["status"] == "LAST_RECORDED_STATE" and not out["new_call_attempted"]
        execute.assert_not_called()
