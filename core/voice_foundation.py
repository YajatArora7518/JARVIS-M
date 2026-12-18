"""Small, dependency-free voice state helpers and low-latency audio infrastructure.
Preserves original natural voice identity, models, and personality while providing
resilient microphone state management, real-time barge-in, format conversion, and latency metrics.
"""
from __future__ import annotations

import collections
import enum
import math
import re
import struct
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple


_WAKE_PATTERN = re.compile(
    r"^\s*(?:(?:hey|hi|hello|ok|okay|ओके|हे|हेलो)[,\s]+)?"
    r"(?:jarvis|jervis|जार्विस|जारविस|जर्विस)"
    r"(?=$|[\s,.:!?।])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class WakeMatch:
    matched: bool
    confidence: float
    command: str
    phrase: str = ""


class WakeWordDetector:
    """Match addressed speech after transcription, not during idle audio capture."""

    def __init__(self, sensitivity: float = 0.8):
        self.sensitivity = max(0.0, min(1.0, float(sensitivity)))

    def detect(self, text: str) -> WakeMatch:
        clean = " ".join(str(text or "").split()).strip()
        match = _WAKE_PATTERN.search(clean)
        if not match:
            try:
                from core.multilingual_normalizer import normalize_for_routing
                norm = normalize_for_routing(clean)
            except Exception:
                norm = clean
            match_norm = _WAKE_PATTERN.search(norm) if norm != clean else None
            if not match_norm:
                return WakeMatch(False, 0.0, clean)
            phrase = norm[match_norm.start():match_norm.end()].strip(" ,.:!?")
            command = (norm[:match_norm.start()] + " " + norm[match_norm.end():]).strip(" ,.:!?")
            confidence = 0.95 if phrase.casefold() == "jarvis" else 0.9
            return WakeMatch(confidence >= self.sensitivity, confidence, command or norm, phrase)
        phrase = clean[match.start():match.end()].strip(" ,.:!?")
        command = (clean[:match.start()] + " " + clean[match.end():]).strip(" ,.:!?")
        try:
            from core.multilingual_normalizer import normalize_for_routing
            command = normalize_for_routing(command)
        except Exception:
            pass
        confidence = 0.95 if phrase.casefold() == "jarvis" else 0.9
        return WakeMatch(confidence >= self.sensitivity, confidence, command, phrase)


@dataclass
class ConversationState:
    timeout_seconds: float = 30.0
    active: bool = False
    deadline: float = 0.0

    def activate(self, now: Optional[float] = None) -> None:
        current = time.monotonic() if now is None else now
        self.active = True
        self.deadline = current + max(0.0, self.timeout_seconds)

    def pause(self) -> None:
        self.active = False
        self.deadline = 0.0

    def expired(self, now: Optional[float] = None) -> bool:
        if not self.active:
            return False
        current = time.monotonic() if now is None else now
        return current >= self.deadline

    def refresh(self, now: Optional[float] = None) -> None:
        if self.active:
            self.activate(now)


def audio_rms_int16(data: bytes) -> float:
    """Return a cheap integer PCM RMS without importing NumPy."""
    if not data or len(data) < 2:
        return 0.0
    values = memoryview(data).cast("h")
    mean_square = sum(sample * sample for sample in values) / len(values)
    return mean_square ** 0.5


# ── MICROPHONE STATE MACHINE (TASK 6) ───────────────────────────────────────

class MicState(str, enum.Enum):
    STOPPED = "STOPPED"
    INITIALIZING = "INITIALIZING"
    READY = "READY"
    LISTENING = "LISTENING"
    RECOVERING = "RECOVERING"
    FAILED = "FAILED"
    MUTED = "MUTED"


class MicrophoneStateMachine:
    """State machine governing microphone capture, failure detection, and automatic recovery.
    
    Prevents infinite restart loops, duplicate streams, and unhandled 'Default microphone stream stopped' errors.
    """

    def __init__(
        self,
        max_recovery_attempts: int = 5,
        base_backoff_seconds: float = 0.5,
        max_backoff_seconds: float = 8.0,
        on_state_change: Optional[Callable[[MicState, MicState], None]] = None,
    ):
        self._state = MicState.STOPPED
        self.max_recovery_attempts = max_recovery_attempts
        self.base_backoff_seconds = base_backoff_seconds
        self.max_backoff_seconds = max_backoff_seconds
        self.recovery_attempts = 0
        self._last_state_change = time.monotonic()
        self._error_history: Deque[Tuple[float, str]] = collections.deque(maxlen=20)
        self.on_state_change = on_state_change

    @property
    def state(self) -> MicState:
        return self._state

    def set_state(self, new_state: MicState, error_msg: Optional[str] = None) -> bool:
        """Transitions state, records history, and fires notification callbacks."""
        old_state = self._state
        if old_state == new_state:
            return True

        if error_msg:
            self._error_history.append((time.time(), error_msg))

        if new_state in (MicState.READY, MicState.LISTENING):
            # Successful operational state resets recovery attempts
            self.recovery_attempts = 0

        self._state = new_state
        self._last_state_change = time.monotonic()

        if self.on_state_change:
            try:
                self.on_state_change(old_state, new_state)
            except Exception:
                pass
        return True

    def record_error_and_request_recovery(self, error: Exception | str) -> Tuple[bool, float]:
        """Assesses stream failure and returns (can_recover, backoff_seconds)."""
        err_str = str(error)
        self._error_history.append((time.time(), err_str))
        self.recovery_attempts += 1

        if self.recovery_attempts > self.max_recovery_attempts:
            self.set_state(MicState.FAILED, f"Exceeded max recovery attempts ({self.max_recovery_attempts}): {err_str}")
            return False, 0.0

        backoff = min(
            self.max_backoff_seconds,
            self.base_backoff_seconds * (2 ** (self.recovery_attempts - 1))
        )
        self.set_state(MicState.RECOVERING, f"Recovery attempt {self.recovery_attempts}: {err_str}")
        return True, backoff

    def reset(self):
        """Resets recovery counters and sets state to STOPPED."""
        self.recovery_attempts = 0
        self.set_state(MicState.STOPPED)

    def get_diagnostics(self) -> Dict[str, Any]:
        """Safe non-confidential diagnostics for health checks and HUD telemetry."""
        return {
            "state": self._state.value,
            "recovery_attempts": self.recovery_attempts,
            "max_recovery_attempts": self.max_recovery_attempts,
            "recent_errors_count": len(self._error_history),
            "last_error": self._error_history[-1][1] if self._error_history else None,
            "seconds_in_state": round(time.monotonic() - self._last_state_change, 2),
        }


# ── AUDIO FORMAT CONVERSION (TASK 3) ───────────────────────────────────────

class AudioFormatConverter:
    """PCM audio format conversion utilities without requiring heavy C extensions."""

    @staticmethod
    def stereo_to_mono_pcm16(data: bytes) -> bytes:
        """Converts interleaved 16-bit PCM stereo (L, R) to mono by averaging channels."""
        if not data or len(data) < 4:
            return b""
        sample_count = len(data) // 4
        # Unpack as signed 16-bit integers
        unpacked = struct.unpack(f"<{sample_count * 2}h", data[:sample_count * 4])
        # Average left (even) and right (odd) channels
        mono = [int((unpacked[i * 2] + unpacked[i * 2 + 1]) / 2) for i in range(sample_count)]
        return struct.pack(f"<{sample_count}h", *mono)

    @staticmethod
    def mono_to_stereo_pcm16(data: bytes) -> bytes:
        """Duplicates mono 16-bit PCM channel into both Left and Right channels."""
        if not data or len(data) < 2:
            return b""
        sample_count = len(data) // 2
        unpacked = struct.unpack(f"<{sample_count}h", data[:sample_count * 2])
        stereo = []
        for s in unpacked:
            stereo.extend((s, s))
        return struct.pack(f"<{sample_count * 2}h", *stereo)

    @staticmethod
    def resample_pcm16(data: bytes, in_rate: int, out_rate: int) -> bytes:
        """Linear-interpolation resampler for 16-bit mono PCM audio.
        
        Handles standard conversions: 44.1kHz / 48kHz -> 16kHz (mic capture)
        and 24kHz -> 44.1kHz / 48kHz (speaker playback).
        """
        if not data or in_rate <= 0 or out_rate <= 0 or in_rate == out_rate:
            return data
        num_in_samples = len(data) // 2
        if num_in_samples < 2:
            return data

        in_samples = struct.unpack(f"<{num_in_samples}h", data[:num_in_samples * 2])
        ratio = float(in_rate) / float(out_rate)
        num_out_samples = int(num_in_samples / ratio)
        if num_out_samples <= 0:
            return b""

        out_samples = [0] * num_out_samples
        for i in range(num_out_samples):
            in_pos = i * ratio
            idx = int(in_pos)
            frac = in_pos - idx
            if idx + 1 < num_in_samples:
                sample_val = in_samples[idx] * (1.0 - frac) + in_samples[idx + 1] * frac
            else:
                sample_val = in_samples[idx] if idx < num_in_samples else in_samples[-1]
            # Clamp to 16-bit signed integer limits
            out_samples[i] = max(-32768, min(32767, int(sample_val)))

        return struct.pack(f"<{num_out_samples}h", *out_samples)


# ── REAL-TIME BARGE-IN & INTERRUPTION (TASK 4) ─────────────────────────────

class BargeInCoordinator:
    """Coordinates immediate speech barge-in interruption across audio threads and WebSocket."""

    DEFAULT_BARGE_IN_WORDS = frozenset({
        "stop", "chup", "bas", "wait", "ruk", "pause", "cancel",
        "arrey ruk", "ruk ja", "ruko", "chup ho ja", "quiet", "shh",
        "shutup", "sun", "suno", "ab ruk", "jarvis ruk", "hey jarvis ruk"
    })

    def __init__(self, custom_words: Optional[set] = None):
        self.barge_in_words = set(custom_words or self.DEFAULT_BARGE_IN_WORDS)
        self.speech_generation = 0
        self._interruption_count = 0
        self._last_interruption_time = 0.0

    def is_barge_in(self, text: str) -> bool:
        """Evaluates whether transcript or phrase constitutes an interruption directive."""
        if not text:
            return False
        try:
            from core.multilingual_normalizer import normalize_for_routing
            norm_text = normalize_for_routing(str(text))
        except Exception:
            norm_text = str(text)
        clean = " ".join(re.findall(r"[\w\u0900-\u097F]+", norm_text.casefold())).strip()
        if not clean:
            return False

        # Direct full-phrase match
        if clean in self.barge_in_words:
            return True

        # Explicit multi-word speech-stop phrases
        for phrase in ("ruk ja", "chup ho", "ab ruk", "wait kar", "ruk jao", "stop speaking", "stop talking", "bas karo"):
            if phrase in clean:
                return True

        # Only treat leading stop/cancel tokens as barge-in when there is no substantive command payload.
        tokens = clean.split()
        lead_fillers = {"jarvis", "jervis", "hey", "hi", "ok", "okay", "arrey", "ab", "please", "zara", "boss", "sir"}
        idx = 0
        while idx < len(tokens) and tokens[idx] in lead_fillers:
            idx += 1
        rem = tokens[idx:]
        if not rem:
            return False
        trailing_fillers = {"it", "now", "please", "karo", "do", "kar", "yaar", "bhai", "sir"}
        if len(rem) <= 2 and rem[0] in self.barge_in_words and all(t in (self.barge_in_words | trailing_fillers) for t in rem):
            return True

        return False

    def trigger_interruption(self) -> int:
        """Increments speech generation to instantly invalidate pending and playing chunks."""
        self.speech_generation += 1
        self._interruption_count += 1
        self._last_interruption_time = time.monotonic()
        return self.speech_generation

    def get_stats(self) -> Dict[str, Any]:
        return {
            "speech_generation": self.speech_generation,
            "total_interruptions": self._interruption_count,
            "last_interruption_timestamp": self._last_interruption_time,
        }


# ── LOW-LATENCY BOUNDED AUDIO QUEUE (TASK 2) ───────────────────────────────

class DropOldestAudioQueue:
    """Thread-safe bounded audio buffer that drops oldest frames when full.
    
    Prevents latency accumulation and audio delay drift during processing spikes.
    """

    def __init__(self, maxsize: int = 50):
        import threading
        self._lock = threading.Lock()
        self.maxsize = max(5, int(maxsize))
        self._deque: Deque[Any] = collections.deque(maxlen=self.maxsize)
        self._dropped_count = 0

    def put(self, item: Any) -> bool:
        """Pushes an item; if at capacity, the oldest item is discarded automatically."""
        with self._lock:
            if len(self._deque) >= self.maxsize:
                self._dropped_count += 1
            self._deque.append(item)
            return True

    def get_nowait(self) -> Optional[Any]:
        """Pops and returns the oldest item, or None if empty."""
        with self._lock:
            try:
                return self._deque.popleft()
            except IndexError:
                return None

    def clear(self):
        """Flushes all queued items immediately (e.g. on barge-in)."""
        with self._lock:
            self._deque.clear()

    @property
    def qsize(self) -> int:
        with self._lock:
            return len(self._deque)

    def is_empty(self) -> bool:
        with self._lock:
            return len(self._deque) == 0

    @property
    def dropped_count(self) -> int:
        with self._lock:
            return self._dropped_count


# ── AUDIO LATENCY INSTRUMENTATION (TASK 12) ────────────────────────────────

class AudioLatencyTracker:
    """Measures and records voice pipeline latency metrics without overhead."""

    def __init__(self, window_size: int = 100):
        self._measurements: Dict[str, Deque[float]] = {
            "mic_to_queue": collections.deque(maxlen=window_size),
            "first_audio": collections.deque(maxlen=window_size),
            "turnaround": collections.deque(maxlen=window_size),
            "barge_in": collections.deque(maxlen=window_size),
        }

    def record(self, metric: str, duration_ms: float):
        """Records a millisecond duration measurement."""
        if metric in self._measurements and duration_ms >= 0:
            self._measurements[metric].append(float(duration_ms))

    def get_summary(self, metric: str) -> Dict[str, float]:
        """Calculates count, median, p95, min, max for a given metric."""
        samples = list(self._measurements.get(metric, []))
        if not samples:
            return {"count": 0, "median": 0.0, "p95": 0.0, "min": 0.0, "max": 0.0}
        samples.sort()
        count = len(samples)
        median = samples[count // 2]
        p95_idx = min(count - 1, int(count * 0.95))
        p95 = samples[p95_idx]
        return {
            "count": count,
            "median": round(median, 2),
            "p95": round(p95, 2),
            "min": round(samples[0], 2),
            "max": round(samples[-1], 2),
        }

    def get_all_metrics(self) -> Dict[str, Dict[str, float]]:
        return {k: self.get_summary(k) for k in self._measurements}

