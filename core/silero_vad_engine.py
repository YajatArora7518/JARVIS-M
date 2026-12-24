"""core/silero_vad_engine.py
Lightweight local Silero VAD (snakers4/silero-vad v6.3, ONNX CPU backend).

Provides:
  - Speech onset / completion detection & silence segmentation
  - Configurable threshold, min speech duration, silence hang time & pre-roll buffer
  - Echo-suppression gate (pause speech triggers while assistant TTS is playing)
  - Zero GPU contention; lazy single-instance model initialization
"""
from __future__ import annotations

import collections
import logging
import threading
import time
from dataclasses import dataclass
from typing import Deque, List, Optional, Tuple

import numpy as np

logger = logging.getLogger("JARVIS.SileroVAD")

SAMPLE_RATE = 16000
FRAME_SAMPLES = 512  # 32 ms @ 16 kHz (exact Silero VAD v5/v6 window size)


@dataclass
class VADSegmentEvent:
    event: str  # "none" | "speech_start" | "speech_active" | "speech_end"
    probability: float
    audio_pcm16: Optional[bytes] = None
    duration_ms: float = 0.0


class SileroVADEngine:
    """Thread-safe streaming Silero VAD wrapper with pre-roll buffering & RMS fallback."""

    def __init__(
        self,
        *,
        threshold: float = 0.50,
        end_threshold: float = 0.35,
        silence_duration_ms: int = 700,
        min_speech_ms: int = 200,
        pre_roll_ms: int = 280,
        sample_rate: int = SAMPLE_RATE,
        use_onnx: bool = True,
    ):
        self.threshold = max(0.05, min(0.95, float(threshold)))
        self.end_threshold = max(0.02, min(self.threshold, float(end_threshold)))
        self.silence_duration_ms = max(150, int(silence_duration_ms))
        self.min_speech_ms = max(64, int(min_speech_ms))
        self.sample_rate = int(sample_rate)
        self.use_onnx = bool(use_onnx)

        frame_ms = (FRAME_SAMPLES / float(self.sample_rate)) * 1000.0
        self._frame_ms = frame_ms
        self._pre_roll_frames = max(1, int(round(pre_roll_ms / frame_ms)))
        self._silence_frames_limit = max(2, int(round(self.silence_duration_ms / frame_ms)))
        self._min_speech_frames = max(1, int(round(self.min_speech_ms / frame_ms)))

        self._lock = threading.Lock()
        self._model = None
        self._backend = "uninitialized"
        self._in_speech = False
        self._silence_count = 0
        self._speech_frames: List[bytes] = []
        self._pre_roll: Deque[bytes] = collections.deque(maxlen=self._pre_roll_frames)
        self._echo_suppressed = False
        self._latencies_ms: Deque[float] = collections.deque(maxlen=200)

    def _ensure_model(self) -> str:
        if self._model is not None or self._backend == "rms_fallback":
            return self._backend
        try:
            from silero_vad import load_silero_vad
            self._model = load_silero_vad(onnx=self.use_onnx)
            self._backend = "silero_onnx" if self.use_onnx else "silero_torch"
            logger.info("[SileroVAD] Loaded backend=%s", self._backend)
        except Exception as exc:
            logger.warning("[SileroVAD] Model unavailable (%s); falling back to RMS energy gate.", type(exc).__name__)
            self._model = None
            self._backend = "rms_fallback"
        return self._backend

    def backend_name(self) -> str:
        return self._backend

    def set_echo_suppressed(self, suppressed: bool) -> None:
        with self._lock:
            self._echo_suppressed = bool(suppressed)
            if suppressed:
                self._reset_stream_unlocked()

    def reset(self) -> None:
        with self._lock:
            self._reset_stream_unlocked()

    def _reset_stream_unlocked(self) -> None:
        self._in_speech = False
        self._silence_count = 0
        self._speech_frames.clear()
        self._pre_roll.clear()
        if self._model is not None and hasattr(self._model, "reset_states"):
            try:
                self._model.reset_states()
            except Exception:
                pass

    def speech_probability(self, pcm16_frame: bytes) -> float:
        """Compute speech probability [0.0..1.0] for one 16 kHz mono int16 frame (512 samples)."""
        if not pcm16_frame or len(pcm16_frame) < 2:
            return 0.0
        t0 = time.perf_counter()
        backend = self._ensure_model()
        arr = np.frombuffer(pcm16_frame, dtype=np.int16).astype(np.float32) / 32768.0
        if arr.size != FRAME_SAMPLES:
            if arr.size < FRAME_SAMPLES:
                arr = np.pad(arr, (0, FRAME_SAMPLES - arr.size))
            else:
                arr = arr[:FRAME_SAMPLES]
        prob = 0.0
        if backend in ("silero_onnx", "silero_torch") and self._model is not None:
            try:
                import torch
                tensor = torch.from_numpy(arr)
                prob = float(self._model(tensor, self.sample_rate).item())
            except Exception as exc:
                logger.warning("[SileroVAD] Inference error (%s); using RMS fallback.", type(exc).__name__)
                rms = float(np.sqrt(np.mean(arr * arr)))
                prob = min(1.0, rms * 10.0)
        else:
            rms = float(np.sqrt(np.mean(arr * arr)))
            prob = min(1.0, rms * 10.0)
        self._latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        return max(0.0, min(1.0, prob))

    def process_frame(self, pcm16_frame: bytes) -> VADSegmentEvent:
        """Feed one 512-sample int16 frame and emit speech onset/active/end segments."""
        with self._lock:
            if self._echo_suppressed:
                return VADSegmentEvent(event="none", probability=0.0)
            prob = self.speech_probability(pcm16_frame)
            if not self._in_speech:
                self._pre_roll.append(pcm16_frame)
                if prob >= self.threshold:
                    self._in_speech = True
                    self._silence_count = 0
                    self._speech_frames = list(self._pre_roll)
                    self._pre_roll.clear()
                    return VADSegmentEvent(event="speech_start", probability=prob)
                return VADSegmentEvent(event="none", probability=prob)

            self._speech_frames.append(pcm16_frame)
            if prob < self.end_threshold:
                self._silence_count += 1
                if self._silence_count >= self._silence_frames_limit:
                    frames = self._speech_frames
                    count = len(frames)
                    self._reset_stream_unlocked()
                    if count < self._min_speech_frames:
                        return VADSegmentEvent(event="none", probability=prob)
                    return VADSegmentEvent(
                        event="speech_end",
                        probability=prob,
                        audio_pcm16=b"".join(frames),
                        duration_ms=round(count * self._frame_ms, 1),
                    )
            else:
                self._silence_count = 0
            return VADSegmentEvent(event="speech_active", probability=prob)

    def latency_summary(self) -> Tuple[float, float]:
        """Return (median_ms, p95_ms) across recent frames."""
        if not self._latencies_ms:
            return (0.0, 0.0)
        vals = sorted(self._latencies_ms)
        n = len(vals)
        med = vals[n // 2]
        p95 = vals[min(n - 1, int(n * 0.95))]
        return (round(med, 3), round(p95, 3))


_GLOBAL_VAD: Optional[SileroVADEngine] = None
_VAD_LOCK = threading.Lock()


def get_silero_vad() -> SileroVADEngine:
    global _GLOBAL_VAD
    with _VAD_LOCK:
        if _GLOBAL_VAD is None:
            _GLOBAL_VAD = SileroVADEngine()
        return _GLOBAL_VAD
