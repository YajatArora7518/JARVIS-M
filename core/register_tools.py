# core/register_tools.py
# Registers all canonical JARVIS tools into the central ToolRegistry with lazy module proxies.

import importlib
import logging
import threading
from typing import Dict, Any, Callable

from core.tool_invocation import invoke_tool
from core.tool_registry import Tool, default_tool_registry
from core.security import RiskLevel

logger = logging.getLogger("JARVIS.RegisterTools")

CANONICAL_TOOL_NAMES = (
    "open_app",
    "windows_system_controller",
    "windows_service_control",
    "file_controller",
    "file_processor",
    "study_document",
    "create_script",
    "run_script",
    "system_info",
    "mic_control",
    "camera_control",
    "visual_agent",
    "web_search",
    "fetch_webpage",
    "browser_control",
    "chrome_profile",
    "youtube_video",
    "whatsapp",
    "discord",
    "social_chat",
    "contact_directory",
    "read_notifications",
    "unified_connection_status",
    "assistant_access",
    "code_helper",
    "dev_agent",
    "reminder",
    "college_mode",
    "workflow_engine",
    "notes_manager",
    "personal_profile",
)
EXPECTED_TOOL_COUNT = len(CANONICAL_TOOL_NAMES)
LIFECYCLE_TOOL_NAMES = ("shutdown_jarvis",)

_LOADED_FUNCS: Dict[str, Callable] = {}
_INIT_TOOLS_LOCK = threading.RLock()


def _lazy_tool(module_path: str, func_name: str) -> Callable[..., Any]:
    """Return a lazy proxy that imports the target module on first invocation and respects test patches."""
    def _proxy(*args, **kwargs):
        key = f"{module_path}:{func_name}"
        fn = None
        try:
            mod = importlib.import_module(module_path)
            fn = getattr(mod, func_name, None)
        except Exception:
            if key in _LOADED_FUNCS:
                fn = _LOADED_FUNCS[key]
            else:
                raise
        if fn is None:
            fn = _LOADED_FUNCS.get(key)
        if fn is None:
            fn = getattr(importlib.import_module(module_path), func_name)
        _LOADED_FUNCS[key] = fn

        if not args and "parameters" in kwargs:
            return invoke_tool(fn, kwargs.pop("parameters"), **kwargs)
        if len(args) == 1 and isinstance(args[0], dict):
            return invoke_tool(fn, args[0], **kwargs)
        return fn(*args, **kwargs)

    _proxy.__name__ = func_name
    _proxy.__doc__ = f"Lazy proxy for {module_path}.{func_name}"
    return _proxy


def initialize_all_tools() -> None:
    """Register all canonical tools in default_tool_registry."""
    with _INIT_TOOLS_LOCK:
        if len(default_tool_registry._tools) >= EXPECTED_TOOL_COUNT:
            return
        _register_all_tools_unlocked()


