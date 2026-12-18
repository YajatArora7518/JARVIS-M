"""
core/profile_manager.py
Multi-User Profile Manager for JARVIS.
Provides isolated, per-user profiles stored under %LOCALAPPDATA%\\JARVIS\\profiles\\<profile_id>\\
"""
import os
import json
import uuid
import time
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional

from core.storage_security import atomic_write_json
from core.user_storage import profile_root, DEFAULT_PROFILE, vault_service

logger = logging.getLogger("JARVIS.ProfileManager")

STANDARD_PROFILE_DIRS = [
    "settings",
    "memory",
    "academic",
    "academic/config",
    "security",
    "reminders",
    "workflows",
    "cache",
    "integrations",
]


def get_active_profile_id() -> str:
    """Returns the currently active profile identifier."""
    return os.environ.get("JARVIS_PROFILE_ID", DEFAULT_PROFILE)


def set_active_profile_id(profile_id: str) -> None:
    """Sets the process-level active profile identifier."""
    profile_root(profile_id)
    os.environ["JARVIS_PROFILE_ID"] = profile_id


def get_profiles_base_dir() -> Path:
    """Returns the base directory containing all user profiles."""
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    base = local / "JARVIS" / "profiles"
    base.mkdir(parents=True, exist_ok=True)
    return base


def ensure_profile_structure(root: Path) -> None:
    """Creates all required profile subdirectories."""
    for sub in STANDARD_PROFILE_DIRS:
        (root / sub).mkdir(parents=True, exist_ok=True)


def get_profile_metadata(profile_id: Optional[str] = None) -> Dict[str, Any]:
    """Retrieves profile configuration metadata."""
    root = profile_root(profile_id)
    meta_file = root / "settings" / "profile.json"
    if meta_file.exists():
        try:
            metadata = json.loads(meta_file.read_text(encoding="utf-8-sig"))
            if isinstance(metadata, dict):
                return metadata
            logger.warning("Profile metadata must be a JSON object")
        except (OSError, ValueError) as error:
            logger.warning("Failed to read profile metadata (%s)", type(error).__name__)
    
    # Defaults
    pid = profile_id or get_active_profile_id()
    is_default = (pid == DEFAULT_PROFILE)
    return {
        "profile_id": pid,
        "display_name": "User",
        "assistant_nickname": "JARVIS",
        "language_preference": "Hinglish",
        "communication_style": "Short Natural",
        "interaction_style": "Proactive",
        "ai_provider": "gemini",
        "basic_mode": False,
        "is_default": is_default,
        "created_at": time.time(),
    }


def save_profile_metadata(metadata: Dict[str, Any], profile_id: Optional[str] = None) -> bool:
    """Saves profile configuration metadata."""
    root = profile_root(profile_id)
    meta_file = root / "settings" / "profile.json"
    try:
        ensure_profile_structure(root)
        return atomic_write_json(meta_file, metadata, create_backup=False)
    except (OSError, TypeError, ValueError) as error:
        logger.error("Failed to save profile metadata (%s)", type(error).__name__)
        return False


def create_profile(
    display_name: str,
    assistant_nickname: str = "JARVIS",
    language_preference: str = "Hinglish",
    ai_provider: str = "gemini",
    basic_mode: bool = False,
    extra_prefs: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Creates a new isolated user profile with a unique UUID.
    Guarantees no inheritance of developer credentials, email, or memories.
    """
    new_id = str(uuid.uuid4())
    root = profile_root(new_id)
    ensure_profile_structure(root)

    meta = {
        "profile_id": new_id,
        "display_name": display_name.strip() or "User",
        "assistant_nickname": assistant_nickname.strip() or "JARVIS",
        "language_preference": language_preference,
        "communication_style": "Short Natural",
        "interaction_style": "Proactive",
        "ai_provider": ai_provider,
        "basic_mode": bool(basic_mode),
        "is_default": False,
        "created_at": time.time(),
    }
    if extra_prefs:
        meta.update(extra_prefs)

    if not save_profile_metadata(meta, new_id):
        raise OSError("Profile settings could not be saved")
    logger.info("Created new isolated profile")
    return new_id


def list_profiles() -> List[Dict[str, Any]]:
    """Lists all configured profiles in the system."""
    base = get_profiles_base_dir()
    profiles = []
    
    # 1. Default profile
    default_root = profile_root(DEFAULT_PROFILE)
    if default_root.exists():
        profiles.append(get_profile_metadata(DEFAULT_PROFILE))
    else:
        # Virtual default profile
        profiles.append(get_profile_metadata(DEFAULT_PROFILE))

    # 2. Additional UUID profiles
    for entry in base.iterdir():
        if entry.is_dir() and entry.name != DEFAULT_PROFILE:
            try:
                uuid.UUID(entry.name)
                profiles.append(get_profile_metadata(entry.name))
            except ValueError:
                continue

    active_id = get_active_profile_id()
    for p in profiles:
        p["is_active"] = (p.get("profile_id") == active_id)

    return profiles


def delete_profile(profile_id: str) -> bool:
    """Safely removes an isolated profile. Refuses to delete the default profile."""
    if profile_id == DEFAULT_PROFILE:
        raise ValueError("Cannot delete the default profile.")
    
    # Validate UUID
    uuid.UUID(profile_id)
    root = profile_root(profile_id)
    if not root.exists():
        return False

    import shutil
    try:
        shutil.rmtree(root)
        logger.info(f"Deleted profile directory: {root}")
        return True
    except Exception as e:
        logger.error(f"Failed to delete profile directory {root}: {e}")
        return False
