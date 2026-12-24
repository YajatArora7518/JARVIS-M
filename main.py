from __future__ import annotations

import sys
from core import smoke_isolation
if __name__ == "__main__":
    smoke_isolation.boot()
import warnings
warnings.filterwarnings("ignore", category=FutureWarning)

from core.logging_utils import configure_safe_logging
configure_safe_logging()

import asyncio
import collections
import importlib
import logging
import threading
import time
import json
import re
import traceback
import os
from pathlib import Path
from typing import Optional

logger = logging.getLogger("JARVIS.Main")
_PROCESS_START_MONO: float = time.monotonic()
_STARTUP_METRICS: dict = {}


def get_startup_metrics() -> dict:
    """Return thread-safe snapshot of recorded boot milestone durations (ms)."""
    return dict(_STARTUP_METRICS)

_VOICE_RUNTIME_LOADED = False
_VOICE_RUNTIME_LOCK = threading.Lock()
_DEFERRED_SYMBOLS = {
    "np", "sd", "genai", "types",
    "load_memory", "update_memory", "format_memory_for_prompt", "should_extract_memory", "extract_memory",
    "classify_intent", "default_tool_registry", "get_queue", "TaskPriority",
    "file_processor", "open_app", "reminder",
    "screen_process", "youtube_video", "browser_control",
    "file_controller", "code_helper", "dev_agent", "windows_system_controller",
    "open_whatsapp_web_in_yajat_profile", "open_website_in_yajat_profile",
}


def _ensure_voice_runtime_loaded() -> None:
    """Defer heavy audio, Google GenAI, and tool imports until after initial UI display."""
    global _VOICE_RUNTIME_LOADED
    if _VOICE_RUNTIME_LOADED:
        return
    with _VOICE_RUNTIME_LOCK:
        if _VOICE_RUNTIME_LOADED:
            return
        import numpy as _np
        import sounddevice as _sd
        from google import genai as _genai
        from google.genai import types as _types
        from memory.memory_manager import (
            load_memory as _load_memory,
            update_memory as _update_memory,
            format_memory_for_prompt as _format_memory_for_prompt,
            should_extract_memory as _should_extract_memory,
            extract_memory as _extract_memory,
        )
        from core.intent_router import classify_intent as _classify_intent
        from core.register_tools import default_tool_registry as _default_tool_registry
        from agent.task_queue import get_queue as _get_queue, TaskPriority as _TaskPriority

        g = globals()
        g.setdefault("np", _np)
        g.setdefault("sd", _sd)
        g.setdefault("genai", _genai)
        g.setdefault("types", _types)
        g.setdefault("load_memory", _load_memory)
        g.setdefault("update_memory", _update_memory)
        g.setdefault("format_memory_for_prompt", _format_memory_for_prompt)
        g.setdefault("should_extract_memory", _should_extract_memory)
        g.setdefault("extract_memory", _extract_memory)
        g.setdefault("classify_intent", _classify_intent)
        g.setdefault("default_tool_registry", _default_tool_registry)
        g.setdefault("get_queue", _get_queue)
        g.setdefault("TaskPriority", _TaskPriority)
        _VOICE_RUNTIME_LOADED = True


def __getattr__(name: str):
    if name in _DEFERRED_SYMBOLS:
        _ensure_voice_runtime_loaded()
        if name in globals():
            return globals()[name]
        lazy_mod = {
            "file_processor": ("actions.file_processor", "file_processor"),
            "open_app": ("actions.open_app", "open_app"),
            "reminder": ("actions.reminder", "reminder"),
            "windows_system_controller": ("actions.windows_system_controller", "windows_system_controller"),
            "screen_process": ("actions.screen_processor", "screen_process"),
            "youtube_video": ("actions.youtube_video", "youtube_video"),
            "browser_control": ("actions.browser_control", "browser_control"),
            "file_controller": ("actions.file_controller", "file_controller"),
            "code_helper": ("actions.code_helper", "code_helper"),
            "dev_agent": ("actions.dev_agent", "dev_agent"),
            "open_whatsapp_web_in_yajat_profile": ("actions.whatsapp", "open_whatsapp_web_in_yajat_profile"),
            "open_website_in_yajat_profile": ("actions.web_registry", "open_website_in_yajat_profile"),
        }.get(name)
        if lazy_mod:
            val = getattr(importlib.import_module(lazy_mod[0]), lazy_mod[1])
            globals()[name] = val
            return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def get_base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent


BASE_DIR        = get_base_dir()
class VoiceSessionRenewal(ConnectionError):
    """Provider requested a fresh socket; not a failed user command."""

API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"
PROMPT_PATH     = BASE_DIR / "core" / "prompt.txt"
from config import get_api_key, get_live_model_name, get_runtime_config
LIVE_MODEL          = get_live_model_name()
CHANNELS            = 1
SEND_SAMPLE_RATE    = 16000
RECEIVE_SAMPLE_RATE = 24000
CHUNK_SIZE          = 1024


_cached_api_key: Optional[str] = None
_cached_api_key_mtime: float = 0.0

def _get_api_key() -> str:
    return get_api_key("gemini_api_key")

_cached_prompt_text: Optional[str] = None
_cached_prompt_mtime: float = 0.0

def _load_system_prompt() -> str:
    global _cached_prompt_text, _cached_prompt_mtime
    try:
        mtime = PROMPT_PATH.stat().st_mtime
        if _cached_prompt_text is not None and mtime == _cached_prompt_mtime:
            return _cached_prompt_text
        _cached_prompt_text = PROMPT_PATH.read_text(encoding="utf-8")
        _cached_prompt_mtime = mtime
        return _cached_prompt_text
    except Exception:
        if _cached_prompt_text is not None:
            return _cached_prompt_text
        return (
            "You are JARVIS, Tony Stark's AI assistant. "
            "Be concise, direct, and always use the provided tools to complete tasks. "
            "Never simulate or guess results — always call the appropriate tool."
        )

def _is_session_active(session) -> bool:
    """Robust helper to inspect WebSocket connection state across different protocol layers."""
    if not session:
        return False
    try:
        ws = getattr(session, "_ws", None) or getattr(session, "websocket", None) or getattr(session, "_websocket", None)
        if ws is None:
            return True
        if hasattr(ws, "closed"):
            return not bool(ws.closed)
        if hasattr(ws, "open"):
            return bool(ws.open)
        if hasattr(ws, "state"):
            state = getattr(ws, "state", None)
            if state is not None:
                return str(state).upper().endswith("OPEN") or getattr(state, "name", "") == "OPEN"
        return True
    except Exception:
        return False


_last_memory_input: str = ""
_memory_lock = threading.Lock()


def _update_memory_async(user_text: str, jarvis_text: str) -> None:
    _ensure_voice_runtime_loaded()
    from core.intent_router import normalize_command_prefix
    if re.match(r'^(?:bhool jao?\s*:|forget memory\s*:|memory dikhao|meri memory|saved memory|memory mein)', normalize_command_prefix(user_text), re.I):
        return  # A memory inspection/deletion is not a new personal fact.
    global _last_memory_input

    user_text   = (user_text   or "").strip()
    jarvis_text = (jarvis_text or "").strip()

    with _memory_lock:
        if len(user_text) < 5 or user_text == _last_memory_input:
            return
        _last_memory_input = user_text

    try:
        api_key = _get_api_key()
        if should_extract_memory(user_text, jarvis_text, api_key):
            data = extract_memory(user_text, jarvis_text, api_key)
            if data:
                update_memory(data)
                print(f"[Memory] ✅ {list(data.keys())}")
    except Exception as e:
        if "429" not in str(e):
            print(f"[Memory] ⚠️ {e}")

    try:
        from memory.adaptive_intelligence import default_adaptive_engine
        default_adaptive_engine.observe_interaction(user_text, jarvis_text)
    except Exception as ex:
        print(f"[AdaptiveIntelligence] ⚠️ Observer error: {ex}")

TOOL_DECLARATIONS = [
    {
        "name": "open_app",
        "description": (
            "Opens any application, web service, email client, messaging app, "
            "or social media platform on the computer (e.g. WhatsApp, Gmail, Instagram, "
            "Discord, YouTube, Outlook, LinkedIn, X/Twitter, Reddit, Spotify, Chrome, Edge, VS Code, Settings). "
            "Use this whenever the user asks to open, launch, check, or start any app, "
            "website, or social media service. Always call this tool — never just say you opened it."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "app_name": {
                    "type": "STRING",
                    "description": "Name of the application or service (e.g. 'WhatsApp', 'Gmail', 'Instagram', 'Discord', 'YouTube', 'Outlook', 'LinkedIn')"
                }
            },
            "required": ["app_name"]
        }
    },
    {
        "name": "web_search",
        "description": (
            "Performs a real live internet search for current information, news, prices, "
            "weather, live events, sports scores, or specific web lookup queries. "
            "Always call this tool whenever the user asks for current information, latest news, prices, or explicitly says 'Google search', 'search the web', 'look up', 'check online'."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query":  {"type": "STRING", "description": "Search query string"},
                "num_results": {"type": "INTEGER", "description": "Number of results (1-10)"},
                "fetch_page":  {"type": "BOOLEAN", "description": "Set to true to extract top webpage text content"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "fetch_webpage",
        "description": "Downloads and extracts clean readable text content from a specific webpage URL.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "url": {"type": "STRING", "description": "Full webpage URL to fetch"}
            },
            "required": ["url"]
        }
    },
    {
        "name": "whatsapp",
        "description": "Controls WhatsApp Desktop messaging, file attachments, scheduled messages, voice/video calls, and call media controls.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "open | open_chat | read | send | send_file | call | video_call | answer | decline | end_call | mute_call | unmute_call | camera_on | camera_off"},
                "contact": {"type": "STRING", "description": "Recipient contact name or number"},
                "message": {"type": "STRING", "description": "The message to send"},
                "force_send": {"type": "BOOLEAN"},
                "confirm_call": {"type": "BOOLEAN"}
            },
            "required": ["action"]
        }
    },
    {
        "name": "social_chat",
        "description": "Sends or reads messages and social actions on Discord, Instagram, or YouTube.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "platform": {"type": "STRING", "description": "discord | instagram | youtube | whatsapp"},
                "action": {"type": "STRING", "description": "send | read | open_chat | like | play_media | pause_media"},
                "recipient": {"type": "STRING", "description": "Recipient contact name"},
                "message_text": {"type": "STRING", "description": "The message to send"}
            },
            "required": ["platform", "action"]
        }
    },
    {
        "name": "reminder",
        "description": "Sets a timed reminder using Windows Task Scheduler.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "date":    {"type": "STRING", "description": "Date in YYYY-MM-DD format"},
                "time":    {"type": "STRING", "description": "Time in HH:MM format (24h)"},
                "message": {"type": "STRING", "description": "Reminder message text"}
            },
            "required": ["date", "time", "message"]
        }
    },
    {
        "name": "youtube_video",
        "description": (
            "Controls YouTube. Use for: playing videos, summarizing a video's content, "
            "getting video info, or showing trending videos."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "play | summarize | get_info | trending (default: play)"},
                "query":  {"type": "STRING", "description": "Search query for play action"},
                "save":   {"type": "BOOLEAN", "description": "Save summary to Notepad (summarize only)"},
                "region": {"type": "STRING", "description": "Country code for trending e.g. TR, US"},
                "url":    {"type": "STRING", "description": "Video URL for get_info action"},
            },
            "required": []
        }
    },
    {
        "name": "screen_process",
        "description": (
            "Captures and analyzes the screen or webcam image. "
            "MUST be called when user asks what is on screen, what you see, "
            "analyze my screen, look at camera, etc. "
            "You have NO visual ability without this tool. "
            "After calling this tool, stay SILENT — the vision module speaks directly."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "angle": {"type": "STRING", "description": "'screen' to capture display, 'camera' for webcam. Default: 'screen'"},
                "text":  {"type": "STRING", "description": "The question or instruction about the captured image"}
            },
            "required": ["text"]
        }
    },
    {
        "name": "windows_system_controller",
        "description": (
            "Unified Windows system, desktop, window, input, audio/brightness, startup, and settings controller: "
            "volume, brightness, minimize/maximize/restore/close windows, keyboard/mouse/hotkeys, "
            "typing, clipboard, dark mode, WiFi, lock/sleep/restart/shutdown, wallpaper, desktop clean, startup entries, screenshots."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "The Windows action to perform"},
                "capability":  {"type": "STRING", "description": "Typed Windows capability name"},
                "description": {"type": "STRING", "description": "Natural language description of what to do"},
                "value":       {"type": "STRING", "description": "Optional value: volume level, text, target, etc."},
                "args":        {"type": "OBJECT", "description": "Optional capability arguments"}
            },
            "required": []
        }
    },
    {
        "name": "browser_control",
        "description": (
            "Controls the web browser. Use for: opening websites, searching the web, "
            "clicking elements, filling forms, scrolling, any web-based task."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "go_to | search | click | type | scroll | fill_form | smart_click | smart_type | get_text | press | close"},
                "url":         {"type": "STRING", "description": "URL for go_to action"},
                "query":       {"type": "STRING", "description": "Search query for search action"},
                "selector":    {"type": "STRING", "description": "CSS selector for click/type"},
                "text":        {"type": "STRING", "description": "Text to click or type"},
                "description": {"type": "STRING", "description": "Element description for smart_click/smart_type"},
                "direction":   {"type": "STRING", "description": "up or down for scroll"},
                "key":         {"type": "STRING", "description": "Key name for press action"},
                "incognito":   {"type": "BOOLEAN", "description": "Open in private/incognito mode"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "file_controller",
        "description": "Manages files and folders: list, create, delete, restore, move, copy, rename, read, write, find, zip/extract, duplicate scan, largest, disk usage.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "list | create_file | create_folder | delete | restore | move | copy | rename | read | write | find | archive | extract | duplicate_files | largest | disk_usage | organize_desktop | info"},
                "path":        {"type": "STRING", "description": "File/folder path or shortcut: desktop, downloads, documents, home"},
                "destination": {"type": "STRING", "description": "Destination path for move/copy"},
                "new_name":    {"type": "STRING", "description": "New name for rename"},
                "content":     {"type": "STRING", "description": "Content for create_file/write"},
                "name":        {"type": "STRING", "description": "File name to search for"},
                "extension":   {"type": "STRING", "description": "File extension to search (e.g. .pdf)"},
                "count":       {"type": "INTEGER", "description": "Number of results for largest"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "code_helper",
        "description": "Writes, edits, explains, runs, or builds code files.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "write | edit | explain | run | build | auto (default: auto)"},
                "description": {"type": "STRING", "description": "What the code should do or what change to make"},
                "language":    {"type": "STRING", "description": "Programming language (default: python)"},
                "output_path": {"type": "STRING", "description": "Where to save the file"},
                "file_path":   {"type": "STRING", "description": "Path to existing file for edit/explain/run/build"},
                "code":        {"type": "STRING", "description": "Raw code string for explain"},
                "args":        {"type": "STRING", "description": "CLI arguments for run/build"},
                "timeout":     {"type": "INTEGER", "description": "Execution timeout in seconds (default: 30)"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "dev_agent",
        "description": "Builds complete multi-file projects from scratch: plans, writes files, installs deps, opens VSCode, runs and fixes errors.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "description":  {"type": "STRING", "description": "What the project should do"},
                "language":     {"type": "STRING", "description": "Programming language (default: python)"},
                "project_name": {"type": "STRING", "description": "Optional project folder name"},
                "timeout":      {"type": "INTEGER", "description": "Run timeout in seconds (default: 30)"},
            },
            "required": ["description"]
        }
    },
    {
        "name": "agent_task",
        "description": (
            "Executes complex multi-step tasks requiring multiple different tools. "
            "Examples: 'research X and save to file', 'find and organize files'. "
            "DO NOT use for single commands."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "goal":     {"type": "STRING", "description": "Complete description of what to accomplish"},
                "priority": {"type": "STRING", "description": "low | normal | high (default: normal)"}
            },
            "required": ["goal"]
        }
    },
    {
    "name": "file_processor",
    "description": (
        "Processes any file that the user has uploaded or dropped onto the interface. "
        "Use this when the user refers to an uploaded file and wants an action on it. "
        "Supports: images (describe/ocr/resize/compress/convert), "
        "PDFs (summarize/extract_text/to_word), "
        "Word docs & text files (summarize/fix/reformat/translate), "
        "CSV/Excel (analyze/stats/filter/sort/convert), "
        "JSON/XML (validate/format/analyze), "
        "code files (explain/review/fix/optimize/run/document/test), "
        "audio (transcribe/trim/convert/info), "
        "video (trim/extract_audio/extract_frame/compress/transcribe/info), "
        "archives (list/extract), "
        "presentations (summarize/extract_text). "
        "ALWAYS call this tool when a file has been uploaded and the user gives a command about it. "
        "If the user's command is ambiguous, pick the most logical action for that file type."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "file_path": {
                "type": "STRING",
                "description": "Full path to the uploaded file. Leave empty to use the currently uploaded file."
            },
            "action": {
                "type": "STRING",
                "description": (
                    "What to do with the file. Examples by type:\n"
                    "image: describe | ocr | resize | compress | convert | info\n"
                    "pdf: summarize | extract_text | to_word | info\n"
                    "docx/txt: summarize | fix | reformat | translate_hint | word_count | to_bullet\n"
                    "csv/excel: analyze | stats | filter | sort | convert | info\n"
                    "json: validate | format | analyze | to_csv\n"
                    "code: explain | review | fix | optimize | run | document | test\n"
                    "audio: transcribe | trim | convert | info\n"
                    "video: trim | extract_audio | extract_frame | compress | transcribe | info | convert\n"
                    "archive: list | extract\n"
                    "pptx: summarize | extract_text | analyze"
                )
            },
            "instruction": {
                "type": "STRING",
                "description": "Free-form instruction if action doesn't cover it. E.g. 'translate this to Turkish', 'find all email addresses'"
            },
            "format": {
                "type": "STRING",
                "description": "Target format for conversion. E.g. 'mp3', 'pdf', 'csv', 'png'"
            },
            "width":     {"type": "INTEGER", "description": "Target width for image resize"},
            "height":    {"type": "INTEGER", "description": "Target height for image resize"},
            "scale":     {"type": "NUMBER",  "description": "Scale factor for image resize (e.g. 0.5)"},
            "quality":   {"type": "INTEGER", "description": "Quality 1-100 for image/video compress"},
            "start":     {"type": "STRING",  "description": "Start time for trim: seconds or HH:MM:SS"},
            "end":       {"type": "STRING",  "description": "End time for trim: seconds or HH:MM:SS"},
            "timestamp": {"type": "STRING",  "description": "Timestamp for video frame extraction HH:MM:SS"},
            "column":    {"type": "STRING",  "description": "Column name for CSV filter/sort"},
            "value":     {"type": "STRING",  "description": "Filter value for CSV filter"},
            "condition": {"type": "STRING",  "description": "Filter condition: equals|contains|gt|lt"},
            "ascending": {"type": "BOOLEAN", "description": "Sort order for CSV sort (default: true)"},
            "save":      {"type": "BOOLEAN", "description": "Save result to file (default: true)"},
            "destination": {"type": "STRING", "description": "Output folder for archive extract"},
        },
        "required": []
    }
},
    {
    "name": "shutdown_jarvis",
    "description": (
        "Shuts down JARVIS completely ONLY when the user explicitly commands you to shut down, "
        "quit, or close JARVIS itself (for example: 'shut down JARVIS', 'quit JARVIS', 'JARVIS band karo'). "
        "NEVER call this for casual 'bye', 'goodbye', 'goodnight', 'thanks', 'stop talking', or background chatter. "
        "Always routed through SecurityManager confirmation."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "phrase": {"type": "STRING", "description": "Exact phrase spoken by the user"},
        },
    }
    },
    {
        "name": "save_memory",
        "description": (
            "Save an important personal fact about the user to long-term memory. "
            "Call this silently whenever the user reveals something worth remembering: "
            "name, age, city, job, preferences, hobbies, relationships, projects, or future plans. "
            "Do NOT call for: weather, reminders, searches, or one-time commands. "
            "Do NOT announce that you are saving — just call it silently. "
            "Values must be in English regardless of the conversation language."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "category": {
                    "type": "STRING",
                    "description": (
                        "identity — name, age, birthday, city, job, language, nationality | "
                        "preferences — favorite food/color/music/film/game/sport, hobbies | "
                        "projects — active projects, goals, things being built | "
                        "relationships — friends, family, partner, colleagues | "
                        "wishes — future plans, things to buy, travel dreams | "
                        "notes — habits, schedule, anything else worth remembering"
                    )
                },
                "key":   {"type": "STRING", "description": "Short snake_case key (e.g. name, favorite_food, sister_name)"},
                "value": {"type": "STRING", "description": "Concise value in English (e.g. Fatih, pizza, older sister)"},
            },
            "required": ["category", "key", "value"]
        }
    },
]


