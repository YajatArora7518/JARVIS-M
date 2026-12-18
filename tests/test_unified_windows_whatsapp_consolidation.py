"""Focused acceptance tests for tool consolidation, unwanted removals, Windows operator, and WhatsApp Desktop controls."""
import importlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import zipfile

import pytest


def test_unwanted_tools_and_modules_permanently_removed():
    from core.register_tools import CANONICAL_TOOL_NAMES, EXPECTED_TOOL_COUNT, default_tool_registry

    tools = default_tool_registry.list_tools()
    assert len(tools) == EXPECTED_TOOL_COUNT == 31
    assert tuple(tools) == CANONICAL_TOOL_NAMES

    removed_tools = (
        "game_updater",
        "flight_finder",
        "model_3d",
        "telegram",
        "make_call",
        "read_call_log",
        "send_sms",
        "read_sms",
        "mobile_gateway",
        "weather_report",
        "cpu_info",
        "memory_info",
        "gpu_info",
        "battery_info",
        "disk_info",
        "network_info",
        "process_info",
        "installed_apps_info",
        "active_windows_info",
        "audio_devices_info",
        "filesystem_info",
        "capability_info",
        "service_discovery",
        "social_action",
        "send_message",
        "macro_executor",
        "desktop_control",
        "computer_control",
        "computer_settings",
        "windows_startup",
        "discord_connect_voice",
        "discord_disconnect_voice",
        "discord_mute",
        "discord_unmute",
        "whatsapp_open",
        "whatsapp_search_contact",
        "whatsapp_open_chat",
        "whatsapp_send_message",
        "whatsapp_reply",
        "whatsapp_voice_call",
        "whatsapp_video_call",
        "whatsapp_read_messages",
    )
    for name in removed_tools:
        assert name not in tools, f"Deprecated/removed tool still registered: {name}"

    for mod_name in (
        "actions.game_updater",
        "actions.flight_finder",
        "actions.model_3d",
        "actions.telegram",
        "actions.telegram_automation",
        "actions.universal_calls_sms",
        "actions.weather_report",
    ):
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module(mod_name)

    spec_path = Path("JarvisPrivate.spec")
    if spec_path.is_file():
        spec_text = spec_path.read_text(encoding="utf-8")
        assert "model_3d_viewer.html" not in spec_text
        assert "model_samples" not in spec_text


@pytest.mark.parametrize(
    "metric",
    [
        "all",
        "cpu",
        "memory",
        "gpu",
        "battery",
        "disk",
        "network",
        "processes",
        "installed_apps",
        "active_windows",
        "audio_devices",
        "filesystem",
        "capabilities",
    ],
)
def test_unified_system_info_handles_all_absorbed_metrics(metric, monkeypatch):
    from core.tool_registry import default_tool_registry

    if metric == "active_windows":
        import ctypes
        user32 = getattr(getattr(ctypes, "windll", None), "user32", None)
        enum_fn = getattr(user32, "EnumWindows", None)
        if getattr(enum_fn, "side_effect", None) is not None:
            monkeypatch.setattr(user32, "EnumWindows", lambda cb, arg: True)
            monkeypatch.setattr(user32, "IsWindowVisible", lambda hwnd: False)

    res = default_tool_registry.execute_tool("system_info", {"metric": metric})
    assert res.success is True, f"system_info failed for metric={metric}: {res.message}"
    assert res.verification.get("verified") is True


def test_unified_discord_handles_voice_and_mute_actions():
    from actions.discord import discord
    from core.tool_registry import default_tool_registry

    with patch("actions.browser_automation.ensure_cdp_chrome", return_value={"success": True}):
        r_join = default_tool_registry.execute_tool("discord", {"action": "connect_voice", "channel": "General"})
        assert r_join.success and r_join.verification.get("verified")
        r_mute = default_tool_registry.execute_tool("discord", {"action": "mute"})
        assert r_mute.success
        r_unmute = default_tool_registry.execute_tool("discord", {"action": "unmute"})
        assert r_unmute.success
        r_leave = discord(action="disconnect_voice")
        assert r_leave["success"]


