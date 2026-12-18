"""Grouped capability contracts using synthetic transports only."""
from unittest.mock import Mock, patch
import pytest

@pytest.mark.parametrize("metric", "cpu_info memory_info gpu_info battery_info disk_info network_info process_info installed_apps_info active_windows_info audio_devices_info filesystem_info capability_info".split())
def test_metric(metric):
    from actions.system_telemetry import system_info_tool
    with patch("actions.system_telemetry.execute_system_telemetry", return_value={"metric":metric}) as probe:
        assert system_info_tool({"metric":metric})=={"metric":metric}
        assert probe.call_count==1 and probe.call_args.args==(metric,)


@pytest.mark.parametrize("alias,action,handler,forwarded", [
    ("computer_settings","volume","computer_settings","volume"),
    ("computer_control","scroll","computer_control","scroll"),
    ("desktop_control","desktop_list","desktop","list"),
    ("windows_startup","startup_status","windows_startup","status")])
def test_windows(alias,action,handler,forwarded):
    from actions.windows_system_controller import windows_system_controller
    with patch(f"actions.{handler}.{alias}",return_value={"marker":42}) as probe:
        assert windows_system_controller({"action":action})["marker"]==42
        assert probe.call_count==1
        assert (probe.call_args.args[0] if probe.call_args.args else probe.call_args.kwargs)["action"]==forwarded


@pytest.mark.parametrize("action", "open search_contact open_chat send_message reply voice_call video_call read_messages".split())
def test_wa(action):
    from actions.whatsapp import whatsapp
    from actions import windows_whatsapp_desktop_executor as adapter
    fake=Mock()
    fake.focus_installed_whatsapp_desktop.return_value=(True,"focus")
    with patch.object(adapter,"windows_whatsapp_desktop_executor",fake), \
         patch.object(adapter,"set_whatsapp_user_action_requested"), \
         patch("actions.whatsapp_desktop_dom.desktop_action",return_value={"marker":42}) as chat, \
         patch("actions.whatsapp_automation.resolve_contact",return_value={"success":True,"contact":{"name":"Fixture"}}) as lookup:
        result=whatsapp(action=action,contact="Fixture",message="Sample")
        if action=="open":
            fake.focus_installed_whatsapp_desktop.assert_called_once()
            assert result["web_fallback"] is False
        elif action=="search_contact":
            lookup.assert_called_once_with("Fixture")
            assert result["contact"]["name"]=="Fixture"
        elif action in ("read_messages","open_chat"):
            assert chat.call_args.args==("read" if action=="read_messages" else "open_chat","Fixture")
            assert result["marker"]==42
        else:
            assert result["requires_confirmation"] and not fake.mock_calls
            whatsapp(action=action,contact="Fixture",message="Sample",force_send=True,confirm_call=True)
            assert len(fake.method_calls)==1
            if action in ("reply","send_message"):
                fake.execute_send_message.assert_called_once_with(recipient="Fixture",message="Sample")
            else:
                getattr(fake,"execute_"+action).assert_called_once_with(recipient="Fixture")


@pytest.mark.parametrize("action,method,args",[
    ("connect_voice","join_voice",("General",)),("disconnect_voice","disconnect_voice",()),
    ("mute","mute",(True,)),("unmute","mute",(False,))])
def test_discord(action,method,args):
    from actions.discord import discord
    with patch("actions.discord_automation.discord_provider") as provider:
        getattr(provider,method).return_value={"success":False,"status":"UNKNOWN"}
        assert discord(action=action)["status"]=="UNKNOWN"
        getattr(provider,method).assert_called_once_with(*args)


def test_service_discovery():
    from actions.mobile_pc_gateway import unified_connection_status_tool
    with patch("actions.mobile_pc_gateway.get_unified_connection_status",return_value={}), \
         patch("actions.service_discovery.discover_communication_services",return_value={"services":["fixture"]}):
        assert unified_connection_status_tool()["details"]["services"]==["fixture"]


def test_send_message():
    from actions.social_chat import social_chat
    with patch("actions.whatsapp.whatsapp",return_value={"success":False}) as send:
        assert not social_chat({"platform":"whatsapp","action":"send","message":"demo","recipient":"Fixture"})["success"]
        send.assert_called_once_with(action="send_message",contact="Fixture",message="demo",force_send=False)


def test_social_action():
    from actions.social_chat import social_chat
    with patch("actions.social_actions.execute_social_action",return_value={"success":False}) as action:
        assert not social_chat({"platform":"instagram","action":"like","target":"fixture"})["success"]
        action.assert_called_once_with("instagram","like",target="fixture",content="")


def test_macro_executor():
    from agent.workflow_engine import workflow_engine
    with patch("agent.workflow_engine.get_workflow_engine") as factory:
        factory.return_value.run_workflow.return_value={"status":"CANCELLED"}
        assert workflow_engine({"action":"run","name":"fixture"})["status"]=="CANCELLED"
        assert factory.return_value.run_workflow.call_args.args==("fixture",)