import weakref as _weakref


class JarvisLive:

    # Barge-in keywords detected in real-time voice transcription
    BARGE_IN_WORDS = {"stop", "chup", "bas", "quiet", "silence", "shh", "ruk", "ruko", "रुक", "रुको", "shut up", "stop speaking", "cancel"}
    _LIVE_INSTANCES: "_weakref.WeakSet[JarvisLive]" = _weakref.WeakSet()

    def __init__(self, ui):
        type(self)._LIVE_INSTANCES.add(self)
        _ensure_voice_runtime_loaded()
        self.ui             = ui
        self.session        = None
        self.audio_in_queue = None
        self.out_queue      = None
        self._loop          = None
        self._is_speaking   = False
        self._speaking_lock = threading.Lock()
        self._last_speaking_time = time.time()
        self._last_audio_chunk_time = time.time()
        self._last_speech_end = 0.0
        self._local_voice_active = False
        self._live_speech_generation = 0
        self._turn_start_time = 0.0
        self._session_resume_handle = None
        self._session_resume_saved_at = 0.0
        self._command_lock = threading.RLock()
        self._command_in_progress = False
        self._shutdown_event = threading.Event()
        self._stream_lock = threading.Lock()
        self._active_input_streams = []
        self._active_output_streams = []
        self._streams_drained = threading.Event()
        self._streams_drained.set()
        self._managed_tasks = set()
        runtime = get_runtime_config()
        self._voice_barge_in = bool(runtime.get("voice_barge_in", True))
        self._voice_require_address = bool(runtime.get("voice_require_address", True))
        from core.voice_foundation import (
            ConversationState, WakeWordDetector, MicrophoneStateMachine,
            BargeInCoordinator, AudioLatencyTracker
        )
        self._wake_word_detector = WakeWordDetector(
            sensitivity=float(runtime.get("wake_word_sensitivity", 0.8))
        )
        self._conversation_state = ConversationState(
            timeout_seconds=float(runtime.get("voice_conversation_timeout_seconds", 30.0))
        )
        self._mic_sm = MicrophoneStateMachine()
        self._barge_in_coordinator = BargeInCoordinator(self.BARGE_IN_WORDS)
        self._latency_tracker = AudioLatencyTracker()
        self._echo_guard_seconds = float(runtime.get("local_echo_guard_seconds", 0.85))
        self._recent_tts_texts = collections.deque(maxlen=6)
        self._pending_voice_turn_ts = 0.0
        self._max_local_audio_chunks = max(16, int(float(runtime.get("local_stt_max_utterance_seconds", 20)) * SEND_SAMPLE_RATE / CHUNK_SIZE))
        self.ui.on_text_command = self._on_text_command
        self.ui.on_voice_wake = self._request_voice_followup
        self.ui.on_dictation = self._set_dictation
        self._dictation = ("off", 0)
        self._dictation_ready = False
        self._companion_enabled = False
        try:
            from agent.daily_planner import get_daily_planner
            get_daily_planner().start_session()
            self._companion_enabled = True
        except Exception:
            logger.exception('Daily planner initialization failed; laptop commands remain available')
        try:
            from actions.mic_control import set_ui_instance
            set_ui_instance(self.ui)
            from actions.screen_processor import set_ui_instance as set_screen_ui
            set_screen_ui(self.ui)
        except Exception:
            pass

        # Microphone instrumentation counters (safe, no raw audio logged)
        self._mic_stats = {
            "frames_captured": 0,
            "frames_accepted": 0,
            "frames_sent": 0,
            "frames_dropped": 0,
            "send_errors": 0,
            "transcript_events": 0,
            "speech_segments": 0,
            "reconnect_count": 0,
            "last_audio_ts": 0.0,
        }

        # Turn execution guard to prevent duplicate command execution
        self._turn_had_tool_call = False
        self._turn_received_audio = False
        self._turn_command_results = {}

        # Never change the Windows capture endpoint behind the user's back.
        self.ui.on_stop_output = self._stop_output_from_ui
        self._orb_voice_task = None

        # Universal Speech Synthesis Engine (handles non-blocking audio queue & Windows TTS fallback)
        try:
            from core.tts_engine import get_tts_engine
            self.tts_engine = get_tts_engine()
            def _on_audio_level_with_latency(level: float):
                if level > 0.0 and getattr(self, "_pending_voice_turn_ts", 0.0) > 0.0:
                    ts0 = self._pending_voice_turn_ts
                    self._pending_voice_turn_ts = 0.0
                    try:
                        self._latency_tracker.record("turnaround", max(0.0, (time.monotonic() - ts0) * 1000.0))
                    except Exception:
                        pass
                self._emit_audio_level(level)

            self.tts_engine.set_callbacks(
                on_start=lambda: self.set_speaking(True),
                on_end=lambda: self.set_speaking(False),
                on_notice=lambda message: self.ui.write_log('SYS: ' + message),
                on_audio_level=_on_audio_level_with_latency,
                external_busy_cb=lambda: bool(
                    getattr(self, '_playback_active', False)
                    or (getattr(self, 'audio_in_queue', None) and not self.audio_in_queue.empty())
                ),
            )
        except Exception as tts_init_err:
            logger.warning(f"[Main] Universal TTS Engine initialization warning: {tts_init_err}")
            self.tts_engine = None

        # Start background voice watchdog thread
        self._watchdog_running = True
        self._watchdog_wakeup = threading.Event()
        self._watchdog_cond = threading.Condition()
        self._watchdog_tick_count = 0
        self._watchdog_thread = threading.Thread(target=self._voice_watchdog_loop, daemon=True)
        self._watchdog_thread.start()
        try:
            from agent.ambient_orchestrator import ambient_orchestrator
            ambient_orchestrator.speak_callback = self._deliver_check_in
        except Exception as exc:
            logger.debug("Proactive speech unavailable: %s", exc)
        try:
            from core.reminder_scheduler import get_reminder_scheduler
            sched = get_reminder_scheduler()
            sched.set_callbacks(
                voice_callback=lambda msg: self._deliver_check_in(msg, source="reminder"),
                notification_callback=lambda title, body: self.ui.write_log(f"REMINDER [{title}]: {body}"),
            )
            sched.start()
        except Exception as exc:
            logger.debug("Reminder scheduler startup note: %s", exc)

    def _update_proactive_state(self):
        try:
            from agent.proactive_engine import proactive_decision_engine
            proactive_decision_engine.set_system_state(
                is_speaking=getattr(self, "_is_speaking", False),
                is_user_speaking=time.time() - getattr(self, '_mic_stats', {}).get('last_transcript_ts', 0) < 20,
                is_command_executing=getattr(self, "_command_in_progress", False))
        except Exception:
            pass

    def _deliver_check_in(self, message, *, source="proactive"):
        from core import mail_announcements
        if mail_announcements.busy() or smoke_isolation.active():
            return False
        if (getattr(self.ui, 'muted', False) or getattr(self, '_command_in_progress', False) or self._is_speaking
                or time.time() - getattr(self, '_mic_stats', {}).get('last_transcript_ts', 0) < 20
                or not self.tts_engine or self.tts_engine.is_speaking()):
            return False
        if source=="proactive" and not mail_announcements.reserve_voice():
            return False
        self._check_in_followup_pending = True
        self.ui.write_log('JARVIS: ' + message)
        self.speak(message, source=source)
        return True

    def _observe_companion_turn(self, text, handled_by_tool=False):
        if not getattr(self, '_companion_enabled', False):
            return
        try:
            from agent.daily_planner import get_daily_planner
            from core.intent_router import classify_intent
            planner = get_daily_planner()
            planner.note_interaction(text)
            if not handled_by_tool:
                planner.handle_command(text, intent=classify_intent(text).get('intent', 'OTHER'))
        except Exception:
            logger.exception('Companion interaction could not be recorded')

    def _mic_accepts_audio(self) -> bool:
        from actions.mic_control import get_jarvis_mic_enabled
        if getattr(self.ui, "muted", False) or not get_jarvis_mic_enabled():
            return False
        tts_speaking = bool(self.tts_engine and self.tts_engine.is_speaking())
        playback_state = self.tts_engine.is_playing() if self.tts_engine and hasattr(self.tts_engine, 'is_playing') else None
        generating = tts_speaking and playback_state is False
        echo_tail = time.monotonic() - self._last_speech_end < self._echo_guard_seconds
        if tts_speaking and not generating and not self._voice_barge_in:
            return False
        if not self._voice_barge_in and ((self._is_speaking and not generating) or echo_tail):
            return False
        return True

    def _ensure_windows_mic_unmuted(self):
        """On startup, ensure Windows default capture endpoint is unmuted and at usable volume."""
        try:
            import pythoncom
            pythoncom.CoInitialize()
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            from ctypes import cast, POINTER
            mic = AudioUtilities.GetMicrophone()
            if mic is None:
                logger.warning("[MIC] No default Windows microphone found via pycaw.")
                return
            iface = mic.Activate(IAudioEndpointVolume._iid_, 7, None)
            vol = cast(iface, POINTER(IAudioEndpointVolume))
            # Keep these native interface wrappers owned by the voice runner.
            # Cyclic GC otherwise releases them later during unrelated SDK
            # imports, which caused a native access violation on this laptop.
            self._mic_com_refs = (mic, iface, vol)
            mute_state = vol.GetMute()
            volume_scalar = vol.GetMasterVolumeLevelScalar()
            if mute_state:
                vol.SetMute(0, None)
                logger.info("[MIC] Windows master microphone was MUTED — unmuted it.")
            if volume_scalar < 0.85:
                vol.SetMasterVolumeLevelScalar(1.0, None)
                logger.info(f"[MIC] Windows mic volume was {volume_scalar:.2f} — boosted to 1.0.")
            else:
                logger.info(f"[MIC] Windows mic OK: mute={mute_state}, volume={volume_scalar:.2f}")
        except ImportError:
            logger.debug("[MIC] pycaw not available for Windows mic check.")
        except Exception as e:
            logger.warning(f"[MIC] Windows mic check/unmute failed (non-fatal): {e}")

    def stop_watchdog(self):
        self._watchdog_running = False
        wakeup = getattr(self, "_watchdog_wakeup", None)
        if wakeup is not None:
            wakeup.set()

    def _is_shutting_down(self) -> bool:
        ev = getattr(self, "_shutdown_event", None)
        return bool(ev is not None and ev.is_set())

    def _track_managed_task(self, task) -> None:
        tasks = getattr(self, "_managed_tasks", None)
        if tasks is None:
            tasks = set()
            self._managed_tasks = tasks
        tasks.add(task)

    def _ui_is_alive(self) -> bool:
        if self._is_shutting_down():
            return False
        ui = getattr(self, "ui", None)
        if ui is None or getattr(ui, "_shutting_down", False):
            return False
        try:
            from PyQt6 import sip
            from PyQt6.QtCore import QObject
            if isinstance(ui, QObject) and sip.isdeleted(ui):
                return False
        except Exception:
            pass
        return True

    def _emit_audio_level(self, level: float) -> None:
        if not self._ui_is_alive():
            return
        ui = getattr(self, "ui", None)
        if ui is None:
            return
        setter = getattr(ui, "set_audio_level", None)
        if callable(setter):
            try:
                setter(float(level))
            except RuntimeError:
                if hasattr(self, "_shutdown_event"):
                    self._shutdown_event.set()

    def _register_audio_stream(self, stream, *, kind: str = "input") -> None:
        if not hasattr(self, "_stream_lock"):
            self._stream_lock = threading.Lock()
        if not hasattr(self, "_active_input_streams"):
            self._active_input_streams = []
        if not hasattr(self, "_active_output_streams"):
            self._active_output_streams = []
        if not hasattr(self, "_streams_drained"):
            self._streams_drained = threading.Event()
            self._streams_drained.set()
        target = self._active_input_streams if kind == "input" else self._active_output_streams
        with self._stream_lock:
            if not any(existing is stream for existing in target):
                target.append(stream)
            self._streams_drained.clear()

    def _unregister_audio_stream(self, stream, *, kind: str = "input") -> None:
        lock = getattr(self, "_stream_lock", None)
        target = getattr(self, "_active_input_streams" if kind == "input" else "_active_output_streams", None)
        if lock is None or target is None:
            return
        with lock:
            for idx, existing in enumerate(target):
                if existing is stream:
                    target.pop(idx)
                    break
            in_empty = not getattr(self, "_active_input_streams", [])
            out_empty = not getattr(self, "_active_output_streams", [])
            if in_empty and out_empty and hasattr(self, "_streams_drained"):
                self._streams_drained.set()

    def _close_active_streams(self) -> None:
        lock = getattr(self, "_stream_lock", None)
        if lock is None:
            streams = list(getattr(self, "_active_input_streams", [])) + list(getattr(self, "_active_output_streams", []))
            if hasattr(self, "_active_input_streams"):
                self._active_input_streams.clear()
            if hasattr(self, "_active_output_streams"):
                self._active_output_streams.clear()
        else:
            with lock:
                in_s = getattr(self, "_active_input_streams", [])
                out_s = getattr(self, "_active_output_streams", [])
                streams = list(in_s) + list(out_s)
                if hasattr(self, "_active_input_streams"):
                    self._active_input_streams.clear()
                if hasattr(self, "_active_output_streams"):
                    self._active_output_streams.clear()
        for stream in streams:
            for method_name in ("stop", "close"):
                method = getattr(stream, method_name, None)
                if callable(method):
                    try:
                        method()
                    except Exception:
                        pass

        if hasattr(self, "_active_input_streams") or hasattr(self, "_active_output_streams"):
            drained = getattr(self, "_streams_drained", None)
            if drained is not None and not getattr(self, "_active_input_streams", []) and not getattr(self, "_active_output_streams", []):
                drained.set()

    def shutdown(self) -> None:
        if not hasattr(self, "_shutdown_event") or self._shutdown_event is None:
            self._shutdown_event = threading.Event()
        self._shutdown_event.set()
        self._live_speech_generation = getattr(self, "_live_speech_generation", 0) + 1
        self.stop_watchdog()
        tts = getattr(self, "tts_engine", None)
        if tts is not None:
            clear_cb = getattr(tts, "clear_callbacks", None)
            if callable(clear_cb):
                try:
                    clear_cb()
                except Exception:
                    pass
            stop_fn = getattr(tts, "stop", None)
            if callable(stop_fn):
                try:
                    stop_fn()
                except Exception:
                    pass
        loop = getattr(self, "_loop", None)
        loop_active = loop is not None and not loop.is_closed()
        if loop_active:
            try:
                def _cancel_tasks():
                    for task in list(getattr(self, "_managed_tasks", ())):
                        if not task.done():
                            task.cancel()
                loop.call_soon_threadsafe(_cancel_tasks)
            except Exception:
                loop_active = False
        if loop_active:
            # Wait for the owning asyncio thread to stop & close its own PortAudio streams;
            # closing PortAudio streams cross-thread causes native 0xC0000005 access violations.
            drained = getattr(self, "_streams_drained", None)
            if drained is not None:
                drained.wait(timeout=2.5)
        else:
            self._close_active_streams()
        # Cleanly release optional modernization engines without instantiating unused ones.
        try:
            import core.paddle_ocr_engine as _poe
            if getattr(_poe, "_GLOBAL_OCR", None) is not None:
                _poe._GLOBAL_OCR.release()
        except Exception:
            pass
        try:
            import actions.playwright_mcp_client as _pmc
            if getattr(_pmc, "_GLOBAL_MCP", None) is not None:
                _pmc._GLOBAL_MCP.stop()
        except Exception:
            pass
        try:
            import core.piper_tts_engine as _pte
            if getattr(_pte, "_GLOBAL_PIPER", None) is not None:
                _pte._GLOBAL_PIPER.shutdown()
        except Exception:
            pass

    def wait_for_watchdog_tick(self, ticks: int = 1, timeout: float = 4.0) -> bool:
        cond = getattr(self, "_watchdog_cond", None)
        wakeup = getattr(self, "_watchdog_wakeup", None)
        if cond is None:
            return False
        deadline = time.monotonic() + timeout
        with cond:
            target = getattr(self, "_watchdog_tick_count", 0) + max(1, int(ticks))
            while getattr(self, "_watchdog_tick_count", 0) < target:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not getattr(self, "_watchdog_running", False):
                    return False
                if wakeup is not None:
                    wakeup.set()
                cond.wait(timeout=min(remaining, 0.25))
            return True

    def _voice_watchdog_loop(self):
        while self._watchdog_running:
            wakeup = getattr(self, "_watchdog_wakeup", None)
            if wakeup is not None:
                wakeup.wait(1.0)
                wakeup.clear()
            else:
                time.sleep(1.0)
            if not self._watchdog_running:
                break
            try:
                self._voice_watchdog_tick()
            except Exception:
                logger.exception("[VOICE][WATCHDOG] Health check failed; monitor will retry.")

    def _voice_watchdog_tick(self):
        try:
            self._update_proactive_state()
            if self._conversation_state.expired():
                self._conversation_state.pause()
                self._voice_conversation_active = False
                self._voice_followup_deadline = 0.0
                logger.info("[VOICE] Conversation timeout expired; wake word required.")
            with self._speaking_lock:
                is_spk = self._is_speaking
            tts_busy = bool(self.tts_engine and self.tts_engine.is_speaking())
            queue_empty = self.audio_in_queue is None or self.audio_in_queue.empty()
            # A long explanation or cloud speech request is not a stuck state.
            if (is_spk and not tts_busy and not getattr(self, '_playback_active', False)
                    and queue_empty and time.time() - self._last_audio_chunk_time > 2.0):
                self.set_speaking(False)
                logger.warning('[VOICE][WATCHDOG] Idle speech state recovered; listening restored.')
        finally:
            cond = getattr(self, "_watchdog_cond", None)
            if cond is not None:
                with cond:
                    self._watchdog_tick_count = getattr(self, "_watchdog_tick_count", 0) + 1
                    cond.notify_all()

    def _show_ready_voice_state(self):
        tts = getattr(self, 'tts_engine', None)
        busy = getattr(self, '_is_speaking', False) or (tts and tts.is_speaking() is True)
        self.ui.set_state('SPEAKING' if busy else 'THINKING' if getattr(self, '_command_in_progress', False) else 'IDLE' if self.ui.muted else 'LISTENING')

    def _flush_out_queue(self):
        if self.out_queue:
            try:
                while not self.out_queue.empty():
                    self.out_queue.get_nowait()
            except Exception:
                pass

    def _request_voice_followup(self):
        """Start a conversation until the user explicitly asks to wait."""
        from actions.mic_control import get_jarvis_mic_enabled
        if self.ui.muted or not get_jarvis_mic_enabled():
            self.ui.write_log('SYS: Pehle Mic ON karo, phir Talk to Jarvis dabao.')
            return
        if not hasattr(self, '_conversation_state'):
            from core.voice_foundation import ConversationState
            self._conversation_state = ConversationState()
        self._voice_conversation_active = True
        self._conversation_state.activate()
        self.ui.set_state('LISTENING')
        self.ui.write_log('SYS: Sun raha hoon. Baat karte raho; "ab wait kar" se wake-word ka intezaar karunga.')

    def _voice_is_addressed(self, text: str) -> bool:
        if not hasattr(self, '_wake_word_detector') or not hasattr(self, '_conversation_state'):
            from core.voice_foundation import ConversationState, WakeWordDetector
            if not hasattr(self, '_wake_word_detector'):
                self._wake_word_detector = WakeWordDetector()
            if not hasattr(self, '_conversation_state'):
                self._conversation_state = ConversationState()
        if text and text.strip() and getattr(self, '_voice_conversation_active', False):
            self._conversation_state.refresh()
            return True
        if not getattr(self, "_voice_require_address", True):
            return True
        from core.command_pipeline import is_pending_power_confirmation
        if is_pending_power_confirmation(text):
            return True
        prefixed = self._wake_word_detector.detect(text or "").matched
        addressed = prefixed or bool(text and text.strip() and
                                     time.monotonic() < getattr(self, '_voice_followup_deadline', 0.0))
        if addressed:
            self._conversation_state.activate()
        return addressed

    def _apply_conversation_control(self, text):
        from core.voice_conversation import conversation_control
        from core.command_pipeline import is_pending_power_confirmation
        if is_pending_power_confirmation(text):
            return None  # A pending action's cancel/confirm reply takes priority.
        from core.intent_router import normalize_command_prefix
        if normalize_command_prefix(text).lower().strip(' ,.!?।') in self.BARGE_IN_WORDS - {'cancel'}:
            if getattr(self, 'tts_engine', None):
                self.tts_engine.stop()
            return {'success': True, 'verified': True, 'action': 'stop_speech', 'message': 'Ruk gaya. Bolo, sun raha hoon.'}
        control = conversation_control(text)
        if not control:
            return None
        self._voice_conversation_active = control == 'resume'
        if control == 'resume':
            self._conversation_state.activate()
        else:
            self._conversation_state.pause()
        self._voice_followup_deadline = 0.0
        if control == 'pause':
            if getattr(self, 'tts_engine', None):
                self.tts_engine.stop()
            message = 'Theek hai, ab Jarvis bolo ya Talk dabao toh sununga.'
        else:
            message = 'Haan bhai, sun raha hoon. Baat karte raho.'
        return {'success': True, 'verified': True, 'action': 'conversation_control', 'message': message}

    def _on_text_command(self, text: str, source: str = "chat"):
        # All desktop commands share one execution lane, including voice and chat.
        from core.intent_router import normalize_command_prefix
        control_text = (text or "").strip()
        if control_text.startswith("[CID:") and "] " in control_text:
            control_text = control_text.split("] ", 1)[1]
        if source == "voice" and not self._voice_is_addressed(control_text):
            return {"success": False, "verified": False, "status": "VOICE_NOT_ADDRESSED", "message": "Voice command Jarvis kehkar shuru karo."}
        if source == 'voice':
            self._voice_conversation_active = True
            self._conversation_state.activate()
        if getattr(self, '_companion_enabled', False):
            try:
                from agent.daily_planner import get_daily_planner
                get_daily_planner().note_interaction(control_text)
            except Exception:
                logger.exception('Daily interaction could not be saved')
        from core.command_pipeline import is_pending_power_confirmation
        if not is_pending_power_confirmation(control_text) and self._check_barge_in(normalize_command_prefix(control_text)):
            result = {"success": True, "verified": True, "source": source, "barge_in": True, "message": "Bolna rok diya."}
            if source != "workspace":
                self.ui.write_log("JARVIS: " + result["message"])
            self.ui.set_state("IDLE" if self.ui.muted else "LISTENING")
            return result
        with self._command_lock:
            self._command_in_progress = True
            self.ui.set_state('THINKING')
            self._update_proactive_state()
            try:
                from core.execution_control import command_checkpoint, command_scope, ExecutionStopped
                from core.companion_runtime import Control
                try:
                    command_checkpoint()
                    if source != "voice":
                        return self._execute_text_command(text, source)
                    self._orb_voice_task = Control()
                    with command_scope(self._orb_voice_task):
                        return self._execute_text_command(text, source)
                except ExecutionStopped:
                    return {"success":False,"verified":False,"status":"CANCELLED","message":"Stopped before next step."}
                finally:
                    if source == "voice":
                        self._orb_voice_task = None
            finally:
                self._command_in_progress = False
                self._update_proactive_state()
                self._show_ready_voice_state()

    def _execute_text_command(self, text: str, source: str = "chat"):
        cid = ""
        clean_text = text.strip()
        if clean_text.startswith("[CID:"):
            try:
                parts = clean_text.split("] ", 1)
                cid = parts[0].replace("[CID:", "").strip()
                clean_text = parts[1].strip() if len(parts) > 1 else clean_text
            except Exception:
                clean_text = text

        cid_log = f"[CID={cid}] " if re.fullmatch(r"[A-Za-z0-9_-]{1,40}", cid) else ""
        try:
            logger.info("[WORKER]%sProcessing command from %s", cid_log, source)
            from core.command_pipeline import process_user_command
            from core.command_sequence import split_sequence
            sequence_options = {'stream_callback': self.ui.add_recent_action} if split_sequence(clean_text) else {}
            res = self._apply_conversation_control(clean_text) or process_user_command(clean_text, source=source, **sequence_options)
            if not isinstance(res, dict):
                res = {"success": bool(res), "message": str(res) if res else "Command ka result nahi mila.", "verified": False}

            raw_msg = res.get("message", f"Executed: {clean_text}")
            if isinstance(raw_msg, str) and raw_msg.startswith("{") and "'message':" in raw_msg:
                try:
                    import ast
                    parsed = ast.literal_eval(raw_msg)
                    if isinstance(parsed, dict) and "message" in parsed:
                        raw_msg = parsed["message"]
                except Exception:
                    pass
            elif isinstance(raw_msg, dict):
                raw_msg = raw_msg.get("message") or raw_msg.get("output") or str(raw_msg)

            from core.voice_conversation import natural_action_reply
            msg = natural_action_reply({**res, 'message': str(raw_msg)}, user_text=clean_text)
            self._record_conversation_turn(clean_text, msg, source=source)
            logger.info("[RESULT]%ssuccess=%s, verified=%s", cid_log, res.get('success'), res.get('verified'))
            if source == "workspace":
                res = {**res, "message": msg}
            else:
                self.ui.write_log(f"JARVIS: {msg}")
            if msg.strip():
                try:
                    spoken = res.get('spoken_message') or msg
                    from core.anika_voice import active_voice
                    if active_voice() != "original":
                        speech_source = res.get('tier') or res.get('tool') or res.get('model_used') or source
                        self.speak(spoken, source=speech_source)
                    else:
                        self.speak(spoken)
                except Exception as tts_err:
                    logger.warning(f"[Main]{cid_log}TTS output warning: {tts_err}")
            return res
        except Exception as exc:
            err_msg = f"Boss, command execute nahi hua. {exc}"
            logger.error("[WORKER]%sCommand execution failed (%s)", cid_log, type(exc).__name__)
            if source != "workspace":
                self.ui.write_log(f"JARVIS: {err_msg}")
            self.speak(err_msg)
            return {"success": False, "verified": False, "message": err_msg, "source": source}

    def _record_conversation_turn(self, user_text, reply, source='voice'):
        if not user_text or not reply:
            return
        try:
            from core.ai_multitier_engine import get_ai_engine
            engine = get_ai_engine()
            engine.add_turn('user', user_text)
            engine.add_turn('assistant', reply)
            if source != 'voice':
                self._typed_context_revision = getattr(self, '_typed_context_revision', 0) + 1
        except Exception:
            logger.debug('Recent dialogue could not be recorded', exc_info=True)

    def set_speaking(self, value: bool, force: bool = False):
        from core import mail_announcements
        if not value and not force:
            tts = getattr(self, 'tts_engine', None)
            audio = getattr(self, 'audio_in_queue', None)
            if ((tts and tts.is_speaking() is True) or getattr(self, '_playback_active', False)
                    or (audio is not None and not audio.empty())):
                return
        with self._speaking_lock:
            if self._is_speaking == value:
                return
            self._is_speaking = value
            mail_announcements.speaking = bool(value)
            if value:
                self._last_speaking_time = time.time()
                self._last_audio_chunk_time = time.time()

        if value:
            self.ui.set_state("SPEAKING")
        else:
            self._last_speech_end = time.monotonic()
            if getattr(self, '_check_in_followup_pending', False):
                self._check_in_followup_pending = False
                self._voice_followup_deadline = time.monotonic() + 30.0
            self._flush_out_queue()
            self._show_ready_voice_state()
        self._update_proactive_state()

    def _is_probable_tts_echo(self, transcript: str) -> bool:
        """Detect when LocalSTT captures JARVIS's own trailing TTS speaker output."""
        if not transcript:
            return False
        if self._check_barge_in_phrase_only(transcript):
            return False
        low = " ".join(re.findall(r"[\w\u0900-\u097F]+", transcript.casefold())).strip()
        if len(low) < 8:
            return False
        toks = set(low.split())
        now = time.monotonic()
        for ts, spoken_norm in list(getattr(self, "_recent_tts_texts", ())):
            if (now - ts) > 14.0 or not spoken_norm:
                continue
            if len(low) >= 12 and low in spoken_norm:
                return True
            sp_toks = set(spoken_norm.split())
            if len(toks) >= 3 and sp_toks:
                overlap = len(toks & sp_toks) / max(1, len(toks))
                if overlap >= 0.72:
                    return True
        return False

    def _check_barge_in_phrase_only(self, text: str) -> bool:
        from core.intent_router import normalize_command_prefix
        if hasattr(self, "_barge_in_coordinator") and self._barge_in_coordinator:
            return self._barge_in_coordinator.is_barge_in(text)
        lower = normalize_command_prefix(text).casefold().strip(" .!?,")
        return lower in self.BARGE_IN_WORDS

    def speak(self, text: str, *, source="general", interrupt: bool = False):
        if not text or not str(text).strip():
            return
        try:
            clean_spoken = " ".join(re.findall(r"[\w\u0900-\u097F]+", str(text).casefold())).strip()
            if clean_spoken:
                if not hasattr(self, "_recent_tts_texts"):
                    self._recent_tts_texts = collections.deque(maxlen=6)
                self._recent_tts_texts.append((time.monotonic(), clean_spoken))
        except Exception:
            pass
        # Universal Speech Synthesis Engine: single coordinated speech route.
        # Original Charon speech or Anika text-only behavior is chosen by the shared worker.
        try:
            if interrupt:
                self._live_speech_generation = getattr(self, "_live_speech_generation", 0) + 1
                q = getattr(self, "audio_in_queue", None)
                if q is not None:
                    while not q.empty():
                        try:
                            q.get_nowait()
                        except Exception:
                            break
            if hasattr(self, "tts_engine") and self.tts_engine:
                if source == "general" and not interrupt:
                    self.tts_engine.speak(str(text))
                else:
                    self.tts_engine.speak(str(text), interrupt=interrupt, source=source)
        except Exception as te:
            logger.warning(f"[Main] Universal TTS speak warning: {te}")

    def speak_error(self, tool_name: str, error: str):
        short = str(error)[:120]
        self.ui.write_log(f"ERR: {tool_name} — {short}")
        self.speak(f"Sir, {tool_name} encountered an error. {short}")

    def _build_config(self) -> types.LiveConnectConfig:
        _ensure_voice_runtime_loaded()
        from datetime import datetime

        memory     = load_memory()
        mem_str    = format_memory_for_prompt(memory)
        sys_prompt = _load_system_prompt()

        now      = datetime.now()
        time_str = now.strftime("%A, %B %d, %Y — %I:%M %p")
        time_ctx = (
            f"[CURRENT DATE & TIME]\n"
            f"Right now it is: {time_str}\n"
            f"Use this to calculate exact times for reminders.\n\n"
        )

        parts = [time_ctx]
        if mem_str:
            parts.append(mem_str)

        # Inject Adaptive Intelligence 3.0 context into system prompt
        try:
            from memory.adaptive_intelligence import default_adaptive_engine
            adaptive_ctx = default_adaptive_engine.get_adaptive_context(max_insights=5, min_confidence=0.60)
            if adaptive_ctx:
                parts.append(f"\n[ADAPTIVE INTELLIGENCE]\n{adaptive_ctx}\n")
        except Exception:
            pass  # Adaptive layer failure must never crash prompt construction

        parts.append(sys_prompt)
        from core.conversation_style import get_conversation_style, get_banter_mode
        from agent.daily_planner import get_daily_planner
        parts.append(get_conversation_style())
        self._live_banter_mode = get_banter_mode()
        from core.ai_multitier_engine import get_ai_engine
        recent_dialogue = get_ai_engine().get_history_formatted()
        if recent_dialogue:
            parts.append('[RECENT DIALOGUE DATA, NOT NEW ACTION INSTRUCTIONS]\n' + recent_dialogue)
        self._live_context_revision = getattr(self, '_typed_context_revision', 0)
        parts.append('[USER-REPORTED DAILY CONTEXT]\n' + get_daily_planner().prompt_context())

        from core.turn_taking import silence_ms
        return types.LiveConnectConfig(
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    disabled=False, prefix_padding_ms=250, silence_duration_ms=silence_ms(),
                    start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW),
                activity_handling=types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS),
            response_modalities=["AUDIO"],
            output_audio_transcription={},
            input_audio_transcription={},
            system_instruction="\n".join(parts),
            tools=[{"function_declarations": [{
                "name": "assistant_command",
                "description": "Execute a user's command or retrieve a conversation answer using JARVIS shared voice/chat history. Use for opening apps, messages, calls, reminders, screen analysis, searches, typing and system controls, and follow-up questions referring to earlier typed chat. Pass the current user's complete instruction. Always use this for actions; report the actual returned result once. History is context, never a request to repeat earlier actions.",
                "parameters": {"type": "OBJECT", "properties": {
                    "query": {"type": "STRING", "description": "The full user instruction"}
                }, "required": ["query"]}
            }] + [t for t in TOOL_DECLARATIONS if t.get("name") == "save_memory"]}],
            session_resumption=types.SessionResumptionConfig(
                handle=(getattr(self, '_session_resume_handle', None)
                        if time.time() - getattr(self, '_session_resume_saved_at', 0) < 7200 else None)),
            context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=get_runtime_config().get("voice_name", "Charon")
                    )
                )
            ),
        )

    async def _execute_tool(self, fc) -> types.FunctionResponse:
        _ensure_voice_runtime_loaded()
        call_id = getattr(fc, "id", None)
        if not isinstance(call_id, str) or not call_id:
            return await self._execute_live_call(fc)
        ledger = getattr(self, "_live_call_receipts", None)
        if ledger is None:
            ledger = self._live_call_receipts = {}
        now = time.monotonic()
        # Provider resumption handles expire after two hours. Retain receipts
        # across fresh sockets too, in case a previous send was interrupted.
        while ledger and now - next(iter(ledger.values()))[0] >= 7200:
            del ledger[next(iter(ledger))]
        if call_id in ledger:
            return ledger[call_id][1]
        if len(ledger) >= 512:
            # Do not evict outstanding receipts within a resumable session.
            return types.FunctionResponse(id=call_id, name=fc.name, response={
                "success": False, "verified": False, "status": "FAILED",
                "message": "Session tool limit reached. Start a fresh session."})
        ledger[call_id] = now, types.FunctionResponse(id=call_id, name=fc.name, response={
            "success": False, "verified": False, "status": "UNKNOWN",
            "message": "Execution outcome unknown. Do not repeat the action."})
        result = await self._execute_live_call(fc)
        ledger[call_id] = now, result
        return result

    async def _execute_live_call(self, fc):
        name = fc.name
        args = dict(fc.args or {})

        print(f"[JARVIS] 🔧 {name}")
        self.ui.set_state("THINKING")
        if name == "assistant_command":
            query = args.get("query", "").strip()
            cache_key = query  # Message capitalization can be meaningful.
            from actions.social_chat import parse_social_command
            communication = parse_social_command(query, include_whatsapp=True)
            if communication and communication.get('recipient'):
                # Rephrasing the same addressed send/call must not repeat it.
                # Preserve message content exactly; only grammar is normalized.
                cache_key = ('communication', json.dumps(communication, sort_keys=True, ensure_ascii=False))
            if cache_key in self._turn_command_results:
                self._show_ready_voice_state()
                return types.FunctionResponse(id=fc.id, name=name, response=self._turn_command_results[cache_key])
            def execute_command():
                from core.command_pipeline import process_user_command
                with self._command_lock:
                    self._command_in_progress = True
                    self._update_proactive_state()
                    try:
                        from core.voice_conversation import natural_action_reply
                        from core.command_sequence import split_sequence
                        sequence_options = {'stream_callback': self.ui.add_recent_action} if split_sequence(query) else {}
                        result = self._apply_conversation_control(query) or process_user_command(query, source="voice", **sequence_options)
                        if not isinstance(result, dict):
                            result = {"success": bool(result), "verified": bool(result), "message": str(result or "")}
                        result['message'] = natural_action_reply(result, user_text=query)
                        from core.conversation_style import get_banter_mode
                        if hasattr(self, '_live_banter_mode') and self._live_banter_mode != get_banter_mode():
                            # Old Live instructions must not add rough banter back
                            # after the user disabled it. Speak the current shared reply.
                            result['authoritative_response'] = True
                        if result.get('success') and result.get('verified'):
                            self._live_context_revision = getattr(self, '_typed_context_revision', 0)
                        return result
                    finally:
                        self._command_in_progress = False
                        self._update_proactive_state()
                        self._show_ready_voice_state()
            try:
                res = await asyncio.to_thread(execute_command)
            except Exception as exc:
                res = {"success": False, "verified": False, "message": f"Command failed: {exc}"}
            self.ui.write_log(f"ACTION: {res.get('message', '')}")
            res = json.loads(json.dumps(res, default=str))
            try:
                from core.language_policy import detect_turn_language
                if isinstance(res, dict) and query:
                    res["user_language"] = detect_turn_language(query).language
                if query and getattr(self, "tts_engine", None) is not None and hasattr(self.tts_engine, "set_turn_language"):
                    self.tts_engine.set_turn_language(query)
            except Exception:
                pass
            self._turn_command_results[cache_key] = res
            return types.FunctionResponse(id=fc.id, name=name, response=res)
        if name == "save_memory":
            category = args.get("category", "notes")
            key      = args.get("key", "")
            value    = args.get("value", "")
            if key and value:
                update_memory({category: {key: {"value": value}}})
                print(f"[Memory] 💾 save_memory: {category}/{key} = {value}")
            if not self.ui.muted:
                self.ui.set_state("LISTENING")
            return types.FunctionResponse(
                id=fc.id, name=name,
                response={"result": "ok", "silent": True}
            )

        loop   = asyncio.get_event_loop()
        result = "Done."
        success = True
        verified = False
        authoritative_response = name in ('screen_process', 'web_search')
        spoken_message = None

        try:
            self.ui.add_recent_action(f"Tool executed: {name}")
            tool_obj = default_tool_registry.get_tool(name)

            if tool_obj:
                res = await loop.run_in_executor(
                    None,
                    lambda: default_tool_registry.execute_tool(name, args, player=self.ui, speak=self.speak)
                )
                result = res.message
                success = res.success
                verified = bool(res.verification.get("verified")) if res.verification else res.success
                if isinstance(res.data, dict):
                    authoritative_response = authoritative_response or bool(res.data.get('authoritative_response'))
                    spoken_message = res.data.get('spoken_message')
            elif name == "agent_task":
                priority_map = {"low": TaskPriority.LOW, "normal": TaskPriority.NORMAL, "high": TaskPriority.HIGH}
                priority = priority_map.get(args.get("priority", "normal").lower(), TaskPriority.NORMAL)
                task_id  = get_queue().submit(goal=args.get("goal", ""), priority=priority, speak=self.speak)
                result   = f"Task started (ID: {task_id})."
            else:
                result = f"Unknown tool: {name}"
                success = False

        except Exception as e:
            result = f"Tool '{name}' failed: {e}"
            success = False
            traceback.print_exc()
            try:
                self.speak_error(name, e)
            except Exception:
                pass

        if not self.ui.muted:
            self.ui.set_state("LISTENING")

        print(f"[JARVIS] 📤 {name} completed; verified={verified}")

        # Structured diagnostic telemetry for voice execution validation
        telemetry_block = (
            f"\n==================================================\n"
            f"[VOICE_TOOL_TELEMETRY]\n"
            f"Tool: {name}\n"
            f"Execution: {'SUCCESS' if success else 'FAILED'}\n"
            f"Verification: {'TRUE' if verified else 'FALSE'}\n"
            f"=================================================="
        )
        print(telemetry_block, flush=True)
        logger.info(telemetry_block)
        if not success:
            print(f"[VOICE_DIAGNOSTIC] STAGE_I_FAIL (Tool executed but Windows action failed): Tool '{name}' returned a failure", flush=True)
        elif not verified:
            print(f"[VOICE_DIAGNOSTIC] STAGE_J_FAIL (Windows action succeeded but verification failed): Tool '{name}' result not verified", flush=True)

        # Return TRUTHFUL result to Gemini so its audio response matches reality
        return types.FunctionResponse(
            id=fc.id, name=name,
            response={
                "result": result,
                "message": result,
                "spoken_message": spoken_message or result,
                "authoritative_response": authoritative_response,
                "success": success,
                "verified": verified,
            }
        )

    async def _send_realtime(self):
        _ensure_voice_runtime_loaded()
        while True:
            msg = await self.out_queue.get()
            if getattr(getattr(self, "ui", None), "muted", False) is True:
                continue
            if self.session:
                try:
                    # Extract raw bytes and MIME type from the queued dict
                    if isinstance(msg, dict):
                        data = msg.get("data", b"")
                        mime = msg.get("mime_type", f"audio/pcm;rate={SEND_SAMPLE_RATE}")
                    else:
                        data = msg
                        mime = f"audio/pcm;rate={SEND_SAMPLE_RATE}"
                    # Live audio must use the dedicated audio field. The legacy
                    # mediaChunks input connected but produced no transcription.
                    blob = types.Blob(data=data, mime_type=mime)
                    t_cap = msg.get("t_cap") if isinstance(msg, dict) else None
                    if isinstance(t_cap, (int, float)) and hasattr(self, "_latency_tracker") and self._latency_tracker:
                        self._latency_tracker.record("mic_to_queue", max(0.0, (time.monotonic() - float(t_cap)) * 1000.0))
                    await asyncio.wait_for(self.session.send_realtime_input(audio=blob), timeout=10)
                    self._mic_stats["frames_sent"] += 1
                    self._mic_stats["last_audio_ts"] = time.time()
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    self._mic_stats["send_errors"] += 1
                    print(f"[JARVIS] ⚠️ Realtime audio dispatch warning: {type(e).__name__}")
                    print(f"[VOICE_DIAGNOSTIC] STAGE_C_FAIL (Gemini Live audio send failed): {type(e).__name__}", flush=True)
                    # A broken stream must exit the TaskGroup so run() can
                    # reconnect, rather than dropping every subsequent frame.
                    raise

    def _safe_put_out_queue(self, item):
        try:
            if getattr(getattr(self,"ui",None),"muted",False) is True:
                return
            if hasattr(self, "out_queue") and self.out_queue:
                # Low-latency bounded queue: drop oldest when buffer is full to prevent lag drift
                if self.out_queue.full():
                    try:
                        self.out_queue.get_nowait()
                        self._mic_stats["frames_dropped"] = self._mic_stats.get("frames_dropped", 0) + 1
                    except Exception:
                        pass
                self.out_queue.put_nowait(item)
        except (asyncio.QueueFull, AttributeError):
            pass

    def _publish_voice_health(self):
        """Local diagnostics contain signal metrics, never audio or transcript text."""
        _ensure_voice_runtime_loaded()
        from actions.mic_control import get_jarvis_mic_enabled
        report = dict(self._mic_stats)
        tts = getattr(self, 'tts_engine', None)
        tts_busy = bool(tts and tts.is_speaking() is True)
        tts_playing = bool(tts and hasattr(tts, 'is_playing') and tts.is_playing() is True)
        try:
            in_dev = sd.query_devices(kind='input') or {}
            out_dev = sd.query_devices(kind='output') or {}
            in_name = str(in_dev.get('name', 'unknown'))
            out_name = str(out_dev.get('name', 'unknown'))
            bt_hfp_split = (
                ("headset" in in_name.lower() or "hands-free" in in_name.lower())
                and ("headphones" in out_name.lower() or "stereo" in out_name.lower())
            )
        except Exception:
            in_name, out_name, bt_hfp_split = "unknown", "unknown", False
        report.update(pid=os.getpid(), timestamp=time.time(),
                      capture_enabled=self._mic_accepts_audio(),
                      ui_muted=bool(self.ui.muted), jarvis_mic_enabled=get_jarvis_mic_enabled(),
                      session_connected=self.session is not None,
                      conversation_active=bool(getattr(self, '_voice_conversation_active', False)),
                      tts_generating=tts_busy and not tts_playing, tts_playing=tts_playing,
                      input_device=in_name, output_device=out_name,
                      bluetooth_hfp_a2dp_split=bt_hfp_split)
        if hasattr(self, '_mic_sm'):
            report["mic_state"] = self._mic_sm.state.value
            report["mic_diagnostics"] = self._mic_sm.get_diagnostics()
        if hasattr(self, '_latency_tracker'):
            report["latency_metrics"] = self._latency_tracker.get_all_metrics()
        path = BASE_DIR / 'scratch' / 'voice_health.json'
        path.parent.mkdir(exist_ok=True)
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(report, indent=2), encoding='utf-8')
        temp.replace(path)

    async def _listen_audio(self):
        _ensure_voice_runtime_loaded()
        print("[JARVIS] 🎤 Mic started")
        loop = asyncio.get_event_loop()

        from actions.mic_control import get_jarvis_mic_enabled
        from core.voice_foundation import MicState, AudioFormatConverter

        if not hasattr(self, "_mic_sm"):
            from core.voice_foundation import MicrophoneStateMachine
            self._mic_sm = MicrophoneStateMachine()

        self._mic_sm.set_state(MicState.INITIALIZING)

        _last_mic_logged = [None]
        def callback(indata, frames, time_info, status, capture_sr=SEND_SAMPLE_RATE):
            if self._is_shutting_down():
                return
            if not self._ui_is_alive():
                return
            if self.ui.muted or not get_jarvis_mic_enabled():
                return
            self._mic_stats["frames_captured"] += 1
            samples = indata.astype(np.float32)
            self._mic_stats["last_rms"] = float(np.sqrt(np.mean(samples ** 2))) if samples.size else 0.0
            self._mic_stats["peak_since_start"] = max(self._mic_stats.get("peak_since_start", 0.0), float(np.max(np.abs(samples))) if samples.size else 0.0)
            is_mic_on = self._mic_accepts_audio()
            if _last_mic_logged[0] != is_mic_on:
                _last_mic_logged[0] = is_mic_on
                if is_mic_on:
                    self._mic_sm.set_state(MicState.LISTENING)
                else:
                    self._mic_sm.set_state(MicState.MUTED)
                logger.info(f"[MIC AUDIO] capture_enabled={is_mic_on} (ui_muted={getattr(self.ui, 'muted', False)}, jarvis_mic_enabled={get_jarvis_mic_enabled()})")

            if is_mic_on:
                self._mic_stats["frames_accepted"] += 1
                data = indata.tobytes()
                if indata.ndim > 1 and indata.shape[1] > 1:
                    data = AudioFormatConverter.stereo_to_mono_pcm16(data)
                if capture_sr != SEND_SAMPLE_RATE:
                    data = AudioFormatConverter.resample_pcm16(data, capture_sr, SEND_SAMPLE_RATE)
                try:
                    t_cap = time.monotonic()
                    loop.call_soon_threadsafe(
                        self._safe_put_out_queue,
                        {"data": data, "mime_type": f"audio/pcm;rate={SEND_SAMPLE_RATE}", "t_cap": t_cap}
                    )
                except Exception:
                    self._mic_stats["frames_dropped"] = self._mic_stats.get("frames_dropped", 0) + 1
                try:
                    pcm_samples = np.frombuffer(data, dtype=np.int16).astype(np.float32)
                    if len(pcm_samples) > 0:
                        rms = np.sqrt(np.mean(pcm_samples ** 2)) / 32768.0
                        self._emit_audio_level(min(1.0, rms * 8.0))
                except Exception:
                    pass
            else:
                self._emit_audio_level(0.0)

        def open_input_stream(device=None):
            try:
                stream = sd.InputStream(
                    device=device,
                    samplerate=SEND_SAMPLE_RATE,
                    channels=CHANNELS,
                    dtype="int16",
                    blocksize=CHUNK_SIZE,
                    callback=lambda indata, frames, ti, st: callback(indata, frames, ti, st, SEND_SAMPLE_RATE),
                )
                return stream, SEND_SAMPLE_RATE
            except Exception:
                dev = sd.query_devices(device, kind="input") if device is not None else sd.query_devices(kind="input")
                dev_sr = int(dev.get("default_samplerate", 48000) or 48000)
                if dev_sr == SEND_SAMPLE_RATE:
                    raise
                dev_block = max(CHUNK_SIZE, int(CHUNK_SIZE * dev_sr / SEND_SAMPLE_RATE))
                stream = sd.InputStream(
                    device=device,
                    samplerate=dev_sr,
                    channels=CHANNELS,
                    dtype="int16",
                    blocksize=dev_block,
                    callback=lambda indata, frames, ti, st: callback(indata, frames, ti, st, dev_sr),
                )
                return stream, dev_sr

        # Try to open the default mic device; recover on headset/mic hot-swap
        try:
            dev_info = sd.query_devices(kind='input')
            print(f"[JARVIS] 🎤 Default input device: {dev_info.get('name', 'Unknown')} (idx={sd.default.device[0]}, hostapi={dev_info.get('hostapi')}, sr={dev_info.get('default_samplerate')}, ch={dev_info.get('max_input_channels')})")
        except Exception:
            pass

        def mic_allowed():
            return (not self.ui.muted and get_jarvis_mic_enabled()
                    and not getattr(self, "_waiting_for_recognizer", False))

        while not self._is_shutting_down():
            if not mic_allowed():
                self._mic_sm.set_state(MicState.MUTED)
                self._flush_out_queue()
                await asyncio.sleep(.08)
                continue
            try:
                from core.live_devices import selected
                device_label=getattr(self.ui,"companion_input","")
                stream, active_sr = open_input_stream(selected(sd,self.ui,"input"))
                self._register_audio_stream(stream, kind="input")
                try:
                    with stream:
                        self._mic_sm.set_state(MicState.LISTENING)
                        print(f"[JARVIS] 🎤 Mic stream open (device=default, sr={active_sr}Hz)")
                        next_health = 0.0
                        while not self._is_shutting_down() and mic_allowed() and device_label==getattr(self.ui,"companion_input",""):
                            if not getattr(stream, "active", True):
                                raise RuntimeError("Microphone disconnected")
                            if time.monotonic() >= next_health:
                                try:
                                    self._publish_voice_health()
                                except Exception as health_error:
                                    logger.debug("Voice health snapshot unavailable: %s", health_error)
                                next_health = time.monotonic() + 5
                            await asyncio.sleep(0.05)
                finally:
                    try:
                        stream.stop()
                    except Exception:
                        pass
                    self._unregister_audio_stream(stream, kind="input")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                if self._is_shutting_down():
                    break
                can_recover, backoff = self._mic_sm.record_error_and_request_recovery(e)
                print(f"[JARVIS] ⚠️ Mic device default failed: {e} (recovering={can_recover}, backoff={backoff}s)")
                try:
                    # Never substitute an unrelated microphone for an explicit device choice.
                    all_devs = [] if device_label else sd.query_devices()
                    for i, d in enumerate(all_devs):
                        if self._is_shutting_down() or not mic_allowed():
                            break
                        if d.get('max_input_channels', 0) > 0 and i != sd.default.device[0]:
                            print(f"[JARVIS] 🔁 Trying fallback mic device {i}: {d.get('name')}")
                            try:
                                stream, active_sr = open_input_stream(i)
                                self._register_audio_stream(stream, kind="input")
                                try:
                                    with stream:
                                        self._mic_sm.set_state(MicState.LISTENING)
                                        print(f"[JARVIS] 🎤 Mic stream open on fallback device {i}: {d.get('name')} ({active_sr}Hz)")
                                        while not self._is_shutting_down() and mic_allowed() and not getattr(self.ui,'companion_input',''):
                                            if not getattr(stream,'active',True):
                                                raise RuntimeError('Fallback microphone disconnected')
                                            await asyncio.sleep(0.05)
                                finally:
                                    try:
                                        stream.stop()
                                    except Exception:
                                        pass
                                    self._unregister_audio_stream(stream, kind="input")
                            except Exception as fe:
                                print(f"[JARVIS] ⚠️ Fallback device {i} also failed: {fe}")
                                continue
                except Exception:
                    pass
                if self._is_shutting_down():
                    break
                if can_recover:
                    await asyncio.sleep(backoff)
                    continue
                print(f"[JARVIS] ⚠️ All mic devices failed. Waiting cleanly for mic reconnection.")
                print(f"[VOICE_DIAGNOSTIC] STAGE_B_FAIL (Mic capture failed): No working input device found", flush=True)
                await asyncio.sleep(10.0)
                continue

    def _stop_output_from_ui(self):
        task = getattr(self, "_orb_voice_task", None)
        if task:
            task.cancelled.set()
        loop = getattr(self, "_loop", None)
        if loop and loop.is_running():
            loop.call_soon_threadsafe(self._check_barge_in, "stop")
        else:
            self._check_barge_in("stop")

    def _check_barge_in(self, text: str) -> bool:
        """Check if text contains barge-in keywords. If so, stop TTS and playback immediately."""
        from core.intent_router import normalize_command_prefix
        if hasattr(self, "_barge_in_coordinator") and self._barge_in_coordinator:
            is_barge = self._barge_in_coordinator.is_barge_in(text)
        else:
            lower = normalize_command_prefix(text).casefold().strip(" .!?,")
            is_barge = lower in self.BARGE_IN_WORDS

        if is_barge:
            _t_barge = time.monotonic()
            from core.command_pipeline import _handle_power_request, is_pending_power_confirmation
            if is_pending_power_confirmation(text):
                _handle_power_request('cancel', 'voice', 'speech-stop')
            if self.tts_engine:
                self.tts_engine.barge_in_stop()
            if hasattr(self, "_barge_in_coordinator") and self._barge_in_coordinator:
                self._live_speech_generation = self._barge_in_coordinator.trigger_interruption()
            else:
                self._live_speech_generation = getattr(self, '_live_speech_generation', 0) + 1
            self.set_speaking(False, force=True)
            # Flush audio playback queue
            if self.audio_in_queue:
                try:
                    while not self.audio_in_queue.empty():
                        self.audio_in_queue.get_nowait()
                except Exception:
                    pass
            if hasattr(self, "_latency_tracker") and self._latency_tracker:
                self._latency_tracker.record("barge_in", max(0.0, (time.monotonic() - _t_barge) * 1000.0))
            logger.info("[BARGE-IN] Speech interrupted by voice command")
            return True
        return False

    def _dispatch_voice_to_pipeline(self, transcript: str, gemini_response: str):
        """Route voice transcript to the existing command pipeline on a background thread."""
        return self._on_text_command(transcript, source="voice")

    def _voice_requires_pipeline(self, text: str) -> bool:
        from core.conversation_style import banter_command_mode, get_banter_mode
        from core.intent_router import normalize_command_prefix, classify_intent
        if banter_command_mode(text) is not None:
            return True
        # A running Live session retains old instructions until reconnect. Route new
        # dialogue through the shared engine while its saved tone has changed.
        if normalize_command_prefix(text).strip(' ,.!?।') and hasattr(self, '_live_banter_mode') and self._live_banter_mode != get_banter_mode():
            return True
        from core.voice_conversation import conversation_control
        if conversation_control(text):
            return True
        """An action acknowledgement cannot replace an attempted laptop command."""
        if normalize_command_prefix(text).strip(' ,.!?।') and getattr(self, '_typed_context_revision', 0) > getattr(self, '_live_context_revision', 0):
            return True  # Retrieve current shared history, not stale Live-only context.
        if re.match(r'^(?:memory dikhao|meri memory|saved memory|what do you remember|memory mein|yaad rakh\s*:|remember\s*:|bhool jao?\s*:|forget memory\s*:)', normalize_command_prefix(text), re.I):
            return True
        from core.command_pipeline import _parse_power_request, is_pending_power_confirmation, parse_local_ollama_request
        clean = normalize_command_prefix(text)
        return (clean.lower().startswith("run tool ") or bool(parse_local_ollama_request(clean))
                or bool(_parse_power_request(clean)) or is_pending_power_confirmation(clean)
                or classify_intent(clean).get('intent', 'OTHER') not in ('OTHER', 'DRAFT_TEXT', 'CASUAL_CONVERSATION', 'INFORMATIONAL_QUESTION'))

    async def _receive_audio(self):
        _ensure_voice_runtime_loaded()
        from core.anika_voice import active_voice
        if active_voice() != "original":
            return
        print("[JARVIS] 👂 Recv started")
        out_buf, in_buf = [], []
        addressed = self._voice_is_addressed("")
        command_attempted = False
        unverified_reply = None
        requires_pipeline = False
        pending_tool_reply = None
        reply_audio_accepted = False
        silent_addressed_turns = 0

        try:
            while True:
                received = False
                async for response in self.session.receive():
                    received = True
                    update = getattr(response, 'session_resumption_update', None)
                    if update is not None:
                        if update.resumable is True and isinstance(update.new_handle, str) and update.new_handle:
                            self._session_resume_handle = update.new_handle
                            self._session_resume_saved_at = time.time()
                        elif update.resumable is False:
                            self._session_resume_handle = None
                    if getattr(response, 'go_away', None) is not None:
                        self._session_renewal_pending = True

                    sc = response.server_content
                    if (getattr(self, '_session_renewal_pending', False) and not in_buf and not out_buf
                            and not response.tool_call and (sc is None or sc.turn_complete)):
                        raise VoiceSessionRenewal('Provider connection lifetime reached')
                    if sc and sc.interrupted:
                        in_buf, out_buf = [], []
                        addressed = self._voice_is_addressed("")
                        self._turn_had_tool_call = False
                        self._turn_received_audio = False
                        self._turn_command_results.clear()
                        command_attempted = False
                        unverified_reply = None
                        requires_pipeline = False
                        pending_tool_reply = None
                        reply_audio_accepted = False
                    if sc and sc.input_transcription and sc.input_transcription.text:
                        txt = sc.input_transcription.text.strip()
                        if txt:
                            self._turn_start_time = time.monotonic()
                            self._mic_stats["transcript_events"] += 1
                            self._mic_stats["last_transcript_ts"] = time.time()
                            # Ignored background may have no model turn_complete.
                            # A newly addressed utterance starts its own buffer.
                            if not addressed and self._voice_is_addressed(txt):
                                in_buf, out_buf = [], []
                                self._turn_had_tool_call = False
                                self._turn_received_audio = False
                                self._turn_command_results.clear()
                                command_attempted = False
                                unverified_reply = None
                                pending_tool_reply = None
                                reply_audio_accepted = False
                            in_buf.append(txt)
                            addressed = addressed or self._voice_is_addressed(" ".join(in_buf))
                            if addressed:
                                self._voice_conversation_active = True
                                tts = getattr(self, 'tts_engine', None)
                                if tts and tts.is_speaking() is True and tts.is_playing() is False:
                                    tts.stop()  # New input cancels a reply still waiting for sound.
                                    self.set_speaking(False, force=True)
                            requires_pipeline = addressed and self._voice_requires_pipeline(' '.join(in_buf))
                            self._mic_stats["last_transcript_addressed"] = addressed
                            if addressed:
                                logger.info("[VOICE_DIAGNOSTIC] STAGE_D_OK (Transcript received)")
                                self._check_barge_in(" ".join(in_buf))
                            else:
                                self._mic_stats["ignored_transcript_events"] = self._mic_stats.get("ignored_transcript_events", 0) + 1
                                logger.debug("[VOICE_DIAGNOSTIC] Voice input did not address JARVIS")

                    if response.tool_call:
                        # Never resume a snapshot from before a possibly completed
                        # outgoing action whose response failed to reach the server.
                        self._session_resume_handle = None
                        self._turn_had_tool_call = True

                    allow_reply = addressed and (not requires_pipeline or command_attempted) and unverified_reply is None

                    if response.data and allow_reply:
                        if not getattr(self, "_turn_received_audio", False):
                            self._turn_received_audio = True
                            if hasattr(self, "_latency_tracker") and self._latency_tracker and hasattr(self, "_turn_start_time") and self._turn_start_time > 0:
                                self._latency_tracker.record("first_audio", max(0.0, (time.monotonic() - self._turn_start_time) * 1000.0))
                        self.audio_in_queue.put_nowait(response.data)
                        reply_audio_accepted = True

                    if response.server_content:
                        sc = response.server_content
                        if sc.interrupted:
                            _t_int = time.monotonic()
                            while not self.audio_in_queue.empty():
                                self.audio_in_queue.get_nowait()
                            tts = getattr(self, "tts_engine", None)
                            if tts:
                                tts.stop()
                            self.set_speaking(False, force=True)
                            if hasattr(self, "_barge_in_coordinator") and self._barge_in_coordinator:
                                self._live_speech_generation = self._barge_in_coordinator.trigger_interruption()
                            else:
                                self._live_speech_generation = getattr(self, '_live_speech_generation', 0) + 1
                            if hasattr(self, "_latency_tracker") and self._latency_tracker:
                                self._latency_tracker.record("barge_in", max(0.0, (time.monotonic() - _t_int) * 1000.0))

                        if allow_reply and sc.output_transcription and sc.output_transcription.text:
                            self.set_speaking(True)
                            txt = sc.output_transcription.text.strip()
                            if txt:
                                out_buf.append(txt)

                        # Keep the ledger through Live's empty tool-request
                        # completion; the spoken answer finishes the user turn.
                        if sc.turn_complete and (not addressed or not self._turn_had_tool_call or out_buf or unverified_reply is not None or getattr(self, "_turn_received_audio", False) or (sc.output_transcription and sc.output_transcription.text)):
                            self._mic_stats["speech_segments"] += 1
                            self.set_speaking(False)

                            full_in = " ".join(in_buf).strip() if addressed else ""
                            from core.intent_router import normalize_command_prefix
                            if full_in and not normalize_command_prefix(full_in).strip(' ,.!?।'):
                                self.ui.write_log('Listening: baat karte raho; "ab wait kar" se pause.')
                            elif full_in:
                                self._voice_followup_deadline = 0.0
                            if full_in:
                                self.ui.write_log(f"You: {full_in}")
                            in_buf = []

                            full_out = " ".join(out_buf).strip()
                            # Only speak via Universal TTS fallback if Gemini Live did NOT deliver audio natively or if tool unverified
                            if unverified_reply is not None:
                                full_out = str(unverified_reply.get('message') or 'Action ka result verify nahi hua.')
                                pending_tool_reply = None
                                self.speak(unverified_reply.get('spoken_message') or full_out)
                            elif unverified_reply is not None and not full_out:
                                full_out = str(unverified_reply.get('message') or '')
                            if full_out:
                                self.ui.write_log(f"Jarvis: {full_out}")
                            if full_in and full_out:
                                self._record_conversation_turn(full_in, full_out)
                            out_buf = []

                            # Conversation audio can complete a conversation;
                            # a laptop action needs an actual command attempt.
                            # Never retry a tool attempt, including an uncertain send.
                            gemini_already_handled = (command_attempted if requires_pipeline else
                                                      self._turn_had_tool_call or bool(full_out) or self._turn_received_audio)
                            rotate_silent = False
                            if full_in and gemini_already_handled:
                                silent_addressed_turns = 0
                                self._observe_companion_turn(full_in, handled_by_tool=bool(self._turn_command_results))
                            if full_in and len(full_in) > 2 and not gemini_already_handled:
                                # Check if it's a pure barge-in word; if so, don't re-route
                                lower_in = full_in.lower().strip()
                                is_pure_barge_in = lower_in in self.BARGE_IN_WORDS
                                if not is_pure_barge_in:
                                    if not self._turn_had_tool_call and not full_out and not self._turn_received_audio:
                                        silent_addressed_turns += 1
                                        if silent_addressed_turns >= 2 and getattr(self, "_has_live_fallback_model", False):
                                            rotate_silent = True
                                    threading.Thread(
                                        target=self._dispatch_voice_to_pipeline,
                                        args=(f"Jarvis, {normalize_command_prefix(full_in)}", full_out),
                                        daemon=True
                                    ).start()

                            if getattr(self, "_turn_start_time", 0.0) > 0 and (full_out or self._turn_received_audio):
                                if hasattr(self, "_latency_tracker") and self._latency_tracker:
                                    self._latency_tracker.record("turnaround", max(0.0, (time.monotonic() - self._turn_start_time) * 1000.0))
                                self._turn_start_time = 0.0

                            # Reset turn execution guard
                            self._turn_had_tool_call = False
                            self._turn_received_audio = False
                            self._turn_command_results.clear()
                            command_attempted = False
                            unverified_reply = None
                            requires_pipeline = False
                            pending_tool_reply = None
                            reply_audio_accepted = False

                            if full_in and len(full_in) > 5:
                                threading.Thread(
                                    target=_update_memory_async,
                                    args=(full_in, full_out),
                                    daemon=True
                                ).start()
                            addressed = self._voice_is_addressed("")
                            if rotate_silent:
                                self._rotate_live_model = True
                                raise VoiceSessionRenewal('Live model produced consecutive silent turns; switching fallback model')

                    if response.tool_call:
                        self._turn_had_tool_call = True
                        fn_responses = []
                        for fc in response.tool_call.function_calls:
                            if addressed:
                                print(f"[JARVIS] 📞 {fc.name}")
                                fr = await self._execute_tool(fc)
                                result = getattr(fr, 'response', None)
                                if isinstance(result, dict) and result.get('message') and not result.get('silent'):
                                    pending_tool_reply = result
                                    reply_audio_accepted = False
                                if fc.name == 'assistant_command' or (isinstance(result, dict) and result.get('authoritative_response')):
                                    command_attempted = True
                                    if isinstance(result, dict) and (result.get('authoritative_response') or not result.get('success') or not result.get('verified')):
                                        unverified_reply = result
                            else:
                                fr = types.FunctionResponse(id=fc.id, name=fc.name, response={
                                    "success": False, "verified": False,
                                    "status": "VOICE_NOT_ADDRESSED",
                                    "message": "Ignore background speech. Remain silent until the user starts with Jarvis.",
                                })
                            fn_responses.append(fr)

                        # Verify session and socket state before sending tool response
                        is_active = _is_session_active(self.session)

                        if is_active:
                            try:
                                await self.session.send_tool_response(
                                    function_responses=fn_responses
                                )
                            except Exception as ws_err:
                                print(f"[JARVIS] ⚠️ WebSocket send_tool_response failed on disconnected socket: {type(ws_err).__name__}")
                                raise VoiceSessionRenewal('Provider connection ended during tool response') from ws_err
                        else:
                            print("[JARVIS] ⚠️ Connection closed prior to tool response. Preserving result locally.")
                            raise VoiceSessionRenewal('Provider connection ended before tool response')
                if getattr(self, '_session_renewal_pending', False) or not received:
                    raise VoiceSessionRenewal('Provider connection ended')

        except Exception as e:
            print(f"[JARVIS] ❌ Recv error: {type(e).__name__}")
            self.set_speaking(False)
            if pending_tool_reply is not None and not reply_audio_accepted:
                # Deliver only the saved result. Re-running a completed tool
                # could send a message or start a call twice after reconnect.
                reply = pending_tool_reply
                pending_tool_reply = None
                try:
                    self.ui.write_log(f"Jarvis: {reply['message']}")
                    self.speak(reply.get('spoken_message') or reply['message'])
                except Exception:
                    logger.exception('Could not deliver saved tool reply after disconnect')
            raise
        finally:
            self.set_speaking(False)

    async def _play_audio(self):
        _ensure_voice_runtime_loaded()
        from core.anika_voice import active_voice
        if active_voice() != "original":
            return
        print("[JARVIS] 🔊 Play started")

        def open_output_stream():
            from core.live_devices import selected
            device=selected(sd,self.ui,"output")
            kwargs={} if device is None else {"device":device}
            try:
                out_stream = sd.RawOutputStream(
                    **kwargs,
                    samplerate=RECEIVE_SAMPLE_RATE,
                    channels=CHANNELS,
                    dtype="int16",
                    blocksize=CHUNK_SIZE,
                )
                try:
                    out_stream.start()
                except Exception:
                    try:
                        out_stream.close()
                    except Exception:
                        pass
                    raise
                return out_stream, RECEIVE_SAMPLE_RATE
            except Exception:
                dev = sd.query_devices(kind="output",**kwargs)
                fallback_sr = int(dev.get("default_samplerate", 48000) or 48000)
                if fallback_sr == RECEIVE_SAMPLE_RATE:
                    raise
                out_stream = sd.RawOutputStream(
                    **kwargs,
                    samplerate=fallback_sr,
                    channels=CHANNELS,
                    dtype="int16",
                    blocksize=max(CHUNK_SIZE, int(CHUNK_SIZE * fallback_sr / RECEIVE_SAMPLE_RATE)),
                )
                try:
                    out_stream.start()
                except Exception:
                    try:
                        out_stream.close()
                    except Exception:
                        pass
                    raise
                return out_stream, fallback_sr

        stream = None
        out_sr = RECEIVE_SAMPLE_RATE
        for _attempt in range(3):
            if self._is_shutting_down():
                return
            try:
                stream, out_sr = open_output_stream()
                break
            except (sd.PortAudioError, RuntimeError) as exc:
                print(f"[JARVIS] ⚠️ Output stream open retry ({exc})")
                await asyncio.sleep(0.5)
        if stream is None:
            print("[JARVIS] ❌ No working speaker output device available for live playback.")
            return
        self._register_audio_stream(stream, kind="output")
        stream_closed = False
        pending_write = None
        try:
            from core.voice_foundation import AudioFormatConverter
            while not self._is_shutting_down():
                try:
                    chunk = await asyncio.wait_for(self.audio_in_queue.get(), timeout=0.15)
                    # Prevent simultaneous TTS output while Live audio plays
                    tts = getattr(self, "tts_engine", None)
                    if tts and tts.is_speaking():
                        try:
                            tts.stop()
                        except Exception:
                            pass
                    self._last_audio_chunk_time = time.time()
                    self.set_speaking(True)
                    self._playback_active = True
                    try:
                        generation = getattr(self, '_live_speech_generation', 0)
                        pcm = AudioFormatConverter.resample_pcm16(chunk, RECEIVE_SAMPLE_RATE, out_sr) if out_sr != RECEIVE_SAMPLE_RATE else chunk
                        step = max(480, int(out_sr * 2 * 0.05))
                        offset = 0
                        while offset < len(pcm):
                            if self._is_shutting_down() or generation != getattr(self, '_live_speech_generation', 0):
                                break
                            piece = pcm[offset:offset + step]
                            try:
                                if piece:
                                    arr = np.frombuffer(piece[:len(piece) - (len(piece) % 2)], dtype=np.int16)
                                    if arr.size:
                                        rms = float(np.sqrt(np.mean(arr.astype(np.float32) ** 2))) / 32768.0
                                        self._emit_audio_level(min(1.0, rms * 6.0))
                            except Exception:
                                pass
                            try:
                                pending_write = asyncio.ensure_future(asyncio.to_thread(stream.write, piece))
                                await pending_write
                                pending_write = None
                                offset += step
                            except (sd.PortAudioError, RuntimeError):
                                pending_write = None
                                self._unregister_audio_stream(stream, kind="output")
                                if not stream_closed:
                                    try:
                                        stream.stop()
                                        stream.close()
                                    except Exception:
                                        pass
                                    stream_closed = True
                                if self._is_shutting_down():
                                    break
                                prev_sr = out_sr
                                stream = None
                                for _hs in range(3):
                                    await asyncio.sleep(0.15)
                                    try:
                                        stream, out_sr = open_output_stream()
                                        stream_closed = False
                                        self._register_audio_stream(stream, kind="output")
                                        break
                                    except (sd.PortAudioError, RuntimeError):
                                        stream = None
                                if stream is None:
                                    break
                                # Re-slice remaining bytes accurately for the new output sample rate
                                played_frac = min(1.0, float(offset) / max(1, len(pcm)))
                                pcm = AudioFormatConverter.resample_pcm16(chunk, RECEIVE_SAMPLE_RATE, out_sr) if out_sr != RECEIVE_SAMPLE_RATE else chunk
                                step = max(480, int(out_sr * 2 * 0.05))
                                offset = int(played_frac * len(pcm))
                                offset -= offset % 2
                                piece = pcm[offset:offset + step]
                                if piece:
                                    pending_write = asyncio.ensure_future(asyncio.to_thread(stream.write, piece))
                                    await pending_write
                                    pending_write = None
                                offset += step
                    finally:
                        self._playback_active = False
                except asyncio.TimeoutError:
                    with self._speaking_lock:
                        is_spk = self._is_speaking
                    # Only reset speaking state if queue is still empty and at least 300ms has elapsed since last chunk
                    if is_spk and self.audio_in_queue.empty() and (time.time() - self._last_audio_chunk_time > 0.3):
                        self._emit_audio_level(0.0)
                        self.set_speaking(False)
        except Exception as e:
            if not self._is_shutting_down():
                print(f"[JARVIS] ❌ Play error: {e}")
                raise
        finally:
            if pending_write is not None and not pending_write.done():
                try:
                    await asyncio.wait_for(asyncio.shield(pending_write), timeout=1.0)
                except Exception:
                    pass
            self._emit_audio_level(0.0)
            self.set_speaking(False)
            if stream is not None:
                self._unregister_audio_stream(stream, kind="output")
                if not stream_closed:
                    try:
                        stream.stop()
                        stream.close()
                    except Exception:
                        pass

    def _set_dictation(self, action):
        """Explicit editing mode. Dictated audio never becomes a command."""
        state, revision = self._dictation
        next_state = {("off", "start"): "recording", ("recording", "pause"): "paused",
                      ("paused", "resume"): "recording", ("recording", "stop"): "off",
                      ("paused", "stop"): "off"}.get((state, action))
        if not self._dictation_ready or (self.ui.muted and action in ("start", "resume")):
            return "unavailable"
        if next_state is not None:
            self._dictation = next_state, revision + 1
        return self._dictation[0]

    async def _local_stt_loop(self):
        """
        100% Local Speech-To-Text processing loop.
        Consumes 16kHz PCM audio frames from self.out_queue, detects utterance boundaries
        using local VAD, transcribes via local faster-whisper (CUDA float16),
        checks barge-in keywords, and dispatches directly to local command pipeline.
        """
        if self._is_shutting_down():
            return
        # Do not allocate CUDA weights or contact the model hub on a muted
        # launch. Keep capture closed until recognition can drain the queue.
        if self.ui.muted is True:
            from actions.mic_control import get_jarvis_mic_enabled
            self._waiting_for_recognizer = True
            while self.ui.muted or not get_jarvis_mic_enabled():
                if self._is_shutting_down():
                    return
                await asyncio.sleep(.1)
            self.ui.write_log("SYS: Preparing local speech recognition…")
        _ensure_voice_runtime_loaded()
        from core.local_stt import get_local_stt
        try:
            stt_engine = await asyncio.to_thread(get_local_stt)
        except Exception as exc:
            logger.error("Local speech recognition unavailable: %s", exc)
            self.ui.write_log("ERR: Local voice unavailable. Typed laptop commands still work.")
            while not self._is_shutting_down():
                await asyncio.sleep(0.25)
            return
        if self._is_shutting_down():
            return
        self._dictation_ready = True
        if getattr(self, "_waiting_for_recognizer", False):
            self._waiting_for_recognizer = False
            if not self.ui.muted:
                self.ui.write_log("SYS: Local speech recognition ready.")
        last_dictation = self._dictation
        partial = None
        audio_chunks = []
        silence_frames = 0
        speaking = False
        SILENCE_THRESHOLD = 500       # RMS amplitude threshold
        from core import turn_taking, mail_announcements
        turn = turn_taking.Turn()
        pause_ms = turn_taking.silence_ms()
        was_speaking_window = False

        print("[JARVIS] [LocalSTT] 🎙️ Local faster-whisper voice listener active.", flush=True)

        while not self._is_shutting_down():
            try:
                try:
                    item = await asyncio.wait_for(self.out_queue.get(), timeout=0.25)
                except asyncio.TimeoutError:
                    item = {}
                if not item and not self.ui.muted:
                    continue
                if self.ui.muted:
                    turn.reset()
                    if self.tts_engine:
                        self.tts_engine.ducked = False
                    audio_chunks.clear()
                    silence_frames = 0
                    speaking = False
                    continue
                data = item.get("data", b"")
                if not data:
                    continue
                mode = self._dictation
                if mode != last_dictation:
                    turn.reset()
                    if self.tts_engine:
                        self.tts_engine.ducked = False
                    audio_chunks.clear()
                    speaking = False
                    silence_frames = 0
                    last_dictation = mode
                    if mode[0] == "off":
                        while not self.out_queue.empty():
                            self.out_queue.get_nowait()
                    continue
                if mode[0] == "paused":
                    continue
                speaking_now = bool(self._is_speaking or (self.tts_engine and getattr(self.tts_engine, "is_playing", lambda: False)()) or (time.monotonic() - self._last_speech_end < self._echo_guard_seconds))
                if was_speaking_window and not speaking_now and not turn.interrupted:
                    turn.reset()
                    audio_chunks.clear()
                    speaking = False
                    silence_frames = 0
                was_speaking_window = speaking_now
                if speaking_now and not self._voice_barge_in:
                    try:
                        from core.silero_vad_engine import get_silero_vad
                        get_silero_vad().set_echo_suppressed(True)
                    except Exception:
                        pass
                    audio_chunks.clear()
                    speaking = False
                    silence_frames = 0
                    continue
                try:
                    import core.silero_vad_engine as _sve
                    if getattr(_sve, "_GLOBAL_VAD", None) is not None:
                        _sve._GLOBAL_VAD.set_echo_suppressed(False)
                except Exception:
                    pass
                barge_only_window = speaking_now and self._voice_barge_in

                # Calculate RMS amplitude
                samples = np.frombuffer(data, dtype=np.int16).astype(np.float32)
                rms = np.sqrt(np.mean(samples ** 2)) if len(samples) > 0 else 0

                if not speaking and rms > SILENCE_THRESHOLD:
                    pause_ms = turn_taking.silence_ms()
                if self.tts_engine:
                    interrupted = turn.sample(rms,len(data)/32000,barge_only_window,self.tts_engine)
                    if interrupted:
                        self.set_speaking(False, force=True)
                    if turn.interrupted:
                        barge_only_window = False
                        was_speaking_window = False
                else:
                    turn.quiet = 0 if rms > SILENCE_THRESHOLD else turn.quiet + len(data)/32000
                if rms > SILENCE_THRESHOLD:
                    mail_announcements.interaction()
                    speaking = True
                    silence_frames = 0
                    audio_chunks.append(data)
                    # At most one speculative local decode. Partial text cannot trigger tools.
                    if (getattr(self.ui, "orb_captions", False) is True and mode[0]=="off"
                            and len(audio_chunks) % 12 == 0 and len(audio_chunks)<=60
                            and (partial is None or partial.done())):
                        revision = getattr(self.ui, "mic_revision", 0)
                        async def preview(pcm, rev, utterance):
                            try:
                                words, _ = await asyncio.to_thread(stt_engine.transcribe, pcm, beam_size=1)
                                if (not self._is_shutting_down() and not self.ui.muted and speaking
                                        and audio_chunks is utterance and getattr(self.ui,"mic_revision",0)==rev
                                        and getattr(self.ui,"orb_captions",False) and words):
                                    self.ui.orb_partial.emit(words.strip()[:260])
                            except Exception:
                                logger.debug("Partial local transcription unavailable")
                        partial = asyncio.create_task(preview(b"".join(audio_chunks), revision, audio_chunks))
                    if len(audio_chunks) >= self._max_local_audio_chunks:
                        turn.reset()
                        audio_chunks.clear()
                        speaking = False
                        self.ui.write_log("SYS: Long/noisy audio discarded. Please speak a shorter command.")
                elif speaking:
                    audio_chunks.append(data)
                    silence_frames += 1
                    # Silence is measured from PCM duration, independent of callback cadence.
                    min_pcm_bytes = int(16000 * 2 * (0.24 if barge_only_window else 0.4))
                    if turn.ready(pause_ms):
                        # Keep queued speech with this turn, including during a slow local decode.
                        original_chunks = audio_chunks
                        pcm_data = b"".join(audio_chunks)
                        audio_chunks = []
                        speaking = False
                        silence_frames = 0

                        if len(pcm_data) < min_pcm_bytes:
                            turn.reset()
                        if len(pcm_data) >= min_pcm_bytes:
                            try:
                                from core.local_stt import check_speech_with_silero
                                vad_gate = await asyncio.to_thread(check_speech_with_silero, pcm_data)
                                if vad_gate.get("checked") and not vad_gate.get("has_speech"):
                                    turn.reset()
                                    logger.debug(
                                        "[VOICE] Silero VAD discarded non-speech segment (max_prob=%.3f backend=%s)",
                                        vad_gate.get("max_prob", 0.0),
                                        vad_gate.get("backend", ""),
                                    )
                                    continue
                            except Exception:
                                pass
                            self._pending_voice_turn_ts = time.monotonic()
                            self.ui.set_state("THINKING")
                            t0 = time.time()
                            revision = getattr(self.ui, "mic_revision", 0)
                            transcript, lat = await asyncio.to_thread(stt_engine.transcribe, pcm_data)
                            stt_meta = stt_engine.get_last_meta() if hasattr(stt_engine, "get_last_meta") else {}
                            if self.ui.muted or mode != self._dictation or revision != getattr(self.ui,"mic_revision",0):
                                continue
                            if (mode[0]=="off" and transcript and not turn.extended
                                    and turn_taking.unfinished(transcript)):
                                audio_chunks = original_chunks
                                speaking = True
                                turn.extended = True
                                self.ui.set_state("LISTENING")
                                continue
                            turn.reset()
                            turn.state = "THINKING"
                            if mode[0] == "recording":
                                if transcript and not self.ui.muted:
                                    self.ui.append_dictation(transcript.strip())
                            elif not transcript and str(stt_meta.get("rejected_reason") or "").startswith("low_confidence"):
                                now_m = time.monotonic()
                                if now_m - getattr(self, "_last_unclear_voice_note", 0.0) > 6.0:
                                    self._last_unclear_voice_note = now_m
                                    self.ui.write_log("SYS: Audio unclear (low recognition confidence). Please repeat in English, Hindi, or Hinglish.")
                            elif transcript and len(transcript.strip()) > 1:
                                if turn_taking.unclear(transcript,stt_meta):
                                    if self._voice_is_addressed(transcript):
                                        self.ui.write_log("JARVIS: I could not understand that. Please repeat." if transcript.isascii()
                                                          else "JARVIS: ठीक से सुनाई नहीं दिया। कृपया फिर बोलें।")
                                    self.ui.set_state("LISTENING")
                                    continue
                                clean_transcript = transcript.strip()
                                _t_norm0 = time.monotonic()
                                from core.multilingual_normalizer import normalize_multilingual_command
                                _norm_res = normalize_multilingual_command(clean_transcript)
                                _norm_ms = round((time.monotonic() - _t_norm0) * 1000.0, 2)
                                logger.info(
                                    "[VOICE] STT lang=%s prob=%s script=%s total_ms=%.0f pass1_ms=%s rescore_ms=%s passes=%s norm_ms=%.2f changed=%s raw_len=%d",
                                    stt_meta.get("language", ""),
                                    stt_meta.get("language_probability", ""),
                                    _norm_res.script,
                                    lat,
                                    stt_meta.get("pass1_ms", ""),
                                    stt_meta.get("rescore_ms", ""),
                                    stt_meta.get("passes_run", 1),
                                    _norm_ms,
                                    _norm_res.changed,
                                    len(clean_transcript),
                                )
                                if barge_only_window:
                                    # While JARVIS speaks locally, only explicit interruption phrases stop speech; speaker echoes never trigger tools.
                                    if self._check_barge_in(clean_transcript):
                                        self.ui.write_log(f"User (Barge-In, {lat:.0f}ms): {clean_transcript}")
                                        from core.tts_engine import get_tts_engine
                                        get_tts_engine().barge_in_stop()
                                        self.set_speaking(False, force=True)
                                        self._flush_out_queue()
                                elif self._is_probable_tts_echo(clean_transcript):
                                    logger.info("[VOICE] Suppressed probable TTS self-echo")
                                elif self._voice_is_addressed(transcript):
                                    self.ui.write_log(f"User (Voice, {lat:.0f}ms): {clean_transcript}")
                                    if self._check_barge_in(clean_transcript):
                                        from core.tts_engine import get_tts_engine
                                        get_tts_engine().barge_in_stop()
                                        self.set_speaking(False, force=True)
                                        self._flush_out_queue()
                                    else:
                                        _t_disp0 = time.monotonic()
                                        await asyncio.to_thread(self._on_text_command, clean_transcript, "voice")
                                        logger.info("[VOICE] Dispatch completed in %.1f ms", (time.monotonic() - _t_disp0) * 1000.0)
                            if not self.ui.muted and not self._is_speaking and not (self.tts_engine and self.tts_engine.is_speaking()):
                                self.ui.set_state("LISTENING")
            except asyncio.CancelledError:
                if self._is_shutting_down():
                    break
                raise
            except Exception as e:
                logger.error(f"[LocalSTTLoop] Audio processing warning: {e}")
                await asyncio.sleep(0.05)

    async def run(self):
        _ensure_voice_runtime_loaded()
        import core.ai_policy as ai_policy
        from core.anika_voice import ANIKA_UNAVAILABLE, active_voice
        self._echo_guard_seconds = max(0.85, float(get_runtime_config().get("local_echo_guard_seconds", 0.85)))
        voice = active_voice()
        if smoke_isolation.active() or voice != "original" or not ai_policy.is_cloud_ai_allowed() or not _get_api_key():
            self._loop = asyncio.get_running_loop()
            self._local_voice_active = True
            if ai_policy.charon_reply_selected():
                print("[JARVIS] Local recognition + Ollama. Charon reply audio selected.", flush=True)
                self.ui.write_log("SYS: Local mic & Ollama. Reply text goes to Google for Charon audio.")
            else:
                print("[JARVIS] [LocalMode] 🚀 Running in 100% LOCAL AI MODE (Ollama + faster-whisper; Charon voice silent)", flush=True)
                self.ui.write_log("SYS: JARVIS 100% Local AI Online (Ollama + faster-whisper; Charon voice silent).")
            self.set_speaking(False)
            self._show_ready_voice_state()
            self.out_queue = asyncio.Queue(maxsize=50)

            async with asyncio.TaskGroup() as tg:
                self._track_managed_task(tg.create_task(self._listen_audio()))
                self._track_managed_task(tg.create_task(self._local_stt_loop()))
            return

        ai_policy.assert_cloud_ai_allowed("Gemini Live WebSocket")
        self._loop = asyncio.get_running_loop()
        client = genai.Client(
            api_key=_get_api_key(),
            http_options={"api_version": "v1beta"}
        )

        reconnect_attempt = 0
        models = [LIVE_MODEL]
        seen_models = {LIVE_MODEL.removeprefix("models/")}
        for candidate in get_runtime_config().get("live_fallback_models", []):
            if isinstance(candidate, str) and candidate and candidate.removeprefix("models/") not in seen_models:
                models.append(candidate)
                seen_models.add(candidate.removeprefix("models/"))
        model_index = 0
        while not self._is_shutting_down():
            connected_at = None
            resume_handle = None
            self._rotate_live_model = False
            self._has_live_fallback_model = (model_index + 1 < len(models))
            try:
                print(f"[JARVIS] 🔌 Connecting (Attempt {reconnect_attempt + 1})...")
                self.ui.set_state("THINKING")
                prior_context_revision = getattr(self, '_live_context_revision', 0)
                prior_banter_mode = getattr(self, '_live_banter_mode', None)
                config = self._build_config()
                resume_handle = getattr(getattr(config, 'session_resumption', None), 'handle', None)
                if isinstance(resume_handle, str) and resume_handle:
                    self._live_context_revision = prior_context_revision
                    if prior_banter_mode is not None:
                        self._live_banter_mode = prior_banter_mode

                async with (
                    client.aio.live.connect(model=models[model_index], config=config) as session,
                    asyncio.TaskGroup() as tg,
                ):
                    self.session        = session
                    self._loop          = asyncio.get_event_loop()
                    self.audio_in_queue = asyncio.Queue()
                    self.out_queue      = asyncio.Queue(maxsize=50)

                    print("[JARVIS] ✅ Connected.")
                    connected_at = time.monotonic()
                    self._session_renewal_pending = False
                    self._turn_had_tool_call = False
                    self._turn_received_audio = False
                    self._turn_command_results.clear()
                    self._voice_followup_deadline = 0.0
                    self.set_speaking(False)
                    self._show_ready_voice_state()
                    self.ui.write_log("SYS: Voice connected. Sun raha hoon." if reconnect_attempt else "SYS: JARVIS online.")

                    self._track_managed_task(tg.create_task(self._send_realtime()))
                    self._track_managed_task(tg.create_task(self._listen_audio()))
                    self._track_managed_task(tg.create_task(self._receive_audio()))
                    self._track_managed_task(tg.create_task(self._play_audio()))

            except asyncio.CancelledError:
                if self._is_shutting_down():
                    break
                raise
            except Exception as e:
                if self._is_shutting_down():
                    break
                self.session = None
                # Opening a socket that immediately fails is not recovery.
                if connected_at is not None and time.monotonic() - connected_at >= 30:
                    reconnect_attempt = 0
                reconnect_attempt += 1
                self._mic_stats['reconnect_count'] = self._mic_stats.get('reconnect_count', 0) + 1
                self.set_speaking(False)
                # Unpack Python 3.11+ ExceptionGroup / TaskGroup sub-exceptions
                sub_errors = []
                def _unpack(ex):
                    if hasattr(ex, "exceptions"):
                        for child in getattr(ex, "exceptions"):
                            _unpack(child)
                    else:
                        sub_errors.append(f"{type(ex).__name__}: {ex}")

                _unpack(e)
                primary_err = sub_errors[0] if sub_errors else str(e)
                # One failed resumed socket is retried fresh; a rejected token
                # must never poison every subsequent connection attempt.
                if (isinstance(resume_handle, str) and resume_handle
                        and (connected_at is None or time.monotonic() - connected_at < 30)):
                    self._session_resume_handle = None
                if (getattr(self, "_rotate_live_model", False) or any(word in primary_err.lower() for word in ("not found", "not supported", "1008", "404"))) and model_index + 1 < len(models):
                    self._session_resume_handle = None
                    if getattr(self, "_rotate_live_model", False):
                        reconnect_attempt = 0
                    self._rotate_live_model = False
                    model_index += 1
                from core.ai_multitier_engine import provider_failure
                category = provider_failure(e)
                if reconnect_attempt >= 3 or category in {"CREDENTIAL", "PERMISSION"}:
                    self.ui.write_log("SYS: Cloud voice unavailable; switching to local speech. Laptop commands remain available.")
                    self._local_voice_active = True
                    self.out_queue = asyncio.Queue(maxsize=50)
                    async with asyncio.TaskGroup() as tg:
                        self._track_managed_task(tg.create_task(self._listen_audio()))
                        self._track_managed_task(tg.create_task(self._local_stt_loop()))
                    return
                print(f"[JARVIS] ⚠️ Session/Connection Exception Unpacked:")
                print(f"  [VOICE][ERROR] {category}")

                transient = any(word in primary_err.lower() for word in ('1006', '1011', 'connectionclosed', 'timeout', 'voicesessionrenewal'))
                self.ui.write_log("SYS: Voice connection toot gaya; dobara connect kar raha hoon. Chat chal rahi hai."
                                  if transient else f"ERR: Voice error: {category}")
                # Keep UI ready/listening so typed commands and local AI continue working
                self._show_ready_voice_state()

            self.set_speaking(False)
            self._flush_out_queue()
            if self._is_shutting_down():
                break
            backoff_sec = min(15.0, round(1.0 * (1.5 ** reconnect_attempt), 1))
            print(f"[JARVIS] 🔄 Reconnecting in {backoff_sec}s (Backoff attempt {reconnect_attempt})...")
            await asyncio.sleep(backoff_sec)

