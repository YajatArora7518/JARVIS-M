"""Profile selection and local playback assets for the Anika voice."""
import json
import logging
import wave
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from core.storage_security import atomic_write_json
from core.user_storage import profile_root

ANIKA_UNAVAILABLE = "ANIKA_OFFLINE_UNAVAILABLE"
ANIKA_NAME = "Anika — Clear, Warm and Professional"
logger = logging.getLogger("JARVIS.Voice")


@dataclass(frozen=True)
class VoiceSettings:
    voice: str = "original"
    preview: str = ""
    volume: int = 100


def _settings_path():
    return profile_root() / "settings" / "voice.json"


def saved_voice_settings():
    """Read on-disk settings without changing the voice of a running session."""
    return _read_settings(_settings_path())


def _read_settings(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        voice = data["voice"]
        preview = data.get("preview", "")
        volume = data.get("volume", 100)
        if (voice not in ("original", "anika", "hinglish") or not isinstance(preview, str)
                or type(volume) is not int or not 0 <= volume <= 100):
            raise ValueError("Invalid voice settings")
        return VoiceSettings(voice, preview, volume)
    except FileNotFoundError:
        return VoiceSettings()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        logger.warning("Voice settings could not be read (%s). Using original Charon mode.", type(error).__name__)
        return VoiceSettings(voice="original")


@lru_cache(maxsize=16)
def _session_voice(path):
    return _read_settings(path).voice


def active_voice():
    """A voice change takes effect together with audio routing at process restart."""
    return _session_voice(_settings_path())


def save_voice_settings(settings):
    active_voice()  # Pin the live selection before saving a choice for the next launch.
    return atomic_write_json(_settings_path(), asdict(settings), create_backup=False)


def read_preview(path):
    """Decode the supplied WAV by header, including a WAV named with an MP3 suffix."""
    with Path(path).open("rb") as source, wave.open(source, "rb") as wav:
        rate, frames = wav.getframerate(), wav.getnframes()
        if (wav.getnchannels() != 1 or wav.getsampwidth() != 2 or wav.getcomptype() != "NONE"
                or rate not in (16000, 22050, 24000, 32000, 44100, 48000) or not 0 < frames <= 30 * rate):
            raise ValueError("Preview must be a mono 16-bit PCM WAV up to 30 seconds long")
        audio = wav.readframes(frames)
        if len(audio) != frames * 2 or not any(audio):
            raise ValueError("Preview PCM is truncated or silent")
        return audio, rate
