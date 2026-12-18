import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest


def test_vault_has_precedence(monkeypatch):
    from config import get_api_key
    monkeypatch.delenv("JARVIS_PROFILE_ID", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY","env-fixture")
    monkeypatch.setenv("GOOGLE_API_KEY","google-fixture")
    with patch("keyring.get_password",return_value="vault-fixture") as read:
        assert get_api_key()=="vault-fixture"
        read.assert_called_once_with("JARVIS","GEMINI_API_KEY")
    with patch("keyring.get_password",return_value=None):
        assert get_api_key()=="env-fixture"
        monkeypatch.delenv("GEMINI_API_KEY")
        assert get_api_key()=="google-fixture"


@pytest.mark.parametrize("code,reason,expected",[(400,"API_KEY_INVALID","CREDENTIAL"),(403,"","PERMISSION"),
    (404,"","MODEL"),(429,"","QUOTA"),(504,"","TIMEOUT")])
def test_provider_failures(code,reason,expected):
    from core.ai_multitier_engine import provider_failure
    error=RuntimeError(reason)
    error.code=code
    assert provider_failure(error)==expected


def test_resumed_function_call_reuses_result_and_uncertain_call_stays_unknown():
    from main import JarvisLive
    live=JarvisLive.__new__(JarvisLive)
    call=SimpleNamespace(id="one",name="assistant_command",args={"query":"fixture"})
    receipt=object()
    live._execute_live_call=AsyncMock(return_value=receipt)
    assert asyncio.run(live._execute_tool(call)) is receipt
    assert asyncio.run(live._execute_tool(call)) is receipt
    live._execute_live_call.assert_awaited_once()
    call.id="two"
    live._execute_live_call.side_effect=asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(live._execute_tool(call))
    assert asyncio.run(live._execute_tool(call)).response["status"]=="UNKNOWN"
    assert live._execute_live_call.await_count==2


def test_hinglish_pending_routes_to_existing_board():
    from core.intent_router import classify_intent
    assert classify_intent("Jarvis, mujhe kal ka pending kaam bata")["intent"]=="TASK_MANAGER"


def test_unregistered_tool_never_reaches_authorized_stage():
    from core.tool_registry import ToolRegistry
    result=ToolRegistry().execute_tool("missing-fixture",{})
    assert result.lifecycle==["REQUESTED","FAILED"]

def test_504_fails_over_and_cools_down_without_repeating_gemini(monkeypatch):
    import json
    from unittest.mock import MagicMock
    from core import ai_multitier_engine as engine
    with patch("config.get_api_key", return_value="fixture"), patch("config.get_runtime_config",return_value={}):
        brain=engine.MultiTierAIEngine()
    brain.cloud_model="fixture-model"
    retry=RuntimeError("DEADLINE_EXCEEDED")
    retry.code=504
    http=MagicMock()
    http.__enter__.return_value.read.return_value=json.dumps({"model":"fixture-route","choices":[{"message":{"content":"OK"}}]}).encode()
    monkeypatch.setattr(engine,"_EXHAUSTED_GEMINI_MODELS",{})
    with patch("core.ai_policy.is_cloud_ai_allowed",return_value=True), patch("google.genai.Client") as client, patch("urllib.request.urlopen",return_value=http):
        generate=client.return_value.models.generate_content
        generate.side_effect=retry
        for _ in range(2):
            result=brain.generate_response("hello",system_override="fixture",prefer_cloud=True,record_history=False)
            assert result["tier"]=="TIER_3_OPENROUTER" and result["text"]=="OK"
        generate.assert_called_once()


def test_code_question_requests_source():
    from core.intent_router import classify_intent
    result=classify_intent("Jarvis, mera code dekh aur bata error kya hai")
    assert result["intent"]=="AMBIGUOUS" and "snippet" in result["clarification"]