def _register_all_tools_unlocked() -> None:
    # 1. Application Launcher
    default_tool_registry.register(Tool(
        name="open_app",
        description=(
            "Opens any Windows application, web app, email client, or platform "
            "(WhatsApp, Gmail, Instagram, Discord, YouTube, Spotify, Chrome, VS Code, Explorer, Settings)."
        ),
        parameters={
            "type": "OBJECT",
            "properties": {"app_name": {"type": "STRING", "description": "Application or web service name"}},
            "required": ["app_name"],
        },
        execute_func=_lazy_tool("actions.open_app", "open_app"),
        risk_level=RiskLevel.MEDIUM,
    ))

    # 2. Unified Windows System, Desktop, Settings, Input & Startup Controller
    default_tool_registry.register(Tool(
        name="windows_system_controller",
        description=(
            "Unified Windows system controller: volume, brightness, close/focus/minimize/maximize/restore/switch "
            "windows, keyboard/mouse input, hotkeys, clipboard, screenshots, dark mode, Wi-Fi, lock/sleep/restart/shutdown, "
            "desktop wallpaper/clean/organize, startup entry management, processes, Explorer, and WinGet package install/uninstall."
        ),
        parameters={
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "Action name (volume_set, brightness_set, close_app, minimize_window, screenshot, wallpaper, startup_status, etc.)"},
                "capability": {"type": "STRING", "description": "Optional explicit capability key"},
                "description": {"type": "STRING", "description": "Natural-language action description"},
                "value": {"type": "STRING", "description": "Action value or target"},
                "target": {"type": "STRING", "description": "Target window or application"},
                "args": {"type": "OBJECT", "description": "Structured arguments for capability"},
            },
            "required": [],
        },
        execute_func=_lazy_tool("actions.windows_system_controller", "windows_system_controller"),
        risk_level=RiskLevel.MEDIUM,
    ))

    # 3. Windows Service Control (Elevated Boundary)
    def _exec_windows_service_control(params=None):
        p = params or {}
        act = str(p.get("action", "list")).lower().strip()
        sname = p.get("service_name") or p.get("name", "")
        elevated = bool(p.get("elevated", False))
        from actions.windows_services import list_services, get_service_status, start_service, stop_service, restart_service

        if act in ["status", "get_service_status"]:
            return get_service_status(sname)
        if act in ["start", "start_service"]:
            return start_service(sname, elevated=elevated)
        if act in ["stop", "stop_service"]:
            return stop_service(sname, elevated=elevated)
        if act in ["restart", "restart_service"]:
            return restart_service(sname, elevated=elevated)
        return list_services(filter_name=sname)

    default_tool_registry.register(Tool(
        name="windows_service_control",
        description="Inspects, starts, stops, or restarts Windows system services with confirmation and elevation checks.",
        parameters={
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING"},
                "service_name": {"type": "STRING"},
                "elevated": {"type": "BOOLEAN"},
            },
            "required": ["action"],
        },
        execute_func=_exec_windows_service_control,
        risk_level=RiskLevel.HIGH,
    ))

    # 4. File Controller (CRUD + ZIP/Extract + Recycle Bin/Restore + Duplicates + Disk Usage)
    default_tool_registry.register(Tool(
        name="file_controller",
        description=(
            "Manages authorized files and folders: list, create_file, create_folder, read, write, move, copy, "
            "rename, delete (Recycle Bin), restore, find, largest, disk_usage, organize_desktop, info, archive (ZIP), extract, duplicate_files."
        ),
        parameters={
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING"},
                "path": {"type": "STRING"},
                "name": {"type": "STRING"},
                "destination": {"type": "STRING"},
                "new_name": {"type": "STRING"},
                "content": {"type": "STRING"},
                "query": {"type": "STRING"},
            },
            "required": ["action"],
        },
        execute_func=_lazy_tool("actions.file_controller", "file_controller"),
        risk_level=RiskLevel.MEDIUM,
    ))

    # 5. File Processor
    default_tool_registry.register(Tool(
        name="file_processor",
        description="Processes dropped/uploaded files (PDFs, images, CSVs, documents, code, audio).",
        parameters={
            "type": "OBJECT",
            "properties": {"file_path": {"type": "STRING"}, "action": {"type": "STRING"}},
            "required": [],
        },
        execute_func=_lazy_tool("actions.file_processor", "file_processor"),
        risk_level=RiskLevel.LOW,
    ))

    # 6. Study Document
    default_tool_registry.register(Tool(
        name="study_document",
        description="Read attached PDF/PPTX topics with page/slide evidence; explain, plan, find study resources.",
        parameters={"type": "OBJECT", "properties": {"file_path": {"type": "STRING"}, "query": {"type": "STRING"}, "action": {"type": "STRING"}}, "required": []},
        execute_func=_lazy_tool("core.study_documents", "study_document"),
        risk_level=RiskLevel.LOW,
    ))

    # 7. Script Creation
    def _create_script_wrapper(params=None):
        p = params or {}
        from actions.script_executor import create_script as _create_script_fn
        return _create_script_fn(
            p.get("content", ""),
            p.get("script_type", "bat"),
            filename=p.get("filename"),
            target_dir=p.get("directory"),
        )

    default_tool_registry.register(Tool(
        name="create_script",
        description="Creates a .bat, .cmd, .ps1, .py, .js, .exe, or .msi script file in the JARVIS workspace or user specified directory.",
        parameters={
            "type": "OBJECT",
            "properties": {
                "content": {"type": "STRING"},
                "script_type": {"type": "STRING"},
                "filename": {"type": "STRING"},
                "directory": {"type": "STRING"},
            },
            "required": ["content", "script_type"],
        },
        execute_func=_create_script_wrapper,
        risk_level=RiskLevel.MEDIUM,
    ))

    # 8. Script Execution
    def _run_script_wrapper(params=None):
        p = params or {}
        from actions.script_executor import run_script as _run_script_fn
        return _run_script_fn(
            p.get("file_path", ""),
            args=p.get("args", ""),
            timeout=int(p.get("timeout", 30)),
            elevated=bool(p.get("elevated", False)),
        )

    default_tool_registry.register(Tool(
        name="run_script",
        description="Executes a .bat, .cmd, .ps1, .py, or .js script inside bounded execution policy.",
        parameters={
            "type": "OBJECT",
            "properties": {
                "file_path": {"type": "STRING"},
                "args": {"type": "STRING"},
                "timeout": {"type": "INTEGER"},
                "elevated": {"type": "BOOLEAN"},
            },
            "required": ["file_path"],
        },
        execute_func=_run_script_wrapper,
        risk_level=RiskLevel.MEDIUM,
    ))

    # 9. Unified System Telemetry & Capabilities (13 -> 1)
    default_tool_registry.register(Tool(
        name="system_info",
        description=(
            "Unified hardware, OS, process, audio, filesystem, and runtime capability inspector. "
            "Metrics: all, cpu, memory, gpu, battery, disk, network, processes, installed_apps, "
            "active_windows, audio_devices, filesystem, capabilities."
        ),
        parameters={
            "type": "OBJECT",
            "properties": {
                "metric": {"type": "STRING", "description": "all | cpu | memory | gpu | battery | disk | network | processes | installed_apps | active_windows | audio_devices | filesystem | capabilities"},
                "action": {"type": "STRING"},
                "query": {"type": "STRING"},
                "app_name": {"type": "STRING"},
                "folder": {"type": "STRING"},
                "include_capabilities": {"type": "BOOLEAN"},
            },
            "required": [],
        },
        execute_func=_lazy_tool("actions.system_telemetry", "system_info_tool"),
        risk_level=RiskLevel.LOW,
    ))

    # 10. Microphone Controller
    def _exec_mic_control(parameters=None, **kw):
        p = parameters if isinstance(parameters, dict) else kw
        q = (p or {}).get("query", "")
        from actions.mic_control import handle_mic_command
        return handle_mic_command(q or "")

    default_tool_registry.register(Tool(
        name="mic_control",
        description="Controls microphone states across JARVIS voice input and Windows master microphone.",
        parameters={"type": "OBJECT", "properties": {"query": {"type": "STRING"}}, "required": []},
        execute_func=_exec_mic_control,
        risk_level=RiskLevel.MEDIUM,
    ))

    # 11. Camera Controller
    default_tool_registry.register(Tool(
        name="camera_control",
        description="Checks camera hardware, controls on-demand access, and returns real webcam observations.",
        parameters={
            "type": "OBJECT",
            "properties": {"action": {"type": "STRING", "description": "on | off | status | analyze"}, "query": {"type": "STRING"}},
            "required": [],
        },
        execute_func=_lazy_tool("actions.camera_control", "camera_control"),
        risk_level=RiskLevel.LOW,
    ))

    # 12. Visual Computer Agent
    default_tool_registry.register(Tool(
        name="visual_agent",
        description="Visual Computer Agent for screen vision, UI observation, clicking, typing, and verification.",
        parameters={
            "type": "OBJECT",
            "properties": {
                "instruction": {"type": "STRING"},
                "action": {"type": "STRING"},
                "target": {"type": "STRING"},
                "text": {"type": "STRING"},
            },
            "required": [],
        },
        execute_func=_lazy_tool("actions.visual_agent", "visual_agent"),
        risk_level=RiskLevel.MEDIUM,
    ))

    # 13. Web Search (includes weather, news, stocks, sports, search preferences)
    default_tool_registry.register(Tool(
        name="web_search",
        description=(
            "Performs real live web search for current information, weather, news, stock prices, "
            "sports scores, and search preferences with verified source URLs."
        ),
        parameters={
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Search query string"},
                "num_results": {"type": "INTEGER"},
                "fetch_page": {"type": "BOOLEAN"},
                "browser": {"type": "STRING"},
                "search_engine": {"type": "STRING"},
                "action": {"type": "STRING"},
                "scope": {"type": "STRING"},
                "search_url": {"type": "STRING"},
                "display_name": {"type": "STRING"},
                "enabled": {"type": "BOOLEAN"},
                "browsers": {"type": "ARRAY", "items": {"type": "STRING"}},
                "preferred_provider": {"type": "STRING"},
                "enabled_providers": {"type": "ARRAY", "items": {"type": "STRING"}},
                "fallback": {"type": "BOOLEAN"},
                "result_limit": {"type": "INTEGER"},
            },
            "required": ["query"],
        },
        execute_func=_lazy_tool("actions.web_search", "web_search_tool"),
        risk_level=RiskLevel.LOW,
    ))

    # 14. Fetch Webpage Content
    default_tool_registry.register(Tool(
        name="fetch_webpage",
        description="Downloads and extracts clean readable text content from a specific webpage URL.",
        parameters={
            "type": "OBJECT",
            "properties": {
                "url": {"type": "STRING"},
                "max_chars": {"type": "INTEGER"},
            },
            "required": ["url"],
        },
        execute_func=_lazy_tool("actions.fetch_webpage", "fetch_webpage"),
        risk_level=RiskLevel.LOW,
    ))

    # 15. Browser Control
    default_tool_registry.register(Tool(
        name="browser_control",
        description="Controls the web browser with Playwright.",
        parameters={
            "type": "OBJECT",
            "properties": {"action": {"type": "STRING"}},
            "required": ["action"],
        },
        execute_func=_lazy_tool("actions.browser_control", "browser_control"),
        risk_level=RiskLevel.MEDIUM,
    ))

    # 16. Chrome Profile Controller
    default_tool_registry.register(Tool(
        name="chrome_profile",
        description="Controls Google Chrome profile discovery and configured browser profile launching.",
        parameters={
            "type": "OBJECT",
            "properties": {"action": {"type": "STRING"}, "profile_name": {"type": "STRING"}, "url": {"type": "STRING"}},
            "required": [],
        },
        execute_func=_lazy_tool("actions.chrome_profile", "chrome_profile"),
        risk_level=RiskLevel.MEDIUM,
    ))

    # 17. YouTube Video Control & Summarization
    default_tool_registry.register(Tool(
        name="youtube_video",
        description="Controls YouTube playback, search, summaries, and trending lookups.",
        parameters={
            "type": "OBJECT",
            "properties": {"action": {"type": "STRING"}, "query": {"type": "STRING"}, "url": {"type": "STRING"}},
            "required": [],
        },
        execute_func=_lazy_tool("actions.youtube_video", "youtube_video"),
        risk_level=RiskLevel.LOW,
    ))

    # 18. Unified WhatsApp Desktop Controller (9 -> 1)
    default_tool_registry.register(Tool(
        name="whatsapp",
        description=(
            "Unified WhatsApp Desktop controller: open app, resolve contacts, open chat, read messages, "
            "compose drafts, send messages/files with confirmation, manage scheduled/recurring messages, "
            "voice/video calls, answer/decline/end call, call mute/unmute, camera on/off, audio/camera device checks."
        ),
        parameters={
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING"},
                "contact": {"type": "STRING"},
                "message": {"type": "STRING"},
                "recipient": {"type": "STRING"},
                "receiver": {"type": "STRING"},
                "message_text": {"type": "STRING"},
                "file_path": {"type": "STRING"},
                "query": {"type": "STRING"},
                "call_type": {"type": "STRING"},
                "force_send": {"type": "BOOLEAN"},
                "confirm_call": {"type": "BOOLEAN"},
                "unread_only": {"type": "BOOLEAN"},
                "enabled": {"type": "BOOLEAN"},
                "template": {"type": "STRING"},
                "mode": {"type": "STRING"},
                "job_id": {"type": "STRING"},
            },
            "required": [],
        },
        execute_func=_lazy_tool("actions.whatsapp", "whatsapp"),
        risk_level=RiskLevel.MEDIUM,
    ))

    # 19. Unified Discord Controller (5 -> 1)
    default_tool_registry.register(Tool(
        name="discord",
        description="Unified Discord controller: open, send DMs, calls, join/connect/leave/disconnect voice channels, mute/unmute, deafen.",
        parameters={
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING"},
                "target": {"type": "STRING"},
                "channel": {"type": "STRING"},
                "message": {"type": "STRING"},
                "confirm_call": {"type": "BOOLEAN"},
            },
            "required": [],
        },
        execute_func=_lazy_tool("actions.discord", "discord"),
        risk_level=RiskLevel.MEDIUM,
    ))

    # 20. Unified Social Chat & Engagement (3 -> 1)
    default_tool_registry.register(Tool(
        name="social_chat",
        description="Unified signed-in social messaging & engagement across Discord, Instagram, YouTube, and WhatsApp.",
        parameters={
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING"},
                "platform": {"type": "STRING"},
                "action": {"type": "STRING"},
                "recipient": {"type": "STRING"},
                "receiver": {"type": "STRING"},
                "target": {"type": "STRING"},
                "message_text": {"type": "STRING"},
                "content": {"type": "STRING"},
                "force_send": {"type": "BOOLEAN"},
            },
            "required": ["platform", "action"],
        },
        execute_func=_lazy_tool("actions.social_chat", "social_chat"),
        risk_level=RiskLevel.MEDIUM,
    ))

    # 21. Contact Directory
    default_tool_registry.register(Tool(
        name="contact_directory",
        description="JARVIS local contact status, Google readonly OAuth sync, or Google Contacts CSV import.",
        parameters={"type": "OBJECT", "properties": {"action": {"type": "STRING"}, "file_path": {"type": "STRING"}}, "required": []},
        execute_func=_lazy_tool("actions.contact_directory", "contact_directory"),
        risk_level=RiskLevel.LOW,
    ))

    # 22. Read Notifications
    def _exec_read_notifications(params=None):
        p = params or {}
        from actions.notification_engine import read_aggregated_notifications
        return read_aggregated_notifications(only_important=p.get("only_important", True))

    default_tool_registry.register(Tool(
        name="read_notifications",
        description="Reads aggregated unread messages and high-priority notifications across Windows and Browser sessions.",
        parameters={
            "type": "OBJECT",
            "properties": {"only_important": {"type": "BOOLEAN"}},
            "required": [],
        },
        execute_func=_exec_read_notifications,
        risk_level=RiskLevel.LOW,
    ))

    # 23. Unified Connection & Service Discovery (2 -> 1)
    default_tool_registry.register(Tool(
        name="unified_connection_status",
        description="Returns unified connection diagnostic status and discovered communication services across Windows, Chrome, WhatsApp, Google, Instagram, and Discord.",
        parameters={"type": "OBJECT", "properties": {}, "required": []},
        execute_func=_lazy_tool("actions.mobile_pc_gateway", "unified_connection_status_tool"),
        risk_level=RiskLevel.LOW,
    ))

    # 24. Assistant Access Inspector
    default_tool_registry.register(Tool(
        name="assistant_access",
        description="Read actual registered capabilities and current access status without probing accounts or modifying rights.",
        parameters={"type": "OBJECT", "properties": {}, "required": []},
        execute_func=_lazy_tool("actions.assistant_access", "assistant_access"),
        risk_level=RiskLevel.LOW,
    ))

    # 25. Code Helper
    default_tool_registry.register(Tool(
        name="code_helper",
        description="Writes, edits, explains, or runs code.",
        parameters={
            "type": "OBJECT",
            "properties": {"action": {"type": "STRING"}},
            "required": ["action"],
        },
        execute_func=_lazy_tool("actions.code_helper", "code_helper"),
        risk_level=RiskLevel.MEDIUM,
    ))

    # 26. Dev Agent
    default_tool_registry.register(Tool(
        name="dev_agent",
        description="Builds complete multi-file projects from scratch.",
        parameters={
            "type": "OBJECT",
            "properties": {"description": {"type": "STRING"}},
            "required": ["description"],
        },
        execute_func=_lazy_tool("actions.dev_agent", "dev_agent"),
        risk_level=RiskLevel.HIGH,
    ))

    # 27. Reminder
    default_tool_registry.register(Tool(
        name="reminder",
        description="Sets a spoken Windows reminder from an English/Hinglish query or an exact date and time.",
        parameters={
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING"},
                "date": {"type": "STRING"},
                "time": {"type": "STRING"},
                "message": {"type": "STRING"},
            },
            "required": [],
        },
        execute_func=_lazy_tool("actions.reminder", "reminder"),
        risk_level=RiskLevel.LOW,
    ))

    # 28. College Mode
    default_tool_registry.register(Tool(
        name="college_mode",
        description="Manages SNU timetable, Semester Auto-Sync, assignments, study planner, notes, and flashcards.",
        parameters={
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING"},
                "day": {"type": "STRING"},
                "query": {"type": "STRING"},
            },
            "required": [],
        },
        execute_func=_lazy_tool("actions.college_mode", "college_mode"),
        risk_level=RiskLevel.LOW,
    ))

    # 29. Unified Workflow & Macro Engine (2 -> 1)
    default_tool_registry.register(Tool(
        name="workflow_engine",
        description="Manages reusable multi-step workflows and desktop macros (create, plan, run, pause, resume, list, delete, cancel, run_macro, list_macros).",
        parameters={
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING"},
                "name": {"type": "STRING"},
                "description": {"type": "STRING"},
                "steps": {"type": "ARRAY"},
                "tags": {"type": "ARRAY"},
                "goal": {"type": "STRING"},
                "macro_name": {"type": "STRING"},
            },
            "required": [],
        },
        execute_func=_lazy_tool("agent.workflow_engine", "workflow_engine"),
        risk_level=RiskLevel.MEDIUM,
    ))

    # 30. Notes Manager
    default_tool_registry.register(Tool(
        name="notes_manager",
        description="Create, search, list, update, and delete notes (general, project, study, personal).",
        parameters={
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING"},
                "title": {"type": "STRING"},
                "content": {"type": "STRING"},
                "category": {"type": "STRING"},
                "query": {"type": "STRING"},
                "note_id": {"type": "STRING"},
                "tags": {"type": "ARRAY"},
            },
            "required": [],
        },
        execute_func=_lazy_tool("memory.notes_manager", "notes_manager_tool"),
        risk_level=RiskLevel.LOW,
    ))

    # 31. Personal Profile
    default_tool_registry.register(Tool(
        name="personal_profile",
        description="Manages user personal profile: name, preferences, hobbies, coding style, and routines.",
        parameters={
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING"},
                "key": {"type": "STRING"},
                "value": {"type": "STRING"},
            },
            "required": [],
        },
        execute_func=_lazy_tool("memory.personal_profile", "personal_profile_tool"),
        risk_level=RiskLevel.LOW,
    ))

    # Lifecycle control tool (HIGH-risk, SecurityManager-gated; excluded from 31 capability count)
    default_tool_registry.register(Tool(
        name="shutdown_jarvis",
        description=(
            "Shuts down JARVIS ONLY on explicit user command to quit/shut down JARVIS itself "
            "(never on casual bye/goodbye/background chatter). Always requires explicit confirmation."
        ),
        parameters={
            "type": "OBJECT",
            "properties": {
                "trigger": {"type": "STRING", "description": "Exit trigger label (voice_phrase, tray, button, shortcut, cli)"},
                "phrase": {"type": "STRING", "description": "Exact spoken or typed shutdown command"},
            },
            "required": [],
        },
        execute_func=_lazy_tool("core.exit_audit", "shutdown_jarvis_tool"),
        risk_level=RiskLevel.HIGH,
        category="lifecycle",
    ))

    logger.info(f"Initialized {len(default_tool_registry.list_tools())} canonical tools into ToolRegistry.")


