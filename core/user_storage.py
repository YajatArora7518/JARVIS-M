"""Per-Windows-user storage. A process selects one profile at startup."""
import os
from pathlib import Path
from uuid import UUID

DEFAULT_PROFILE = "default"


def profile_root(profile_id=None):
    profile = profile_id if profile_id is not None else os.environ.get("JARVIS_PROFILE_ID", DEFAULT_PROFILE)
    if profile != DEFAULT_PROFILE and str(UUID(profile)) != profile:
        raise ValueError("Profile ID must be a canonical UUID")
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return local / "JARVIS" / "profiles" / profile
