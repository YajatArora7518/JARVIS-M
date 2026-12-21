"""
memory/personal_profile.py
Persistent Personal Profile for J.A.R.V.I.S.

Tracks user preferences, communication style, and personal info.
Only learns when user explicitly provides information — never invents data.
Each field has: value, source, timestamp, confidence, user_confirmed.
Integrates with adaptive_intelligence.py as a data source.
"""

import json
from core.storage_security import atomic_write_json, get_file_lock, read_store_section, StorageRecoveryError
import time
import logging
from pathlib import Path
from typing import Dict, Any, Optional, List

logger = logging.getLogger("JARVIS.PersonalProfile")

from core.user_storage import profile_root

BASE_DIR = Path(__file__).resolve().parent.parent
_DEFAULT_PROFILE_FILE = profile_root() / "memory" / "personal_profile.json"
PROFILE_FILE = _DEFAULT_PROFILE_FILE


def _active_profile_file() -> Path:
    if PROFILE_FILE != _DEFAULT_PROFILE_FILE:
        return PROFILE_FILE
    return profile_root() / "memory" / "personal_profile.json"

DEFAULT_PROFILE_FIELDS = [
    "name", "nickname", "language_preference", "communication_style",
    "hobbies", "projects", "coding_preferences", "productivity_preferences",
    "routines", "favorite_apps", "music_preference", "study_topics",
    "college", "branch", "year", "timezone",
]


class ProfileField:
    """A single tracked field in the personal profile."""
    def __init__(self, value: Any = None, source: str = "unknown", timestamp: float = 0.0, confidence: float = 0.0, user_confirmed: bool = False):
        self.value = value
        self.source = source  # "user_explicit" | "inferred" | "unknown"
        self.timestamp = timestamp or time.time()
        self.confidence = confidence
        self.user_confirmed = user_confirmed

    def to_dict(self) -> dict:
        return {
            "value": self.value,
            "source": self.source,
            "timestamp": self.timestamp,
            "confidence": self.confidence,
            "user_confirmed": self.user_confirmed,
        }

    @staticmethod
    def from_dict(data: dict) -> "ProfileField":
        return ProfileField(
            value=data.get("value"),
            source=data.get("source", "unknown"),
            timestamp=data.get("timestamp", 0.0),
            confidence=data.get("confidence", 0.0),
            user_confirmed=data.get("user_confirmed", False),
        )


class PersonalProfile:
    """Manages persistent personal profile data."""

    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else _active_profile_file()
        self._fields: Dict[str, ProfileField] = {}
        self._load()

    def _load(self):
        try:
            self._refresh()
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("Profile unavailable (%s)", type(exc).__name__)

    def _refresh(self):
        data = read_store_section(self.path, "fields", dict, "value")
        self._fields = {k: ProfileField.from_dict(v) for k, v in data["fields"].items()}
        return data

    def _commit(self, key=None, field=None):
        with get_file_lock(self.path):
            try:
                data = self._refresh()
                fields = data["fields"]
                count = len(fields)
                if key is None:
                    fields.clear()
                elif field is None:
                    if key not in fields:
                        return None
                    del fields[key]
                else:
                    fields[key] = field.to_dict()
                if not atomic_write_json(self.path, data):
                    return None
                observed = read_store_section(self.path, "fields", dict, "value")
                obs_fields = observed.get("fields", {})
                if key is None:
                    if obs_fields:
                        return None
                elif field is None:
                    if key in obs_fields:
                        return None
                elif obs_fields.get(key) != field.to_dict():
                    return None
                self._fields = {k: ProfileField.from_dict(v) for k, v in obs_fields.items()}
                return count
            except (OSError, ValueError, TypeError) as exc:
                logger.error("Profile save unverified (%s)", type(exc).__name__)
                return None

    def set_field(self, key: str, value: Any, source: str = "user_explicit", confidence: float = 1.0) -> Dict[str, Any]:
        """Set or update a profile field."""
        key = key.lower().strip().replace(" ", "_")
        field = ProfileField(
            value=value,
            source=source,
            timestamp=time.time(),
            confidence=confidence,
            user_confirmed=(source == "user_explicit"),
        )
        if self._commit(key, field) is None:
            return {"success": False, "message": "Profile save unverified. Check storage and backups."}
        return {"success": True, "message": f"Noted: {key} = {value}"}

    def get_field(self, key: str) -> Optional[Any]:
        """Get a profile field value."""
        key = key.lower().strip().replace(" ", "_")
        field = self._fields.get(key)
        return field.value if field else None

    def get_field_info(self, key: str) -> Optional[Dict[str, Any]]:
        """Get full field metadata."""
        key = key.lower().strip().replace(" ", "_")
        field = self._fields.get(key)
        return field.to_dict() if field else None

    def get_all(self) -> Dict[str, Any]:
        """Return all profile fields as a simple dict."""
        return {k: v.value for k, v in self._fields.items() if v.value is not None}

    def get_summary(self) -> str:
        """Human-readable profile summary."""
        if not self._fields:
            return "No personal profile data saved yet."
        lines = []
        for k, v in self._fields.items():
            if v.value is not None:
                label = k.replace("_", " ").title()
                lines.append(f"- {label}: {v.value}")
        return "Personal Profile:\n" + "\n".join(lines) if lines else "No personal profile data saved yet."

    def delete_field(self, key: str) -> bool:
        """Delete a profile field (privacy control)."""
        key = key.lower().strip().replace(" ", "_")
        return self._commit(key) is not None

    def clear_all(self) -> Dict[str, Any]:
        """Clear only after confirming the current data can be preserved."""
        count = self._commit()
        if count is None:
            return {"success": False, "message": "Could not verify profile clear. Check storage."}
        return {"success": True, "message": f"Cleared {count} profile fields."}


# Global singleton
_PERSONAL_PROFILE: Optional[PersonalProfile] = None

def get_personal_profile() -> PersonalProfile:
    global _PERSONAL_PROFILE
    target = _active_profile_file()
    if _PERSONAL_PROFILE is None or _PERSONAL_PROFILE.path != target:
        _PERSONAL_PROFILE = PersonalProfile(target)
    return _PERSONAL_PROFILE


def personal_profile_tool(
    parameters: Optional[Dict[str, Any]] = None,
    response: Any = None,
    player: Any = None,
    session_memory: Any = None,
    speak: Any = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Standard tool entry point for PersonalProfile."""
    params = dict(parameters) if isinstance(parameters, dict) else {}
    if kwargs:
        for k, v in kwargs.items():
            if k not in ("speak", "player", "response", "session_memory") and k not in params:
                params[k] = v

    action = params.get("action", "get").lower()
    profile = get_personal_profile()

    if action == "set":
        key = params.get("key", params.get("field", ""))
        value = params.get("value", "")
        if not key:
            return {"success": False, "message": "No field key provided."}
        return profile.set_field(key, value, source="user_explicit")

    elif action == "get":
        key = params.get("key", params.get("field", ""))
        if key:
            info = profile.get_field_info(key)
            if info:
                return {"success": True, "message": f"{key}: {info['value']}", "data": info}
            return {"success": False, "message": f"Field '{key}' not found in profile."}
        return {"success": True, "message": profile.get_summary()}

    elif action == "summary":
        return {"success": True, "message": profile.get_summary()}

    elif action == "delete":
        key = params.get("key", params.get("field", ""))
        ok = profile.delete_field(key)
        return {"success": ok, "message": f"Deleted '{key}'." if ok else f"Field '{key}' unavailable or removal unverified."}

    elif action == "clear":
        return profile.clear_all()

    return {"success": False, "message": f"Unknown profile action: {action}"}
