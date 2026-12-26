"""Regression evidence for confirmed continuation defects."""
from unittest.mock import patch


def test_explicit_app_list_keeps_unknown_middle_target_and_stops():
    from core.command_sequence import execute_sequence
    calls=[]
    def execute(command,source):
        calls.append(command)
        ok='UnknownFixture' not in command
        return {'success':ok,'verified':ok,'message':command}
    result=execute_sequence('Open Notepad, UnknownFixture and Calculator','chat',execute)
    assert calls==['Open Notepad','Open UnknownFixture']
    assert result['remaining_commands']==['Open Calculator']
    assert not result['success'] and not result['verified']


def test_quoted_message_is_not_an_app_list():
    from core.command_sequence import split_sequence
    assert split_sequence('send Rahul "Open Notepad, Calculator and Chrome"') is None


def test_ollama_invalidation_clears_cached_health():
    import core.ollama_provider as provider
    with patch.object(provider,'is_ollama_available',return_value=True), patch.object(provider,'get_available_ollama_models',return_value=['fixture-model']):
        assert provider.check_ollama_health(required_model='fixture-model')['ready']
    provider.invalidate_ollama_cache()
    with patch.object(provider,'is_ollama_available',return_value=False):
        result=provider.check_ollama_health(required_model='fixture-model')
    assert not result['ready'] and result['status']=='OLLAMA_UNAVAILABLE'


def test_hinglish_whatsapp_read_keeps_current_tool_contract():
    from core.intent_router import classify_intent
    for query in ['Rahul ka WhatsApp message batao','Check my WhatsApp']:
        result=classify_intent(query)
        assert result['intent']=='WHATSAPP_READ'
        assert result['tool']=='whatsapp'
        assert result['action']=='read'


def test_named_argument_with_kwargs_is_not_lost_in_lazy_dispatch():
    from core.tool_invocation import invoke_tool
    seen=[]
    def handler(query='',**kwargs):
        seen.append((query,kwargs))
        return query
    assert invoke_tool(handler,{'query':'Priya'})=='Priya'
    assert len(seen)==1 and 'parameters' not in seen[0][1]


def test_account_read_permission_denial_does_not_call_provider():
    from core.command_pipeline import process_user_command,reset_conversation_context
    reset_conversation_context()
    with patch('agent.awareness.permissions.permission_manager.is_granted',return_value=False), patch('agent.awareness.email_provider.email_provider.check_inbox') as read:
        result=process_user_command('Check my Gmail')
    assert result['status']=='PERMISSION_REQUIRED' and not result['success']
    read.assert_not_called()


def test_browser_login_is_not_mailbox_content_evidence():
    from core.command_pipeline import process_user_command,reset_conversation_context
    reset_conversation_context()
    with patch('agent.awareness.permissions.permission_manager.is_granted',return_value=True), patch('agent.awareness.permissions.privacy_mode_manager.is_privacy_mode_active',return_value=False), patch('agent.awareness.email_provider.email_provider.check_inbox',return_value={'status':'OK','source':'chrome_session','verified':True,'unread_count':0}):
        result=process_user_command('Check my Gmail')
    assert not result['success'] and not result['verified']
    assert result['status']=='PROVIDER_UNAVAILABLE'


def test_legacy_discord_does_not_claim_completion_without_transport():
    from actions.discord import discord
    with patch('actions.browser_automation.ensure_cdp_chrome',return_value={'success':False,'message':'Fixture transport unavailable'}):
        for action in ['send_dm','join_vc','leave_vc','call']:
            result=discord(action=action,target='Priya',message='Fixture message',confirm_call=True)
            assert not result['success'] and not result['verified']
            assert result['action'] == action


def test_discord_safety_checks_run_before_browser_launch():
    from actions.discord import discord
    with patch('actions.browser_automation.ensure_cdp_chrome') as launch:
        ambiguous=discord(action='send_dm',target='Rahul',message='Fixture message')
        ambiguous_call=discord(action='call',target='Rahul',confirm_call=True)
        unconfirmed=discord(action='call',target='Rahul Sharma',confirm_call=False)
        assert ambiguous['requires_clarification'] and not ambiguous['success']
        assert ambiguous_call['requires_clarification'] and not ambiguous_call['success']
        assert unconfirmed['requires_confirmation'] and not unconfirmed['success']
        launch.assert_not_called()


def test_legacy_discord_empty_confirmed_call_is_rejected():
    from actions.discord import discord
    result=discord(action='call',target='',confirm_call=True)
    assert not result['success'] and not result['verified']
