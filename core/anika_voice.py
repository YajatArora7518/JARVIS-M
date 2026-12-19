"""Charon-only voice settings shim (rc.10).

All non-Charon voice outputs (Anika, OmniVoice/Hinglish, Indic, SAPI, pyttsx3) were removed
per owner requirement. Gemini Charon is ALWAYS the only spoken voice.
"""
import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

from core.storage_security import atomic_write_json
from core.user_storage import profile_root

ANIKA_UNAVAILABLE = "REMOVED_CHARON_ONLY"
ANIKA_NAME = "Removed (Charon-only policy)"
logger = logging.getLogger("JARVIS.Voice")


@dataclass(frozen=True)
class VoiceSettings:
    voice: str = "original"
    preview: str = ""
    volume: int = 100


def _settings_path():
    return profile_root() / "settings" / "voice.json"


def saved_voice_settings():
    """Always returns Charon ('original'); preserves saved volume only."""
    return _read_settings(_settings_path())


def _read_settings(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        volume = data.get("volume", 100)
        if type(volume) is not int or not 0 <= volume <= 100:
            volume = 100
        return VoiceSettings("original", "", volume)
    except FileNotFoundError:
        return VoiceSettings()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        logger.warning("Voice settings could not be read (%s). Using original Charon mode.", type(error).__name__)
        return VoiceSettings(voice="original")


def _session_voice(_path):
    return "original"


_session_voice.cache_clear = lambda: None  # compatibility for tests calling cache_clear()


def active_voice():
    """Always returns 'original' (Gemini Charon)."""
    return "original"


def save_voice_settings(settings):
    vol = getattr(settings, "volume", 100)
    if type(vol) is not int or not 0 <= vol <= 100:
        vol = 100
    return atomic_write_json(_settings_path(), asdict(VoiceSettings("original", "", vol)), create_backup=False)


def read_preview(_path):
    raise ValueError("Non-Charon local voice previews were removed (Charon-only policy).")