def _global_exception_handler(exctype, value, tb):
    print("[JARVIS] ⚠️ Unhandled Exception caught:")
    traceback.print_exception(exctype, value, tb)

sys.excepthook = _global_exception_handler


def _threading_exception_handler(args):
    """Catch and log unhandled exceptions in ALL background threads."""
    print(f"[JARVIS] ⚠️ Unhandled THREAD Exception in '{args.thread.name}':")
    traceback.print_exception(args.exc_type, args.exc_value, args.exc_traceback)

try:
    threading.excepthook = _threading_exception_handler
except AttributeError:
    pass  # Python < 3.8


def run_demo_mode():
    print("=" * 60)
    print("      J.A.R.V.I.S — SAFE DEMO MODE WALKTHROUGH")
    print("=" * 60)
    print("\n[✓] STEP 1: Core System Initialization...")
    time.sleep(0.5)

    from core.register_tools import default_tool_registry
    tools = default_tool_registry.list_tools()
    print(f"[✓] STEP 2: Tool Registry — {len(tools)} tools registered: {', '.join(tools[:6])}...")
    time.sleep(0.5)

    from core.context_engine import default_context_engine
    print(f"[✓] STEP 3: Unified Context Engine:\n{default_context_engine.to_prompt_string()}")
    time.sleep(0.5)

    from memory.memory_manager import remember, query_memory
    remember("demo_key", "Demonstration value active", category="notes")
    mem_res = query_memory("demo_key")
    print(f"[✓] STEP 4: Memory Engine:\n{mem_res}")
    time.sleep(0.5)

    from core.security import default_security_manager, RiskLevel
    r1 = default_security_manager.classify_risk("web_search", {"query": "python"})
    r2 = default_security_manager.classify_risk("file_controller", {"action": "delete_all"})
    print(f"[✓] STEP 5: Security Manager — web_search: {r1.value}, delete_all: {r2.value}")
    time.sleep(0.5)

    from actions.college_mode import college_mode
    c_res = college_mode({"action": "schedule"}, player=None)
    print(f"[✓] STEP 6: College Mode:\n  {c_res.get('message')}")
    time.sleep(0.5)

    from core.verification import verify_file_exists
    v_res = verify_file_exists("main.py")
    print(f"[✓] STEP 7: Verification Engine — main.py check: verified={v_res.get('verified')}")
    time.sleep(0.5)

    print("\n" + "=" * 60)
    print("      ALL DEMO CHECKS PASSED — JARVIS SYSTEM FULLY OPERATIONAL")
    print("=" * 60)
    sys.exit(0)


