"""core/fast_intent_router.py
Fast Deterministic Intent Router for J.A.R.V.I.S.

Executes in < 2ms before LLM inference.
Provides deterministic, zero-token resolution of low-risk navigation, application launching,
morning briefing, college ERP queries, and panel controls in English, Hindi, and Hinglish.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

# Normalize conversational prefixes and honorifics
_PREFIX_PATTERN = re.compile(
    r"^(?:(?:hey|hi|hello|ok|okay|अरे|हे|हेलो)[,\s]+)?"
    r"(?:jarvis|jervis|जार्विस|जारविस|जर्विस|boss|sir|bhaiya|bhai|yaar|dost)\b(?:[,\s:!?।]+|$)|"
    r"^(?:please|pls|can you|could you|would you|kindly|zara|ek baar|ab|phir|fir|now|then|aur|and)\s+",
    re.IGNORECASE,
)

_SUFFIX_PATTERN = re.compile(
    r"[,\s]+(?:boss|sir|jarvis|bhai|yaar|karo|kar do|kijiye|please|de|do)$",
    re.IGNORECASE,
)


def normalize_intent_text(text: str) -> str:
    """Cleans conversational framing while preserving the command core."""
    cmd = (text or "").strip()
    for _ in range(4):
        cleaned = _PREFIX_PATTERN.sub("", cmd).strip()
        if cleaned == cmd:
            break
        cmd = cleaned
    cmd = _SUFFIX_PATTERN.sub("", cmd).strip()
    return cmd.casefold()


# Deterministic Intent Registry: (Target, Action, SectionIndex, SubTab, AppKey, VoiceAck, Patterns)
DETERMINISTIC_RULES = [
    # --- Morning Briefing ---
    {
        "target": "morning_briefing",
        "action": "open",
        "section_idx": 0,
        "sub_tab": 0,
        "app_key": "briefing",
        "voice_ack": "Good morning! Aaj ka briefing prepare kar raha hoon.",
        "patterns": [
            r"\bgood morning\b",
            r"\bshubh prabhat\b",
            r"\bmorning briefing\b",
            r"\bdaily briefing\b",
            r"\baaj ka briefing\b",
            r"\bwhat needs my attention today\b",
            r"\baaj mera kya schedule hai\b",
            r"\baaj kya important hai\b",
            r"\bgive me my morning briefing\b",
            r"\baaj college mein kya important hai\b",
        ],
    },
    # --- Attendance ---
    {
        "target": "attendance",
        "action": "open",
        "section_idx": 8,
        "sub_tab": 1,
        "app_key": "attendance",
        "voice_ack": "Aapki verified attendance aur bunk margins show kar raha hoon.",
        "patterns": [
            r"\bmeri attendance\b",
            r"\battendance\s*(dikhao|batao|kholo|check\s*karo|dekhna)\b",
            r"\bshow\s*(?:my\s*)?attendance\b",
            r"\bhaziri\b",
            r"\bbunk margin\b",
            r"\battendance risk\b",
            r"\battendance percentage\b",
            r"\bclasses attended\b",
        ],
    },
    # --- Timetable & Classes ---
    {
        "target": "timetable",
        "action": "open",
        "section_idx": 8,
        "sub_tab": 1,
        "app_key": "timetable",
        "voice_ack": "Aapka weekly timetable aur aaj ki classes load kar raha hoon.",
        "patterns": [
            r"\baaj meri classes\b",
            r"\btoday'?s classes\b",
            r"\bnext class\b",
            r"\bmera timetable\b",
            r"\btimetable\s*(dikhao|kholo|batao|check)\b",
            r"\bshow\s*(?:my\s*)?(?:time\s*table|classes|class schedule)\b",
            r"\bclass schedule\b",
            r"\bkal kiski class\b",
            r"\baaj class hai\b",
            r"\bwhich class is next\b",
        ],
    },
    # --- Mail & Inbox ---
    {
        "target": "mail",
        "action": "open",
        "section_idx": 3,
        "sub_tab": 0,
        "app_key": "mail",
        "voice_ack": "Aapka mail workspace khol raha hoon.",
        "patterns": [
            r"\bopen (?:my )?mail\b",
            r"\bmeri mail kholo\b",
            r"\bshow unread emails\b",
            r"\bcheck (?:my )?inbox\b",
            r"\bmail dikhao\b",
            r"\bopen gmail\b",
            r"\bgmail kholo\b",
            r"\bunread emails\b",
            r"\bcheck emails\b",
            r"\bmail workspace\b",
        ],
    },
    # --- Calendar ---
    {
        "target": "calendar",
        "action": "open",
        "section_idx": 4,
        "sub_tab": 0,
        "app_key": "calendar",
        "voice_ack": "Aapka Google Calendar schedule open kar raha hoon.",
        "patterns": [
            r"\bshow (?:my )?schedule\b",
            r"\bopen calendar\b",
            r"\bcalendar kholo\b",
            r"\bswitch to calendar\b",
            r"\baaj ke events\b",
            r"\bcalendar dikhao\b",
            r"\bgoogle calendar\b",
            r"\bupcoming events\b",
        ],
    },
    # --- WhatsApp ---
    {
        "target": "whatsapp",
        "action": "open",
        "section_idx": 7,
        "sub_tab": 0,
        "app_key": "whatsapp",
        "voice_ack": "WhatsApp khol raha hoon.",
        "patterns": [
            r"\bopen whatsapp\b",
            r"\bwhatsapp kholo\b",
            r"\bwhatsapp open karo\b",
            r"\blaunch whatsapp\b",
        ],
    },
    # --- Spotify ---
    {
        "target": "spotify",
        "action": "launch_native",
        "section_idx": 0,
        "sub_tab": 0,
        "app_key": "spotify",
        "voice_ack": "Spotify khol raha hoon.",
        "patterns": [
            r"\bopen spotify\b",
            r"\bspotify kholo\b",
            r"\bspotify chalao\b",
            r"\blaunch spotify\b",
            r"\bstart spotify\b",
        ],
    },
    # --- YouTube ---
    {
        "target": "youtube",
        "action": "open",
        "section_idx": 7,
        "sub_tab": 0,
        "app_key": "youtube",
        "voice_ack": "YouTube open kar raha hoon.",
        "patterns": [
            r"\bopen youtube\b",
            r"\byoutube kholo\b",
            r"\blaunch youtube\b",
        ],
    },
    # --- Coding Workspace ---
    {
        "target": "coding",
        "action": "open",
        "section_idx": 6,
        "sub_tab": 0,
        "app_key": "coding",
        "voice_ack": "Intelligent coding workspace launch kar raha hoon.",
        "patterns": [
            r"\bstart coding\b",
            r"\bopen coding\b",
            r"\bcoding workspace\b",
            r"\bdeveloper workspace\b",
            r"\bdev agent\b",
            r"\bcode editor\b",
            r"\bopen vs code\b",
            r"\bvscode kholo\b",
        ],
    },
    # --- Deep Research ---
    {
        "target": "research",
        "action": "open",
        "section_idx": 11,
        "sub_tab": 0,
        "app_key": "research",
        "voice_ack": "Deep research mode activate kar raha hoon.",
        "patterns": [
            r"\bstart research\b",
            r"\bresearch this topic\b",
            r"\bdeep research\b",
            r"\bresearch workspace\b",
            r"\banalyse my physics\b",
            r"\bresearch this repository\b",
            r"\bcreate a detailed research report\b",
            r"\bresearch mode\b",
        ],
    },
    # --- Tasks & Reminders ---
    {
        "target": "tasks",
        "action": "open",
        "section_idx": 5,
        "sub_tab": 0,
        "app_key": "tasks",
        "voice_ack": "Aapke pending tasks aur reminders open kar raha hoon.",
        "patterns": [
            r"\bshow (?:my )?reminders\b",
            r"\bmere reminders dikhao\b",
            r"\bopen tasks\b",
            r"\btasks kholo\b",
            r"\breminders kholo\b",
            r"\bshow (?:my )?assignments\b",
            r"\bassignment deadlines\b",
            r"\bpending reminders\b",
        ],
    },
    # --- Stock Market ---
    {
        "target": "stock",
        "action": "open",
        "section_idx": 9,
        "sub_tab": 0,
        "app_key": "stock",
        "voice_ack": "Live stock market aur watchlist load kar raha hoon.",
        "patterns": [
            r"\bopen stock market\b",
            r"\bshare bazaar\b",
            r"\bstock market kholo\b",
            r"\bshow watchlist\b",
            r"\bnifty status\b",
            r"\bsensex status\b",
        ],
    },
    # --- Settings ---
    {
        "target": "settings",
        "action": "open",
        "section_idx": 13,
        "sub_tab": 0,
        "app_key": "settings",
        "voice_ack": "JARVIS system settings open kar raha hoon.",
        "patterns": [
            r"\bopen settings\b",
            r"\bsettings kholo\b",
            r"\bsystem settings\b",
            r"\bvoice settings\b",
        ],
    },
    # --- Panel Controls: Close / Minimize / Switch ---
    {
        "target": "panel_close",
        "action": "close",
        "section_idx": 0,
        "sub_tab": 0,
        "app_key": "home",
        "voice_ack": "Panel close kar diya.",
        "patterns": [
            r"\bclose this panel\b",
            r"\bclose panel\b",
            r"\bpanel band karo\b",
            r"\byeh panel hatao\b",
        ],
    },
    {
        "target": "panel_minimize",
        "action": "minimize",
        "section_idx": 0,
        "sub_tab": 0,
        "app_key": "home",
        "voice_ack": "Panel minimize kar diya.",
        "patterns": [
            r"\bminimize (?:this )?panel\b",
            r"\bminimize gmail\b",
            r"\bminimize mail\b",
            r"\bminimize karo\b",
        ],
    },
]


def resolve_fast_intent(text: str) -> Dict[str, Any]:
    """
    Evaluates raw command text against the deterministic intent registry.
    Returns a structured resolution dict if matched, or {'matched': False}.
    """
    cleaned = normalize_intent_text(text)
    if not cleaned:
        return {"matched": False}

    for rule in DETERMINISTIC_RULES:
        for pat in rule["patterns"]:
            if re.search(pat, cleaned, re.IGNORECASE):
                return {
                    "matched": True,
                    "target": rule["target"],
                    "action": rule["action"],
                    "section_idx": rule["section_idx"],
                    "sub_tab": rule.get("sub_tab", 0),
                    "app_key": rule["app_key"],
                    "voice_ack": rule["voice_ack"],
                    "original_text": text,
                    "cleaned_text": cleaned,
                }

    # Switch panel pattern: "switch to <destination>"
    m_switch = re.search(r"\bswitch to (\w+)\b", cleaned)
    if m_switch:
        dest = m_switch.group(1).lower()
        target_map = {
            "mail": ("mail", 3, "mail"),
            "gmail": ("mail", 3, "mail"),
            "calendar": ("calendar", 4, "calendar"),
            "tasks": ("tasks", 5, "tasks"),
            "reminders": ("tasks", 5, "tasks"),
            "college": ("college", 8, "college"),
            "attendance": ("attendance", 8, "attendance"),
            "timetable": ("timetable", 8, "timetable"),
            "stock": ("stock", 9, "stock"),
            "agents": ("agents", 10, "agents"),
            "research": ("research", 11, "research"),
            "settings": ("settings", 13, "settings"),
            "home": ("home", 0, "home"),
            "chat": ("home", 0, "home"),
        }
        if dest in target_map:
            tgt, idx, key = target_map[dest]
            return {
                "matched": True,
                "target": tgt,
                "action": "open",
                "section_idx": idx,
                "sub_tab": 0,
                "app_key": key,
                "voice_ack": f"{dest.capitalize()} panel par switch kar raha hoon.",
                "original_text": text,
                "cleaned_text": cleaned,
            }

    return {"matched": False}
