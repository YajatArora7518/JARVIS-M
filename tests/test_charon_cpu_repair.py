import pytest
from core import ai_policy


@pytest.mark.parametrize("query", [
    "यार विश सीपी उ क्या गरता है?",
    "जार्विस सी पी यू क्या करता है? तीन लाइन में बताओ",
    "Jarvis, CPU kya karta hai? Teen lines mein batao.",
])
def test_cpu_question(query):
    from core.command_pipeline import process_user_command
    reply = process_user_command(query, source="voice")
    assert reply["success"] and "Central Processing Unit" in reply["message"]
    assert len(reply["message"].splitlines()) == 3


def test_charon_output_scope(monkeypatch):
    monkeypatch.delenv("JARVIS_CLOUD_AI", raising=False)
    cfg = dict(natural_chat_voice=True, voice_name="Charon")
    p = dict(setup_completed=True, ai_provider="local_ai")
    monkeypatch.setattr("core.profile_manager.get_profile_metadata", lambda: p)
    monkeypatch.setattr("config.get_runtime_config", lambda: cfg)
    assert not ai_policy.reply_voice_allowed()
    p["charon_reply_only"] = True
    assert ai_policy.reply_voice_allowed()
    assert not ai_policy.is_cloud_ai_allowed()
    cfg["voice_name"] = "other"
    assert not ai_policy.reply_voice_allowed()
    cfg["voice_name"] = "Charon"
    monkeypatch.setenv("JARVIS_CLOUD_AI", "0")
    with pytest.raises(ai_policy.CloudAIBlocked):
        ai_policy.assert_reply_voice_allowed()
