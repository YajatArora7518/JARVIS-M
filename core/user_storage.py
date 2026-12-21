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
    from core.smoke_isolation import validate_profile
    return validate_profile(local / "JARVIS" / "profiles" / profile)


def academic_root():
    return profile_root() / "academic"


def academic_email(root=None):
    import json
    settings = (Path(root) if root is not None else academic_root()) / "config" / "college_intelligence.user.json"
    if not settings.exists():
        return ""
    return json.loads(settings.read_text(encoding="utf-8-sig")).get("email", "").strip().casefold()


def vault_service():
    profile = profile_root().name
    return "JARVIS" if profile == DEFAULT_PROFILE else f"JARVIS.profile.{profile}"


def get_user_display_name() -> str:
    try:
        from core.profile_manager import get_profile_metadata
        name = get_profile_metadata().get("display_name")
        return name.strip() if isinstance(name, str) and name.strip() else "User"
    except Exception:
        return "User"


def is_default_profile() -> bool:
    return profile_root().name == DEFAULT_PROFILE


def default_personal_email() -> str:
    try:
        import json
        role_map = profile_root() / "integrations" / "chrome_role_map.json"
        if role_map.is_file():
            data = json.loads(role_map.read_text(encoding="utf-8-sig"))
            em = str((data.get("personal") or {}).get("account_email") or "").strip().casefold()
            if em:
                return em
    except (OSError, ValueError, TypeError) as exc:
        import logging
        logging.getLogger("JARVIS.UserStorage").warning("default_personal_email read error: %s", type(exc).__name__)
    return ""


def default_college_email() -> str:
    return academic_email() or ""