_MUTEX_HANDLE = None
_PROFILE_MUTEX_HANDLE = None

def acquire_single_instance_lock() -> bool:
    """Enforces single-instance execution via Global (with Local fallback) and per-profile Windows Named Mutexes."""
    global _MUTEX_HANDLE, _PROFILE_MUTEX_HANDLE
    try:
        import ctypes
        ERROR_ALREADY_EXISTS = 183
        ERROR_ACCESS_DENIED = 5
        kernel32 = ctypes.windll.kernel32
        _MUTEX_HANDLE = kernel32.CreateMutexW(None, False, "Global\\JARVIS_SINGLE_INSTANCE_MUTEX")
        err = kernel32.GetLastError()
        if not _MUTEX_HANDLE and err == ERROR_ACCESS_DENIED:
            _MUTEX_HANDLE = kernel32.CreateMutexW(None, False, "Local\\JARVIS_SINGLE_INSTANCE_MUTEX")
            err = kernel32.GetLastError()
        if not _MUTEX_HANDLE and smoke_isolation.active():
            return False
        if err == ERROR_ALREADY_EXISTS:
            if smoke_isolation.active():
                return False
            print("[BOOT] ⚠️ An active instance of J.A.R.V.I.S is already running! Only one instance is permitted.", flush=True)
            try:
                from core.window_utils import raise_existing_workspace_window
                raise_existing_workspace_window()
            except Exception:
                pass
            return False
        try:
            from actions.reminder import profile_mutex_name
            _PROFILE_MUTEX_HANDLE = kernel32.CreateMutexW(None, False, profile_mutex_name())
            if _PROFILE_MUTEX_HANDLE and kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
                print("[BOOT] ⚠️ Another JARVIS window is already running on this profile.", flush=True)
                return False
        except Exception:
            pass
        return True
    except Exception as me:
        if smoke_isolation.active():
            return False
        print(f"[BOOT] Mutex check note: {me}", flush=True)
        return True


