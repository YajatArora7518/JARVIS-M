# agent/awareness/permissions.py
"""
Granular Permission & Privacy Manager for JARVIS Ambient Awareness Subsystem.
Enforces strict read/write authorization and global Privacy Mode controls.
"""

import json
import logging
import threading
from typing import Dict
from pathlib import Path

from core.storage_security import atomic_write_json
from core.user_storage import DEFAULT_PROFILE, profile_root

logger = logging.getLogger("JARVIS.Permissions")

_LEGACY_CONFIG = Path(__file__).resolve().parent.parent.parent / "config" / "awareness.json"
CONFIG_FILE = _LEGACY_CONFIG
_PERMISSION_FIELDS = {
    "CAMERA_ACCESS": "camera", "SCREEN_ACCESS": "screen", "WHATSAPP_READ": "whatsapp_read",
    "WHATSAPP_WRITE": "whatsapp_write", "EMAIL_READ": "email_read", "EMAIL_WRITE": "email_write",
    "CALENDAR_READ": "calendar_read", "CALENDAR_WRITE": "calendar_write", "DRIVE_READ": "drive_read", "COLLEGE_CALL": "college_call",
    "INSTAGRAM_READ": "instagram_read", "INSTAGRAM_WRITE": "instagram_write",
    "COMPANION_MODE": "companion_mode", "PROACTIVE_MODE": "proactive_mode",
}

class PermissionManager:
    """
    Manages granular permissions for all awareness providers and companion features.
    Loads and persists permissions for the active JARVIS profile.
    """
    def __init__(self):
        self._lock = threading.RLock()
        self._permissions: Dict[str, bool] = {}
        self._active_path = None
        self._last_read_valid: bool = True
        self._last_error: str = ""
        self.load_config()

    @staticmethod
    def _settings_paths():
        if CONFIG_FILE != _LEGACY_CONFIG:
            return CONFIG_FILE, None
        profile = profile_root()
        return profile / "settings" / "awareness.json", _LEGACY_CONFIG if profile.name == DEFAULT_PROFILE else None

    @staticmethod
    def _read(path, legacy):
        source = path if path.exists() or legacy is None else legacy
        try:
            cfg = json.loads(source.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return {}
        if not isinstance(cfg, dict):
            raise ValueError("Awareness settings must be an object")
        return cfg

    def _load_if_changed(self, path, legacy):
        # Revocation and corrupt permission files must take effect at the same path.
        try:
            cfg = self._read(path, legacy)
            self._permissions = {permission: cfg.get(field) is True for permission, field in _PERMISSION_FIELDS.items()}
            self._active_path = path
            self._last_read_valid = True
            self._last_error = ""
        except (OSError, ValueError) as exc:
            self._permissions = {permission: False for permission in _PERMISSION_FIELDS}
            self._active_path = None
            self._last_read_valid = False
            self._last_error = type(exc).__name__
            logger.warning("operation=permission_read phase=load outcome=blocked exception_class=%s", type(exc).__name__)

    def load_config(self) -> None:
        with self._lock:
            self._active_path = None
            self._load_if_changed(*self._settings_paths())

    def save_config(self, changed=None) -> bool:
        try:
            with self._lock:
                path, legacy = self._settings_paths()
                if self._active_path != path or not self._last_read_valid:
                    return False
                cfg = self._read(path, legacy)
                for permission, field in _PERMISSION_FIELDS.items():
                    if changed is None or permission == changed:
                        cfg[field] = self._permissions[permission]
                # Preserve the user's other awareness preferences.
                cfg.setdefault('sleep_reminder', True)
                cfg.setdefault('sleep_time', '01:00')
                cfg.setdefault('global_cooldown_seconds', 300)
                return atomic_write_json(path, cfg, create_backup=False)
        except (OSError, ValueError):
            return False

    def is_granted(self, permission_name: str) -> bool:
        with self._lock:
            self._load_if_changed(*self._settings_paths())
            if not self._last_read_valid:
                return False
            return self._permissions.get(permission_name, False) is True

    def set_permission(self, permission_name: str, granted: bool) -> bool:
        with self._lock:
            self._load_if_changed(*self._settings_paths())
            if not self._last_read_valid:
                return False
            if permission_name not in self._permissions:
                return False
            previous = self._permissions[permission_name]
            self._permissions[permission_name] = bool(granted)
            if self.save_config(changed=permission_name):
                return True
            self._permissions[permission_name] = previous
            return False

    def get_all_permissions(self) -> Dict[str, bool]:
        with self._lock:
            self._load_if_changed(*self._settings_paths())
            if not self._last_read_valid:
                return {permission: False for permission in _PERMISSION_FIELDS}
            return dict(self._permissions)


class PrivacyModeManager:
    """
    Global Privacy Mode controller.
    When activated, immediately halts camera, screen, external service analysis,
    and proactive companion notifications.
    """
    def __init__(self):
        self._lock = threading.Lock()
        self._privacy_mode = False
        self._paused = False

    def is_privacy_mode_active(self) -> bool:
        with self._lock:
            return self._privacy_mode is True or self._paused is True

    def set_privacy_mode(self, active: bool) -> None:
        with self._lock:
            self._privacy_mode = bool(active)

    def enable_privacy_mode(self) -> None:
        self.set_privacy_mode(True)

    def disable_privacy_mode(self) -> None:
        self.set_privacy_mode(False)

    def pause_all_awareness(self, paused: bool = True) -> None:
        with self._lock:
            self._paused = bool(paused)

    def resume_awareness(self) -> None:
        with self._lock:
            self._privacy_mode = False
            self._paused = False


def require_clearance(permission_name: str) -> bool:
    """Fail-closed clearance check requiring positive explicit permission and non-active privacy."""
    try:
        privacy_active = privacy_mode_manager.is_privacy_mode_active()
        if privacy_active is not False:
            return False
        granted = permission_manager.is_granted(permission_name)
        return granted is True
    except Exception as exc:
        logger.warning("operation=clearance_check phase=verify outcome=blocked exception_class=%s", type(exc).__name__)
        return False


# Global singleton instances
permission_manager = PermissionManager()
privacy_mode_manager = PrivacyModeManager()
