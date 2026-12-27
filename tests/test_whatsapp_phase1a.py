"""Synthetic Phase 1A regressions. No live messages or calls are made."""
import json
from unittest.mock import patch,Mock
import pytest


@pytest.mark.parametrize('command,contact',[
    ('Jarvis, Utsav ko WhatsApp call laga.','Utsav'),
    ('Jarvis, Vedant ko video call kar.','Vedant'),
    ('Call Utsav Chem on WhatsApp','Utsav Chem'),
    ('Utsav Chem ko message bhej','Utsav Chem'),
    ('उत्सव को व्हाट्सएप कॉल लगाओ','उत्सव'),
])
def test_recipient_extraction(command,contact):
    from actions.whatsapp_automation import parse_whatsapp_command
    assert parse_whatsapp_command(command)['contact']==contact


@pytest.fixture
def directory(tmp_path,monkeypatch):
    import actions.contact_directory as directory
    monkeypatch.setattr(directory,'DIRECTORY',tmp_path/'contacts.json')
    directory.import_contacts([{'id':'a','name':'Utsav Camp','phones':['+19995550101']},
                              {'id':'b','name':'Utsav Chem','phones':['+19995550102']}],'fixture')
    return directory


def test_prefix_and_fuzzy_names_require_selection(directory):
    for name in ['Utsav','Utsav Chemm']:
        result=directory.resolve_saved_contact(name)
        assert result['status']=='AMBIGUOUS_CONTACT' and result['requires_clarification']
    assert directory.resolve_saved_contact(' UTSAV   Chem ')['contact']=='Utsav Chem'


def test_duplicate_phone_identities_never_auto_resolve(directory):
    directory.import_contacts([{'id':'c','name':'Utsav Chem','phones':['+19995550103']}],'another')
    assert directory.resolve_saved_contact('Utsav Chem')['status']=='AMBIGUOUS_CONTACT'


@pytest.mark.parametrize('question',['Jarvis, WhatsApp call laga sakta hai kya?','Can you call Utsav on WhatsApp?'])
def test_capability_questions_do_not_execute(question):
    from core.command_pipeline import _whatsapp_call_request,reset_conversation_context
    reset_conversation_context()
    with patch('core.command_pipeline.default_tool_registry.execute_tool') as execute:
        result=_whatsapp_call_request(question)
    assert result['status']=='CAPABILITY_INFORMATION'
    execute.assert_not_called()


def test_own_phone_is_not_an_outgoing_contact():
    from core.command_pipeline import _whatsapp_call_request
    with patch('core.command_pipeline.default_tool_registry.execute_tool') as execute:
        assert _whatsapp_call_request('Jarvis, mere phone par call kar.')['status']=='SELF_CALL_NOT_CONFIGURED'
    execute.assert_not_called()


def test_ambiguous_followup_preserves_contact_and_security_gate(directory):
    from core.command_pipeline import _whatsapp_call_request,reset_conversation_context
    from core.tool_registry import ToolResult
    reset_conversation_context()
    first=_whatsapp_call_request('Call Utsav')
    assert first['requires_clarification'] and set(first['matches'])=={'Utsav Camp','Utsav Chem'}
    confirm_prompt=_whatsapp_call_request('Utsav Chem')
    assert confirm_prompt['status']=='CONFIRMATION_REQUIRED' and confirm_prompt['message']=='Call Utsav Chem? Yes/No'
    with patch('core.command_pipeline.default_tool_registry.execute_tool',return_value=ToolResult(False,'whatsapp_voice_call','Denied',status='BLOCKED')) as execute:
        result=_whatsapp_call_request('Yes')
    execute.assert_called_once_with('whatsapp', {'action': 'voice_call', 'contact': 'Utsav Chem', 'confirm_call': True})
    assert not result['success'] and result['status']=='BLOCKED'


def test_missing_contact_and_cancel_do_not_execute():
    from core.command_pipeline import _whatsapp_call_request,reset_conversation_context
    reset_conversation_context()
    with patch('core.command_pipeline.default_tool_registry.execute_tool') as execute:
        assert _whatsapp_call_request('WhatsApp call laga')['status']=='CONTACT_REQUIRED'
        assert _whatsapp_call_request('cancel')['status']=='CANCELLED'
    execute.assert_not_called()


def test_missing_message_is_not_sent_as_the_word_message():
    from core.command_pipeline import _resolve_social_follow_up,_collect_send_details,reset_conversation_context
    reset_conversation_context()
    command,error=_resolve_social_follow_up('Utsav Chem ko message bhej')
    assert not error and command['recipient']=='Utsav Chem' and command['message_text']==''
    command,error=_collect_send_details('Utsav Chem ko message bhej',command)
    assert error['requires_clarification']


def test_registry_parses_query_before_required_validation():
    from core.register_tools import initialize_all_tools
    from core.tool_registry import default_tool_registry
    initialize_all_tools()
    with patch.object(default_tool_registry.security_manager,'validate_and_authorize',return_value=(False,'Denied')) as authorize:
        result=default_tool_registry.execute_tool('whatsapp',{'query':'Utsav Chem ko WhatsApp call laga'})
    assert result.status=='BLOCKED'
    assert authorize.call_args.args[1]['contact']=='Utsav Chem'


