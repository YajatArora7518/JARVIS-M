"""Central exit audit logging and strict shutdown-phrase guard for JARVIS."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger("JARVIS.ExitAudit")

_EXPLICIT_SHUTDOWN_PATTERNS = (
    re.compile(r"\b(?:shut\s*down|quit|exit|close|terminate|kill)\s+(?:the\s+)?(?:jarvis|assistant)\b", re.I),
    re.compile(r"\bjarvis\s+(?:shut\s*down|quit|exit|close\s+yourself|band\s+karo|band\s+ho\s+jao|band\s+kar\s+do)\b", re.I),
    re.compile(r"\b(?:band\s+karo|band\s+kar\s+do)\s+jarvis\b", re.I),
    re.compile(r"जार्विस\s*(?:बंद|एग्जिट|क्विट|शटडाउन)", re.I),
)

_CASUAL_FALSE_POSITIVE_RE = re.compile(
    r"^(?:bye+|goodbye+|good\s+night|see\s+you|take\s+care|thanks|thank\s+you|stop|stop\s+talking|shut\s+up|chup|ruk|bas|alvida|tata)[.!?,\s]*$",
    re.I,
)


def is_explicit_jarvis_shutdown_phrase(phrase: Optional[str]) -> bool:
    """Return True ONLY for an explicit command to shut down/quit JARVIS itself."""
    text = str(phrase or "").strip()
    if not text:
        return False
    if _CASUAL_FALSE_POSITIVE_RE.match(text):
        return False
    return any(rx.search(text) for rx in _EXPLICIT_SHUTDOWN_PATTERNS)


def log_exit_event(trigger: str, reason: str = "") -> str:
    """Emit a timestamped exit audit line with trigger before terminating."""
    ts = datetime.now(timezone.utc).isoformat()
    safe_trigger = str(trigger or "unknown").strip() or "unknown"
    safe_reason = str(reason or "").strip().replace("\n", " ")[:180]
    line = f"[EXIT] ts={ts} trigger={safe_trigger}" + (f" reason={safe_reason}" if safe_reason else "")
    logger.info(line)
    try:
        print(line, flush=True)
    except OSError as exc:
        logger.debug("Exit stdout print failed: %s", type(exc).__name__)
    return line


def shutdown_jarvis_tool(
    trigger: str = "voice_phrase",
    phrase: str = "",
    confirmed_phrase: str = "",
    player=None,
    **_kwargs,
) -> dict:
    """ToolRegistry handler for shutdown_jarvis (always HIGH-risk SecurityManager gated)."""
    raw_phrase = str(phrase or confirmed_phrase or "").strip()
    if str(trigger or "").lower() in ("voice", "voice_phrase") and raw_phrase:
        if not is_explicit_jarvis_shutdown_phrase(raw_phrase):
            return {
                "success": False,
                "verified": False,
                "status": "BLOCKED",
                "message": "Ignored non-explicit phrase; JARVIS remains running.",
                "error": "FALSE_POSITIVE_PHRASE_REJECTED",
            }
    log_exit_event(trigger or "voice_phrase", reason="confirmed_shutdown_jarvis_tool")
    if player is not None and hasattr(player, "write_log"):
        try:
            player.write_log(f"SYS: Confirmed shutdown requested (trigger={trigger or 'voice_phrase'}).")
        except Exception as exc:
            logger.debug("Exit player log skipped: %s", type(exc).__name__)
    if player is not None and hasattr(player, "request_exit"):
        player.request_exit(trigger or "voice_phrase")
        return {
            "success": True,
            "verified": True,
            "status": "SUCCESS",
            "message": "Confirmed shutdown queued on main thread.",
            "trigger": trigger or "voice_phrase",
            "queued_main_thread": True,
        }
    return {
        "success": False,
        "verified": False,
        "status": "FAILED",
        "message": "No UI main-thread exit handler attached; shutdown aborted safely.",
        "error": "EXIT_HANDLER_MISSING",
    }