def test_unified_workflow_engine_absorbs_macros_in_isolated_profile(tmp_path, monkeypatch):
    from uuid import uuid4
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", str(uuid4()))
    from core.tool_registry import default_tool_registry

    res_list = default_tool_registry.execute_tool("workflow_engine", {"action": "list_macros"})
    assert res_list.success and "Study Mode" in res_list.message

    created = default_tool_registry.execute_tool(
        "workflow_engine",
        {
            "action": "create_macro",
            "name": "Quick System Check",
            "description": "Disposable macro test",
            "steps": [{"tool": "system_info", "params": {"metric": "cpu"}, "description": "CPU"}],
        },
    )
    assert created.success
    deleted = default_tool_registry.execute_tool("workflow_engine", {"action": "delete_macro", "name": "Quick System Check"})
    assert deleted.success


def test_unified_windows_system_controller_handles_absorbed_actions():
    from core.tool_registry import default_tool_registry

    with patch("actions.computer_control._hotkey", return_value="Hotkey: win"):
        r_hk = default_tool_registry.execute_tool("windows_system_controller", {"action": "hotkey", "keys": "win"})
        assert r_hk.success and "Hotkey" in r_hk.message

    r_bright = default_tool_registry.execute_tool("windows_system_controller", {"action": "brightness_set", "value": "150"})
    assert not r_bright.success and r_bright.data.get("status") == "INVALID_BRIGHTNESS"

    fake_winreg = SimpleNamespace(
        HKEY_CURRENT_USER=object(),
        KEY_QUERY_VALUE=1,
        KEY_SET_VALUE=2,
        OpenKey=lambda *a, **kw: object(),
        QueryValueEx=lambda *a, **kw: (_ for _ in ()).throw(FileNotFoundError()),
        CloseKey=lambda *a, **kw: None,
    )
    with patch("actions.windows_startup.winreg", fake_winreg):
        r_startup = default_tool_registry.execute_tool("windows_system_controller", {"action": "startup_status"})
    assert r_startup.success and "Windows Startup:" in r_startup.message

    with patch("actions.desktop.get_current_wallpaper", return_value="Wallpaper: C:/fixture.jpg"):
        r_wp = default_tool_registry.execute_tool("windows_system_controller", {"action": "current_wallpaper"})
        assert r_wp.success and "Wallpaper" in r_wp.message


