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


def test_ollama_limit_is_not_success_and_pipeline_labels_partial():
    from core.command_pipeline import process_user_command

    wire = {"done": True, "done_reason": "length", "eval_count": 128, "response": "Partial text that"}
    with patch.object(ollama, "ensure_ollama_ready", return_value={"ready": True, "models": ["fixture:4b"]}), \
         patch.object(ollama, "open_local_inference", return_value=io.BytesIO(json.dumps(wire).encode())):
        result = ollama.generate_ollama_response("Explain")
    assert result["status"] == ollama.OLLAMA_INCOMPLETE
    assert result["done_reason"] == "length"
    assert not result["success"]
    with patch.object(ollama, "get_ollama_provider") as resolve:
        resolve.return_value.chat.return_value = result
        hud = process_user_command("Explain binary search using Ollama.", source="chat")
        process_user_command("Explain binary search in a detailed walkthrough using Ollama.", source="chat")
        assert resolve.return_value.chat.call_args.kwargs["timeout"] == 120
    assert not hud["success"] and hud["status"] == ollama.OLLAMA_INCOMPLETE
    assert hud["message"].startswith(ollama.INCOMPLETE_REPLY_NOTICE)
    assert hud["message"].endswith("Partial text that")


def test_stream_server_length_reason_remains_a_partial_failure():
    stream = b'{"response":"Partial text"}\n{"done":true,"done_reason":"length"}\n'
    with patch.object(ollama, "open_local_inference", return_value=io.BytesIO(stream)):
        output = provider().chat_stream("Explain")
        assert next(output) == "Partial text"
        with pytest.raises(ollama.OllamaResponseLimit, match="incomplete"):
            next(output)


def test_chat_discovers_model_after_offline_initialization():
    with patch.object(ollama, "get_available_ollama_models", return_value=[]):
        ai = ollama.OllamaProvider()
    with patch.object(ollama, "generate_ollama_response",
                      return_value={"success": True, "model_used": "fixture:4b"}) as generate:
        assert ai.chat("Explain")["success"]
        assert generate.call_args.kwargs["model"] is None
        assert generate.call_args.kwargs["num_predict"] == ollama.CHAT_TOKEN_BUDGET
    assert ai.persona_model == ai.tool_model == "fixture:4b"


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
    assert requested_observations("Hermes check open windows and audio devices") == ["active_windows_info", "audio_devices_info"]


def test_hermes_explicit_workflow_preserves_partial_receipt_on_cancellation():
    from core.command_pipeline import process_user_command
    from core.command_sequence import run_sequence_steps
    from unittest.mock import Mock

    commands = ["open Notepad", "open Calculator"]
    verify = {"success": True, "verified": True, "message": "Opened"}
    execute = Mock(return_value=verify)
    with patch("core.execution_control.execution_cancelled", side_effect=[False, True]):
        result = run_sequence_steps(commands, "chat", execute)
    assert result["status"] == "CANCELLED"
    assert result["steps"] == [{"step": 1, "command": commands[0], "result": verify}]
    assert result["remaining_commands"] == commands[1:]
    execute.assert_called_once_with(commands[0], source="chat")
    with patch("core.command_sequence.run_sequence_steps", return_value=result) as runner:
        dispatched = process_user_command("Hermes run: open Notepad then open Calculator", source="chat")
    assert dispatched["provider"] == "local_registry"
    assert dispatched["status"] == "CANCELLED"
    assert runner.call_args.args[0] == commands


def test_hermes_unavailable_planner_uses_verified_registry_pipeline():
    from core import hermes_planner
    from core.register_tools import initialize_all_tools
    initialize_all_tools()
    with patch.object(hermes_planner, "propose", side_effect=OSError("planner offline")):
        result = hermes_planner.run_observations(["cpu_info", "memory_info"], "chat", "fixture")
    assert result["provider"] == "local_registry"
    assert result["status"] == "COMPLETED"
    assert [step["parameters"]["tool_name"] for step in result["data"]["steps"]] == ["system_info", "system_info"]
    assert [step["parameters"]["tool_params"]["metric"] for step in result["data"]["steps"]] == ["cpu_info", "memory_info"]


@pytest.mark.parametrize("proposal", [["cpu_info", "cpu_info"], ["run_script"], {"tool": "cpu_info"}])
def test_hermes_rejects_changed_tool_plan(proposal):
    from core import hermes_planner
    with patch.object(hermes_planner, "installed_python", return_value="fixture"), patch(
        "core.ollama_provider.get_ollama_provider", return_value=provider()
    ), patch.object(hermes_planner, "_request_plan", return_value=json.dumps(proposal)):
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
    monkeypatch.delenv("JARVIS_PROFILE_ID", raising=False)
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



def test_hermes_worker_timeout_releases_request_lock(monkeypatch):
    from core import hermes_planner

    from queue import Queue
    from types import SimpleNamespace

    class WorkerInput:
        def write(self, value):
            pass

        def flush(self):
            pass

    worker = SimpleNamespace(stdin=WorkerInput())
    monkeypatch.setattr(hermes_planner, "_get_live_worker", lambda *args: (worker, Queue()))
    with patch.object(hermes_planner, "shutdown_hermes_worker") as shutdown:
        with pytest.raises(TimeoutError, match="timed out"):
            hermes_planner._request_plan(None, None, None, {}, timeout=0.01)
        shutdown.assert_called_once()



def test_typed_text_keeps_case_punctuation_and_newlines():
    from core.intent_router import classify_intent

    expected = "Hello JARVIS!\nLine TWO."
    result = classify_intent("Jarvis, type " + expected)
    assert result["intent"] == "TYPING"
    assert result["text"] == expected
    assert classify_intent("Write Python code for a calculator")["intent"] != "TYPING"


@pytest.mark.usefixtures("synthetic_voice_policy")
def test_missing_charon_credential_never_falls_back_to_windows_voice():
    from unittest.mock import MagicMock, patch
    from tests.test_runtime_glitches import speech_fixture

    voice = speech_fixture()
    voice._on_notice_cb = MagicMock()
    voice.speak("Emergency speech fixture")
    voice._speech_queue.put(None)
    prefs = {"natural_chat_voice": True, "voice_use_windows_when_charon_unavailable": True,
             "allow_robotic_voice_fallback": False}
    with patch("config.get_runtime_config", return_value=prefs), patch(
        "core.ai_policy.is_cloud_ai_allowed", return_value=True
    ), patch("config.get_api_key", return_value=""):
        voice._worker_loop()

    voice._on_notice_cb.assert_called_once()
    notice_txt = voice._on_notice_cb.call_args.args[0]
    assert "Voice unavailable" in notice_txt
    assert "no fallback voice" in notice_txt
    assert voice.diagnostics()["provider"] is None
    assert voice.diagnostics()["generation_error"] == "Gemini key missing in Windows credentials."


def test_explicit_ollama_generation_stays_on_local_route():
    from unittest.mock import MagicMock, patch
    from core.command_pipeline import process_user_command

    provider = MagicMock()
    provider.chat.return_value = {"success": True, "status": "READY", "text": "Divide a sorted list.",
                                  "model_used": "fixture-model"}
    with patch("core.ollama_provider.get_ollama_provider", return_value=provider), patch(
        "core.ai_multitier_engine.get_ai_engine"
    ) as cloud_router:
        answer = process_user_command("Jarvis, explain binary search using local Ollama.", source="chat")
    assert answer["model_used"] == "fixture-model"
    provider.chat.assert_called_once_with("explain binary search", timeout=45)
    cloud_router.assert_not_called()
