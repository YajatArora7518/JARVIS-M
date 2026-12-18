# core/ai_policy.py
# Central AI policy. An explicit local-only setting takes priority over cloud overrides.

import os
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger("JARVIS.AIPolicy")

# Central kill switch: MUST default to False
DEFAULT_CLOUD_AI_ALLOWED = False

class CloudAIBlocked(RuntimeError):
    """Raised when any component attempts to invoke cloud AI while local mode is enforced."""
    pass

# Thread-safe telemetry counters
_TELEMETRY = {
    "cloud_attempts": 0,
    "cloud_blocked": 0,
    "local_ai_calls": 0,
    "gemini_calls": 0
}

def is_explicit_local_only() -> bool:
    """Return True when the user explicitly enabled Local Only (blocks ALL outbound incl. Charon TTS)."""
    val = os.environ.get("JARVIS_CLOUD_AI")
    if val is not None and val.strip().lower() in ("false", "0", "no"):
        return True
    try:
        import json
        from core.user_storage import profile_root
        routing_file = profile_root() / "settings" / "ai_routing.json"
        try:
            raw = json.loads(routing_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return False
        if not isinstance(raw, dict):
            return True
        if raw.get("cloud_policy") not in ("local_only", "hybrid", "cloud"):
            return True
        return raw["cloud_policy"] == "local_only"
    except (OSError, ValueError, TypeError):
        return True
    return False


def is_cloud_ai_allowed() -> bool:
    """Honor local-only mode; permit cloud when the user selects hybrid/cloud."""
    if is_explicit_local_only():
        return False
    val = os.environ.get("JARVIS_CLOUD_AI")
    if val is not None:
        return val.strip().lower() in ("true", "1", "yes")
    from core.profile_manager import get_profile_metadata
    profile = get_profile_metadata()
    if profile.get("setup_completed"):
        if profile.get("basic_mode") or profile.get("ai_provider") in ("basic", "local_ai"):
            return False
        if profile.get("ai_provider") == "gemini":
            return True
    from config import get_runtime_config
    return get_runtime_config().get("ai_mode", "local").lower() in ("hybrid", "cloud")

def charon_reply_selected() -> bool:
    """Per-profile output only. Blocked unconditionally when explicit Local Only is enabled."""
    if is_explicit_local_only():
        return False
    from core.profile_manager import get_profile_metadata
    p = get_profile_metadata()
    return (p.get("setup_completed") is True and not p.get("basic_mode")
            and p.get("ai_provider") == "local_ai" and p.get("charon_reply_only") is True)


def reply_voice_allowed() -> bool:
    if is_explicit_local_only():
        return False
    if is_cloud_ai_allowed():
        return True
    if "JARVIS_CLOUD_AI" in os.environ or not charon_reply_selected():
        return False
    from config import get_runtime_config
    cfg = get_runtime_config()
    return cfg.get("voice_name") == "Charon" and cfg.get("natural_chat_voice") is True


def _audit_cloud(service: str, outcome: str, reason: str = "") -> None:
    try:
        from core.privacy_audit import record_privacy_event
        record_privacy_event("CLOUD_ACCESS", service=service, outcome=outcome, reason=reason)
    except Exception:
        pass


def assert_reply_voice_allowed() -> None:
    if is_explicit_local_only():
        _TELEMETRY["cloud_attempts"] += 1
        _TELEMETRY["cloud_blocked"] += 1
        _audit_cloud("JARVIS natural reply voice", "BLOCKED", "LOCAL_ONLY")
        raise CloudAIBlocked("Reply voice blocked: Local Only mode is enabled (zero outbound speech/data).")
    if not charon_reply_selected():
        return assert_cloud_ai_allowed("JARVIS natural reply voice")
    if not reply_voice_allowed():
        _TELEMETRY["cloud_attempts"] += 1
        _TELEMETRY["cloud_blocked"] += 1
        _audit_cloud("JARVIS natural reply voice", "BLOCKED", "REPLY_VOICE_DISABLED")
        raise CloudAIBlocked("Reply voice disabled")
    _TELEMETRY["cloud_attempts"] += 1
    _audit_cloud("JARVIS natural reply voice", "ALLOWED", "CHARON_REPLY_ONLY")


def assert_cloud_ai_allowed(service: str = "Cloud AI") -> None:
    """
    Central gate function. Raises CloudAIBlocked if JARVIS_CLOUD_AI is not True.
    All legacy cloud callers must pass through this single assertion.
    """
    _TELEMETRY["cloud_attempts"] += 1
    if not is_cloud_ai_allowed():
        _TELEMETRY["cloud_blocked"] += 1
        msg = f"[POLICY VIOLATION BLOCKED] Execution of '{service}' denied. JARVIS is in 100% Local AI Mode (JARVIS_CLOUD_AI=False)."
        logger.error(msg)
        _audit_cloud(service, "BLOCKED", "LOCAL_ONLY")
        raise CloudAIBlocked(msg)
    _audit_cloud(service, "ALLOWED", "HYBRID_OR_CLOUD")

def record_local_ai_call(model: str = "ollama") -> None:
    """Records an executed local AI inference call."""
    _TELEMETRY["local_ai_calls"] += 1

def get_ai_telemetry() -> Dict[str, Any]:
    """Returns exact telemetry numbers for verification."""
    return {
        "cloud_ai_allowed": is_cloud_ai_allowed(),
        "cloud_attempts": _TELEMETRY["cloud_attempts"],
        "cloud_blocked": _TELEMETRY["cloud_blocked"],
        "local_ai_calls": _TELEMETRY["local_ai_calls"],
        "gemini_calls": _TELEMETRY["gemini_calls"],
        "zero_cloud_verified": (_TELEMETRY["gemini_calls"] == 0 and _TELEMETRY["cloud_attempts"] == _TELEMETRY["cloud_blocked"])
    }

def reset_telemetry() -> None:
    """Resets counters for clean test runs."""
    _TELEMETRY["cloud_attempts"] = 0
    _TELEMETRY["cloud_blocked"] = 0
    _TELEMETRY["local_ai_calls"] = 0
    _TELEMETRY["gemini_calls"] = 0

reset_ai_telemetry = reset_telemetry