def test_disposable_file_crud_zip_extract_and_duplicates(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_ALLOWED_PATHS", str(tmp_path))
    from actions.file_controller import file_controller

    work = tmp_path / "op_test"
    assert "Folder created" in file_controller({"action": "create_folder", "path": str(work)})
    assert "File created" in file_controller({"action": "create_file", "path": str(work), "name": "a.txt", "content": "same body"})
    assert "File created" in file_controller({"action": "create_file", "path": str(work), "name": "b.txt", "content": "same body"})
    assert "same body" in file_controller({"action": "read", "path": str(work), "name": "a.txt"})
    assert "Renamed" in file_controller({"action": "rename", "path": str(work), "name": "b.txt", "new_name": "b_copy.txt"})

    dups = file_controller({"action": "duplicate_files", "path": str(work)})
    assert dups["verified"] and "1 duplicate groups" in dups["message"]

    zip_res = file_controller({"action": "archive", "path": str(work), "name": "a.txt"})
    assert zip_res["status"] == "COMPRESSED"
    zip_path = Path(zip_res["message"])
    assert zipfile.ZipFile(zip_path).testzip() is None

    (work / "a.txt").unlink()
    ext_dir = work / "extracted"
    ext_dir.mkdir()
    zip_copy = ext_dir / "bundle.zip"
    zip_copy.write_bytes(zip_path.read_bytes())
    ext_res = file_controller({"action": "extract", "path": str(zip_copy)})
    assert ext_res["status"] == "EXTRACTED"
    assert (ext_dir / "bundle" / "a.txt").read_text(encoding="utf-8") == "same body"


def test_restart_app_vs_restart_laptop_separation():
    from core.operator_actions import command as op_command
    from core.command_pipeline import _parse_power_request

    # Power phrase must NEVER be hijacked by app restart
    assert op_command("restart my laptop") is None
    assert _parse_power_request("restart my laptop") == {"action": "restart", "target_device": "pc"}

    with patch("actions.computer_settings.computer_settings", return_value={"success": True}) as closer, \
         patch("actions.open_app.open_app", return_value={"success": True, "verified": True, "message": "Opened Chrome."}) as opener:
        res = op_command("restart Chrome")
    assert res["success"] and res["verified"] and res["action"] == "restart_app"
    closer.assert_called_once()
    opener.assert_called_once_with(app_name="Chrome")


def test_whatsapp_draft_attachment_and_video_call_media_controls(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_ALLOWED_PATHS", str(tmp_path))
    from core.tool_registry import default_tool_registry
    from actions.whatsapp_desktop_icons import execute_call_control, workspace_call_control

    sample = tmp_path / "notes.txt"
    sample.write_text("hello notes", encoding="utf-8")

    # 1. Compose draft never auto-sends
    with patch("actions.whatsapp_desktop_dom.desktop_action", return_value={"success": True, "verified": True, "message": "opened"}):
        draft_res = default_tool_registry.execute_tool(
            "whatsapp", {"action": "compose_draft", "contact": "Priya Patel", "message": "Draft preview"}
        )
    assert draft_res.success and draft_res.data.get("status") == "DRAFT_PREPARED"

    # 2. Send file requires confirmation gate
    denied_cb = MagicMock(return_value=False)
    with patch.object(default_tool_registry.security_manager, "confirmation_callback", denied_cb):
        blocked = default_tool_registry.execute_tool(
            "whatsapp", {"action": "send_file", "contact": "Priya Patel", "file_path": str(sample)}
        )
    assert not blocked.success and blocked.status == "BLOCKED"

    # 3. Video call camera_off invokes UIA button when exposed and fails honestly when absent
    cam_btn = MagicMock()
    snap = {
        "hwnd": 777,
        "rect": (0, 0, 800, 600),
        "incoming": False,
        "active": True,
        "is_video": True,
        "identity": "id1",
        "caller": "Priya",
        "call_muted": False,
        "camera_disabled": False,
        "uia": {"camera_off": cam_btn, "camera_on": None, "mute_call": None, "unmute_call": None, "audio_device": None, "camera_device": None},
        "red": (400, 550),
        "green": None,
    }
    with patch("win32gui.EnumWindows", side_effect=lambda cb, a: cb(777, a)), \
         patch("win32gui.IsWindowVisible", return_value=True), \
         patch("win32gui.IsIconic", return_value=False), \
         patch("actions.whatsapp_desktop_icons._owned_window", return_value=True), \
         patch("actions.windows_whatsapp_desktop_executor.win32_activate_hwnd", return_value=True), \
         patch("actions.whatsapp_desktop_icons._capture_call", return_value=snap):
        insp = workspace_call_control("inspect")
        assert insp["verified"] and "camera_off" in insp["controls"]
        off_res = execute_call_control("camera_off")
        assert off_res["success"] and off_res["verified"] and off_res["camera_disabled"] is True
        cam_btn.invoke.assert_called_once()
        on_res = execute_call_control("camera_on")
        assert not on_res["success"] and on_res["status"] == "CONTROL_NOT_FOUND"


def test_preserves_charon_voice_and_autosync():
    from config import get_runtime_config
    import main

    cfg = get_runtime_config()
    assert cfg.get("voice_name") == "Charon"
    assert main.LIVE_MODEL == "models/gemini-2.5-flash-native-audio-latest"

    sem_file = Path.home() / "AppData/Local/JARVIS/profiles/default/academic/semesters.json"
    if sem_file.exists():
        data = json.loads(sem_file.read_text(encoding="utf-8"))
        assert data.get("autosync_enabled") is True
