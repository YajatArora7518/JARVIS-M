import json, os
from pathlib import Path
from core.user_storage import profile_root, vault_service, DEFAULT_PROFILE

_CONFIG_DIR  = Path(__file__).parent
_CONFIG_PATH = _CONFIG_DIR / "api_keys.json"
_EXAMPLE_PATH = _CONFIG_DIR / "api_keys.example.json"
_RUNTIME_PATH = _CONFIG_DIR / "runtime.json"

def get_runtime_config() -> dict:
    """Non-secret runtime preferences, separate from API credentials."""
    try:
        data = json.loads(_RUNTIME_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}

def get_config() -> dict:
    data = {}
    if profile_root().name != DEFAULT_PROFILE:
        return data
    if _CONFIG_PATH.exists():
        try:
            with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            pass
    elif _EXAMPLE_PATH.exists():
        try:
            with open(_EXAMPLE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            pass

    # Environment variable overrides
    if os.environ.get("GEMINI_API_KEY"):
        data["gemini_api_key"] = os.environ["GEMINI_API_KEY"]
    if os.environ.get("OPENROUTER_API_KEY"):
        data["openrouter_api_key"] = os.environ["OPENROUTER_API_KEY"]
    if os.environ.get("OS_SYSTEM"):
        data["os_system"] = os.environ["OS_SYSTEM"]

    return data

def get_api_key(key_name: str = "gemini_api_key") -> str:
    from core import smoke_isolation
    if smoke_isolation.active():
        return smoke_isolation._ephemeral_key if smoke_isolation._voice and key_name.lower()=="gemini_api_key" else ""
    import logging as _logging
    env_name = key_name.upper()
    try:
        import keyring
        vault_name = "GEMINI_API_KEY" if key_name.lower() in ("gemini_api_key", "google_api_key") else env_name
        vault_val = keyring.get_password(vault_service(), vault_name)
        if vault_val:
            return str(vault_val).strip()
    except Exception as exc:
        # Vault failure must never fall through to default/env or cross-profile secrets.
        _logging.getLogger("JARVIS.Config").warning(
            "operation=vault_lookup phase=keyring outcome=error exception_class=%s",
            type(exc).__name__,
        )
        return ""
    try:
        active_profile = profile_root().name
    except Exception as exc:
        _logging.getLogger("JARVIS.Config").warning(
            "operation=vault_lookup phase=profile_root outcome=error exception_class=%s",
            type(exc).__name__,
        )
        return ""
    if active_profile != DEFAULT_PROFILE:
        return ""
    if os.environ.get(env_name):
        return os.environ[env_name].strip()
    if key_name.lower() in ("gemini_api_key", "google_api_key"):
        for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            val = os.environ.get(name, "").strip()
            if val:
                return val
    cfg = get_config()
    val = cfg.get(key_name, "")
    if val and not str(val).lower().startswith(("your_", "replace_")):
        return str(val).strip()
    return ""

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"

def get_model_name() -> str:
    return os.environ.get("GEMINI_MODEL") or get_runtime_config().get("text_model", DEFAULT_GEMINI_MODEL)

def get_live_model_name() -> str:
    return os.environ.get("GEMINI_LIVE_MODEL") or get_runtime_config().get("live_model", "models/gemini-2.5-flash-native-audio-latest")

def get_os() -> str:
    """Returns: 'windows' | 'mac' | 'linux'"""
    return get_config().get("os_system", "windows").lower()

def is_windows() -> bool: return get_os() == "windows"
def is_mac()     -> bool: return get_os() == "mac"
def is_linux()   -> bool: return get_os() == "linux"