def preload_hot_tools_async() -> None:
    """Warm up hot tools asynchronously after UI becomes interactive."""
    def _worker():
        hot_modules = [
            ("actions.open_app", "open_app"),
            ("actions.windows_system_controller", "windows_system_controller"),
            ("actions.screen_processor", "screen_process"),
            ("actions.system_telemetry", "system_info_tool"),
            ("actions.web_search", "web_search"),
        ]
        for mod_name, fn_name in hot_modules:
            try:
                key = f"{mod_name}:{fn_name}"
                if key not in _LOADED_FUNCS:
                    mod = importlib.import_module(mod_name)
                    _LOADED_FUNCS[key] = getattr(mod, fn_name)
            except Exception:
                pass

    t = threading.Thread(target=_worker, name="JARVIS-HotTools-Preloader", daemon=True)
    t.start()


def validate_planner_tool_references(registry=None) -> Dict[str, Any]:
    """Fail loudly at startup/diagnostics if canonical or planner tool refs are missing."""
    reg = registry or default_tool_registry
    registered = set(reg.list_tool_names())
    missing_canonical = sorted(set(CANONICAL_TOOL_NAMES) - registered)
    # Verify core Hermes/task planner mapped tool names exist in live registry
    from core import hermes_planner as hp
    planner_refs = set(hp._READ_ONLY_TOOLS) | set(hp._CONSEQUENTIAL_TOOLS)
    planner_refs.update(getattr(hp, "TOOL_MAP", {}).values())
    allowed_metrics = {"cpu_info", "memory_info", "battery_info", "gpu_info",
                       "system_info", "disk_info", "installed_apps_info",
                       "active_windows_info", "audio_devices_info"}
    unknown_metrics = set(hp.OBSERVATIONS.values()) - allowed_metrics
    if unknown_metrics:
        raise RuntimeError(f"Unsupported system_info metrics: {sorted(unknown_metrics)}")
    planner_refs.add("system_info")
    missing_planner = sorted(planner_refs - registered)
    missing = sorted(set(missing_canonical) | set(missing_planner))
    if missing:
        raise RuntimeError(f"ToolRegistry startup validation failed — missing tools: {missing}")
    return {
        "ok": True,
        "canonical_count": len(CANONICAL_TOOL_NAMES),
        "registered_count": len(registered),
        "planner_refs_checked": sorted(planner_refs),
        "missing": [],
    }


# Initialize on import
initialize_all_tools()
validate_planner_tool_references()
preload_hot_tools_async()