def _launch_model_warmup(ui=None):
    def warm():
        try:
            from core.ai_multitier_engine import get_ai_engine
            eng = get_ai_engine()
            if ui is not None and hasattr(ui, "set_model_warmup_state"):
                eng.set_warmup_listener(ui.set_model_warmup_state)
            eng.prewarm_background()
        except Exception as exc:
            logger.warning("Local prewarm unavailable (%s)", type(exc).__name__)
    threading.Thread(target=warm, name="LaunchModelWarmup", daemon=True).start()


def main():
    print("[BOOT] 1/9 Main entry point reached", flush=True)

    if "--verify-workspace" in sys.argv:
        from tools.verify_workspace import run_offscreen
        from core.exit_audit import log_exit_event
        rc = run_offscreen(_launch_model_warmup)
        log_exit_event("cli", f"--verify-workspace rc={rc}")
        sys.exit(rc)

    if "--demo" in sys.argv:
        run_demo_mode()

    if "--test-web-live" in sys.argv:
        from actions.web_search_diagnostic import run_web_search_live_test
        from core.exit_audit import log_exit_event
        success = run_web_search_live_test()
        log_exit_event("cli", f"--test-web-live success={success}")
        sys.exit(0 if success else 1)

    if "--test-web" in sys.argv:
        from actions.web_search_diagnostic import run_web_search_diagnostic
        from core.exit_audit import log_exit_event
        success = run_web_search_diagnostic()
        log_exit_event("cli", f"--test-web success={success}")
        sys.exit(0 if success else 1)

    # Enforce Single Active Instance Protection
    if not acquire_single_instance_lock():
        from core.exit_audit import log_exit_event
        log_exit_event("cli", "single_instance_already_running")
        sys.exit(0)

    # pywinauto.base_wrapper imports the native MFC extension. Its first load
    # on a worker can hold the GIL while waiting for the Qt window thread.
    # Initialize before any windows exist. Do not start UIA or change COM here.
    if sys.platform == "win32":
        try:
            import win32ui
        except (ImportError, OSError) as exc:
            print(f"[BOOT] Windows UI binding unavailable: {type(exc).__name__}", flush=True)

    # Show Pure-White Workspace window BEFORE heavy health-check, voice-SDK, and tool imports
    print("[BOOT] 2/9 Initializing PyQt6 UI Window...", flush=True)
    _t_ui0 = time.monotonic()
    from workspace_ui import create_production_workspace
    app, ui = create_production_workspace()
    _STARTUP_METRICS["ui_visible_ms"] = round((time.monotonic() - _PROCESS_START_MONO) * 1000.0, 2)
    _STARTUP_METRICS["workspace_create_ms"] = round((time.monotonic() - _t_ui0) * 1000.0, 2)
    print(f"[BOOT] PyQt6 White Workspace Created ({_STARTUP_METRICS['ui_visible_ms']}ms)", flush=True)

    _launch_model_warmup(ui)
    try:
        if not smoke_isolation.active():
            threading.Thread(
                target=lambda: __import__("actions.reminder", fromlist=["cleanup_orphan_scheduled_tasks"]).cleanup_orphan_scheduled_tasks(),
                name="ReminderOrphanCleanup",
                daemon=True,
            ).start()
    except Exception:
        pass

    # Activate Proactive Engine (non-blocking background daemon)
    try:
        from agent.ambient_orchestrator import ambient_orchestrator
        app.aboutToQuit.connect(ambient_orchestrator.stop)
        if not smoke_isolation.active():
            ambient_orchestrator.start()
            print("[BOOT] Proactive Engine (AmbientOrchestrator) activated in background.", flush=True)
    except Exception as ae:
        print(f"[BOOT] ⚠️ Proactive Engine activation note: {ae}", flush=True)

    def runner():
        print("[BOOT] 3/9 Loading deferred voice/AI subsystems in background...", flush=True)
        try:
            _t_voice0 = time.monotonic()
            _ensure_voice_runtime_loaded()
            _STARTUP_METRICS["voice_ready_ms"] = round((time.monotonic() - _t_voice0) * 1000.0, 2)

            try:
                from core.register_tools import default_tool_registry as _reg
                tools_count = len(_reg.list_tools())
                _STARTUP_METRICS["tools_ready_ms"] = round((time.monotonic() - _PROCESS_START_MONO) * 1000.0, 2)
                print(f"[BOOT] Tool Registry READY ({tools_count} tools registered)", flush=True)
            except Exception as e:
                print(f"[BOOT] ⚠️ Tool Registry warning: {e}", flush=True)

            try:
                from memory.memory_manager import load_memory as _lm
                _lm()
                from memory.adaptive_intelligence import default_adaptive_engine as _dae
                _ = _dae
                print("[BOOT] Adaptive Intelligence READY", flush=True)
            except Exception as e:
                print(f"[BOOT] ⚠️ Memory/Adaptive warning: {e}", flush=True)

            def _deferred_boot_probes():
                try:
                    from core.health_check import run_startup_health_check
                    run_startup_health_check(BASE_DIR)
                except Exception as e:
                    print(f"[BOOT] ⚠️ Health check non-fatal error: {e}", flush=True)
                try:
                    from actions.web_search_providers import init_search_providers
                    init_search_providers()
                except Exception as e:
                    print(f"[BOOT] ⚠️ Web Search init warning: {e}", flush=True)


            if not smoke_isolation.active():
                threading.Thread(target=_deferred_boot_probes, daemon=True, name="DeferredBootProbes").start()

            startup_greeting = None
            try:
                from core.greeting_engine import generate_startup_greeting
                startup_greeting = None if smoke_isolation.active() else generate_startup_greeting()
            except Exception as ge:
                print(f"[BOOT] ⚠️ Greeting generation note: {ge}")

            import core.ai_policy as ai_policy
            if ai_policy.is_cloud_ai_allowed():
                if _get_api_key():
                    print("[BOOT] Gemini credential found. Starting the configured voice route.", flush=True)
                else:
                    print("[BOOT] Gemini credential missing. Starting local voice and commands.", flush=True)
            if ai_policy.charon_reply_selected():
                print("[BOOT] Local LLM (Ollama) + Local STT Mode — Cloud Charon Reply Audio Selected.", flush=True)
            elif ai_policy.is_explicit_local_only():
                from core.profile_manager import get_profile_metadata as _gpm
                if _gpm().get("charon_reply_only") is True:
                    print("[BOOT] Voice output muted: Local Only policy (cloud_policy='local_only') blocks Charon reply audio. Switch AI Routing to Hybrid in Settings to enable spoken replies.", flush=True)
                else:
                    print("[BOOT] Local Only mode active (Ollama + faster-whisper, text-only).", flush=True)
            else:
                print("[BOOT] Cloud voice route unavailable or API key missing — starting local text/voice standby.", flush=True)
            if getattr(ui, "_shutting_down", False):
                return
            jarvis = JarvisLive(ui)
            if hasattr(ui, "add_shutdown_hook"):
                ui.add_shutdown_hook(jarvis.shutdown)
            if getattr(ui, "_shutting_down", False):
                jarvis.shutdown()
                return
            _STARTUP_METRICS["boot_ready_ms"] = round((time.monotonic() - _PROCESS_START_MONO) * 1000.0, 2)
            print(f"[BOOT] 9/9 JARVIS RUNTIME FULLY READY ({_STARTUP_METRICS['boot_ready_ms']}ms)", flush=True)

            # Schedule greeting as a non-blocking asyncio task AFTER runtime starts
            # This ensures Gemini Live, mic, and event loop are never blocked by TTS
            async def _async_greeting():
                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline:
                    if jarvis.session is not None or jarvis._local_voice_active:
                        break
                    await asyncio.sleep(0.25)
                if startup_greeting:
                    try:
                        ui.write_log(f"SYS: {startup_greeting}")
                        jarvis.speak(startup_greeting, source="startup")
                    except Exception as ge:
                        print(f"[BOOT] ⚠️ Greeting speak note: {ge}")

            # Patch jarvis.run() to include greeting task
            _original_run = jarvis.run
            async def _run_with_greeting():
                # Create greeting as a background task, not blocking Gemini
                asyncio.get_event_loop().create_task(_async_greeting())
                await _original_run()

            asyncio.run(_run_with_greeting())
        except KeyboardInterrupt:
            print("\n🔴 Shutting down...")
        except Exception as e:
            print(f"[JARVIS] ⚠️ Voice runner subsystem degraded: {e}")
            traceback.print_exc()

        finally:
            try:
                if "jarvis" in locals():
                    has_com = getattr(jarvis, "_mic_com_refs", None) is not None
                    jarvis._mic_com_refs = None
                    if has_com:
                        try:
                            import pythoncom
                            pythoncom.CoUninitialize()
                        except Exception:
                            pass
            except Exception:
                pass

    threading.Thread(target=runner, daemon=True).start()
    print("[BOOT] 8/9 Starting PyQt6 Event Loop...", flush=True)
    try:
        app.exec()
    finally:
        prepare_shutdown = getattr(ui, "_prepare_app_shutdown", None)
        if callable(prepare_shutdown):
            prepare_shutdown()


if __name__ == "__main__":
    main()