def test_registry_missing_contact_keeps_required_schema():
    from core.register_tools import initialize_all_tools
    from core.tool_registry import default_tool_registry
    initialize_all_tools()
    assert default_tool_registry.get_tool('whatsapp') is not None
    result=default_tool_registry.execute_tool('whatsapp',{'action':'voice_call'})
    assert result.status=='CONTACT_REQUIRED' and not result.success


def test_low_level_message_confirmation_is_respected():
    from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor as executor
    with patch('actions.whatsapp_desktop_dom.desktop_action') as action:
        result=executor.execute_send_message('Utsav Chem','Synthetic message',force_send=False)
    assert result['requires_confirmation'];action.assert_not_called()


def test_failed_call_never_becomes_connected():
    from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor as executor,call_state_machine
    with patch('actions.whatsapp_desktop_dom.desktop_action',return_value={'success':False,'verified':False,'status':'CALL_CONTROL_UNAVAILABLE'}):
        result=executor.execute_voice_call('Synthetic Contact')
    assert result['call_state']['phase']=='UNSUPPORTED'
    assert not result['call_state']['peer_connected']


def test_cancelled_call_does_not_reach_transport():
    from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor as executor
    with patch('core.execution_control.execution_cancelled',return_value=True),patch('actions.whatsapp_desktop_dom.desktop_action') as action:
        result=executor.execute_voice_call('Synthetic Contact')
    assert result['status']=='CANCELLED';action.assert_not_called()


def test_icon_template_supports_light_and_dark_without_guessing():
    import cv2,numpy as np
    from PIL import Image
    from pathlib import Path
    from types import SimpleNamespace
    from actions.whatsapp_desktop_icons import find_voice_icon
    template=cv2.imread(str(Path(__file__).resolve().parents[1]/'assets/whatsapp_voice_call.png'),cv2.IMREAD_GRAYSCALE)
    for light in (False,True):
        frame=np.full((200,900),240 if light else 20,dtype=np.uint8)
        glyph=255-template if light else template
        frame[60:60+glyph.shape[0],700:700+glyph.shape[1]]=glyph
        state=SimpleNamespace(image=Image.fromarray(frame).convert('RGB'),chat_left=300)
        match=find_voice_icon(state)
        assert match and abs(match['x']-(700+glyph.shape[1]/2))<3
        frame[60:60+glyph.shape[0],800:800+glyph.shape[1]]=glyph
        state.image=Image.fromarray(frame).convert('RGB')
        assert find_voice_icon(state) is None


def test_web_fallback_requires_authenticated_session():
    from actions.whatsapp_desktop_dom import browser_call_fallback
    with patch('actions.browser_automation.browser_automation_engine.check_service_auth_sync',return_value={'authenticated':False}),patch('actions.browser_automation.browser_automation_engine.run') as run:
        result=browser_call_fallback('voice_call','Synthetic Contact')
    assert not result['success'] and not result['verified'];run.assert_not_called()


def test_generic_send_requires_explicit_confirmation():
    from actions.universal_messaging import send_universal_message
    with patch('core.security.default_security_manager.confirmation_callback',None),patch('actions.windows_whatsapp_desktop_executor.send_windows_whatsapp_desktop_message') as send:
        result=send_universal_message('Unique Fixture Person','Private synthetic payload',platform='whatsapp')
    assert not result['success'] and result['requires_confirmation'];send.assert_not_called()


def test_registry_send_gate_includes_exact_recipient_and_payload():
    from core.register_tools import initialize_all_tools
    from core.tool_registry import default_tool_registry
    initialize_all_tools()
    callback=Mock(return_value=False)
    with patch.object(default_tool_registry.security_manager,'confirmation_callback',callback),patch('actions.windows_whatsapp_desktop_executor.windows_whatsapp_desktop_executor.execute_send_message') as send:
        result=default_tool_registry.execute_tool('whatsapp',{'action':'send_message','contact':'Unique Fixture','message':'Exact synthetic body','force_send':True})
    assert not result.success
    assert 'Unique Fixture' in callback.call_args.args[0] and 'Exact synthetic body' in callback.call_args.args[0]
    send.assert_not_called()


def test_uncertain_native_call_is_never_retried_on_web():
    from actions.whatsapp_desktop_dom import desktop_action
    with patch('actions.whatsapp_desktop_dom.desktop_connection_ready',return_value=False),patch('actions.whatsapp_desktop_accessibility.execute_accessible_call',return_value={'success':False,'verified':False,'status':'CALL_UNVERIFIED'}),patch('actions.whatsapp_desktop_dom.browser_call_fallback') as fallback:
        result=desktop_action('voice_call','Fixture Person')
    assert result['status']=='CALL_UNVERIFIED';fallback.assert_not_called()


def test_uia_name_handles_none_and_broken_window_text():
    from actions.whatsapp_desktop_accessibility import _name
    unnamed = Mock()
    unnamed.window_text.return_value = None
    assert _name(unnamed) == ''
    assert _name(None) == ''
    broken = Mock()
    broken.window_text.side_effect = RuntimeError('COM disconnected')
    assert _name(broken) == ''
    labeled = Mock()
    labeled.window_text.return_value = 'Voice call (Ctrl+Shift+C)'
    assert _name(labeled) == 'voice call'


def test_uia_invoke_interface_guards_none_and_invalid_control():
    from actions.whatsapp_desktop_accessibility import _invoke_interface
    assert _invoke_interface(None) is None
    assert _invoke_interface('not-a-com-pointer') is None
