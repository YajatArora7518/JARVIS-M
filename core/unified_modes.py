"""core/unified_modes.py
Approved 5-mode organizational aggregation over existing JARVIS capabilities.

Modes (organizational only — adds zero new unapproved capabilities):
  - WRITE    : Dictation, typing, Notepad writing, document drafting, email Reply Studio
  - ASK      : AI conversation, general Q&A, coding assistance, information retrieval
  - SEE      : Screen analysis, OCR, webcam observation, visual guidance
  - ACT      : Desktop/window control, app launching, browser & WhatsApp/social actions
  - ORGANIZE : College intelligence, reminders, calendar, tasks, workflows, notes
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class UnifiedMode:
    mode_id: str
    label: str
    tagline: str
    sample_prompt: str
    tools: Tuple[str, ...]
    intents: Tuple[str, ...]
    default_action_tab: int


UNIFIED_MODES: Tuple[UnifiedMode, ...] = (
    UnifiedMode(
        mode_id="WRITE",
        label="Write",
        tagline="Dictation, Notepad typing, documents & email drafts",
        sample_prompt="Open Notepad and write a concise leave application to my principal",
        tools=("notes_manager", "file_processor", "study_document"),
        intents=("TYPING", "NOTEPAD_WRITE", "DRAFT_TEXT", "NOTES", "MAIL_INTELLIGENCE"),
        default_action_tab=0,
    ),
    UnifiedMode(
        mode_id="ASK",
        label="Ask",
        tagline="Conversation, coding help, web search & deep research",
        sample_prompt="Explain Python asyncio event loop concisely",
        tools=("web_search", "fetch_webpage", "code_helper", "dev_agent", "system_info", "assistant_access"),
        intents=(
            "CASUAL_CONVERSATION", "INFORMATIONAL_QUESTION", "CAPABILITY_QUERY",
            "WEB_SEARCH", "GOOGLE_SEARCH", "DEEP_RESEARCH", "CODING_WORKSPACE", "COMPUTATION",
        ),
        default_action_tab=1,
    ),
    UnifiedMode(
        mode_id="SEE",
        label="See",
        tagline="Screen analysis, OCR, webcam & visual guidance",
        sample_prompt="Analyze what is currently visible on my screen",
        tools=("visual_agent", "camera_control"),
        intents=("SCREEN_ANALYSIS", "VISUAL_AGENT", "SCREENSHOT", "AWARENESS_QUERY"),
        default_action_tab=0,
    ),
    UnifiedMode(
        mode_id="ACT",
        label="Act",
        tagline="Windows control, apps, browser, WhatsApp & services",
        sample_prompt="Open Chrome",
        tools=(
            "open_app", "windows_system_controller", "windows_service_control",
            "file_controller", "create_script", "run_script", "mic_control",
            "browser_control", "chrome_profile", "youtube_video",
            "whatsapp", "discord", "social_chat", "contact_directory",
        ),
        intents=(
            "WINDOWS_APPLICATION", "WINDOW_CONTROL", "CLOSE_APPLICATION",
            "COMPUTER_SETTINGS", "CLIPBOARD", "FILESYSTEM_CONTROL", "FILE_SEARCH",
            "BROWSER_CONTROL", "OPEN_WEBSITE", "KNOWN_WEBSITE", "WHATSAPP",
            "WHATSAPP_MESSAGE", "WHATSAPP_CALL", "WHATSAPP_VIDEO_CALL", "WHATSAPP_OPEN_CHAT",
            "WHATSAPP_READ", "WHATSAPP_REPLY", "WHATSAPP_END_CALL", "SOCIAL_CHAT",
            "SCRIPT_EXECUTION", "WINDOWS_SERVICE_CONTROL", "WINDOWS_STARTUP",
        ),
        default_action_tab=0,
    ),
    UnifiedMode(
        mode_id="ORGANIZE",
        label="Organize",
        tagline="College timetable, reminders, calendar, tasks & agents",
        sample_prompt="Show my upcoming reminders and today's classes",
        tools=("reminder", "college_mode", "workflow_engine", "personal_profile", "read_notifications", "unified_connection_status"),
        intents=(
            "COLLEGE_QUERY", "SNU_PORTAL", "REMINDER", "CALENDAR_ENGINE",
            "TASK_MANAGER", "MORNING_BRIEFING", "STANDING_AGENTS", "WORKFLOW",
            "MACRO", "AUTOMATION_RULE", "HERMES", "OUTBOX_APPROVAL",
        ),
        default_action_tab=2,
    ),
)

_MODE_BY_ID: Dict[str, UnifiedMode] = {m.mode_id: m for m in UNIFIED_MODES}
_TOOL_TO_MODE: Dict[str, str] = {
    t: m.mode_id for m in UNIFIED_MODES for t in m.tools
}
_INTENT_TO_MODE: Dict[str, str] = {
    intent: m.mode_id for m in UNIFIED_MODES for intent in m.intents
}


def list_unified_modes() -> List[Dict[str, object]]:
    return [
        {
            "mode_id": m.mode_id,
            "label": m.label,
            "tagline": m.tagline,
            "sample_prompt": m.sample_prompt,
            "tools": list(m.tools),
            "intents": list(m.intents),
            "default_action_tab": m.default_action_tab,
        }
        for m in UNIFIED_MODES
    ]


def get_mode(mode_id: str) -> UnifiedMode:
    return _MODE_BY_ID.get((mode_id or "").upper(), _MODE_BY_ID["ASK"])


def classify_tool_mode(tool_name: str) -> str:
    return _TOOL_TO_MODE.get((tool_name or "").strip().lower(), "ACT")


def classify_intent_mode(intent_name: str) -> str:
    return _INTENT_TO_MODE.get((intent_name or "").strip().upper(), "ASK")
