"""Local PCM turn boundaries. No network speech recognition."""
import re
from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root


def silence_ms():
    data = safe_read_json(profile_root()/"settings"/"turns.json", default={})
    value = data.get("ms") if isinstance(data,dict) else None
    return value if isinstance(value,int) and 800 <= value <= 3000 else 1500


def save_silence(value):
    if not 800 <= value <= 3000:
        raise ValueError("Invalid listening pause")
    atomic_write_json(profile_root()/"settings"/"turns.json",{"ms":value})


def unclear(text,meta):
    return (float(meta.get("avg_logprob") or 0) < -1.15
            or float(meta.get("avg_no_speech_prob") or 0) > .72
            or bool(re.search(r"(?:क्या\s+ताई\s*में|kya\s+tai\s+me|(?:^|\s)(\w+)(?:\s+\1){3,}(?:\s|$))",text,re.I)))


def time_question(text):
    return bool(re.fullmatch(r"(?:(?:hey )?(?:jarvis|जार्विस)[, ]+)?(?:what(?:'s| is) (?:the )?(?:current )?time(?: is it)?|what time is it|(?:abhi )?time kya (?:hai|h|hua hai)|(?:अभी )?टाइम क्या है|(?:अभी )?कितने बजे हैं)(?:[, ]+(?:jarvis|जार्विस))?[?.!। ]*",text.strip(),re.I))


def unfinished(text):
    words = text.lower().rstrip(".,!? ।").split()
    return bool(words and words[-1] in "aur matlab to so and because um or और मतलब तो क्योंकि".split())


def is_speech_frame(rms: float, vad_speech: bool | None = None, threshold: float = 500) -> bool:
    """Combine RMS energy gate with optional VAD decision (fail-safe non-speech when VAD rejects).

    Note: Without a live neural VAD stream (`vad_speech is None`), energy-only gating
    (`rms > threshold`) applies and transient loud noises are guarded by the 0.19s
    sustained-speech window in Turn.sample().
    """
    if vad_speech is False:
        return False
    return float(rms) > threshold


class Turn:
    def __init__(self):
        self.reset()

    def reset(self):
        self.state = "IDLE"
        self.voiced = self.quiet = 0
        self.extended = False
        self.interrupted = False

    def sample(self, rms, duration, playing, engine, *, vad_speech: bool | None = None):
        if not playing:
            engine.ducked = False
        if not is_speech_frame(rms, vad_speech=vad_speech):
            self.voiced = 0
            self.quiet += duration
            engine.ducked = False
            if self.state == "IDLE":
                self.state = "LISTENING"
            return False
        self.quiet = 0
        self.extended = False
        confirmed = False
        self.voiced += duration
        if playing and not self.interrupted:
            self.state = "SPEAKING"
            engine.ducked = True
            if self.voiced < .19:
                return False
            self.interrupted = confirmed = True
            engine.barge_in_stop()
            engine.ducked = False
        self.state = "USER_SPEAKING"
        return confirmed

    def ready(self,ms):
        return self.quiet >= ms/1000 + (1.25 if self.extended else 0)


def attenuate(engine,pcm):
    if not getattr(engine,"ducked",False):
        return pcm
    from array import array
    return array("h",(int(v*.15) for v in memoryview(pcm).cast("h"))).tobytes()
