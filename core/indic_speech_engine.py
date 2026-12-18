"""
core/indic_speech_engine.py
High-Fidelity Indic & Hinglish Speech Synthesis Engine for J.A.R.V.I.S

Integrates:
1. Vexyl Indic-Parler-TTS (ai4bharat/indic-parler-tts) - Native Indian AI4Bharat model
   specialized in Hindi/Hinglish code-mixing and natural Indian cadence.
2. Neural Indic Streamer (edge-tts hi-IN-MadhurNeural / en-IN-PrabhatNeural) - Instant
   neural speech fallback with human warmth, zero robotic artifacts, and 0-latency.

Completely replaces legacy Windows SAPI ("dumb robot voice") with authentic,
natural Indian speech.
"""

import asyncio
import base64
import hashlib
import io
import json
import logging
import os
import threading
import time
import urllib.request
import urllib.error
from collections import OrderedDict
from typing import Optional, Callable, Tuple

import numpy as np

logger = logging.getLogger("JARVIS.IndicSpeech")

VEXYL_DEFAULT_URL = os.environ.get("VEXYL_TTS_URL", "http://127.0.0.1:8080")
DEFAULT_NEURAL_VOICE = os.environ.get("JARVIS_INDIC_NEURAL_VOICE", "hi-IN-MadhurNeural")
DEFAULT_SPEAKER_DESCRIPTION = (
    "Rohit speaks in a formal, neutral tone with precise diction and moderate speed. "
    "The recording is of very high quality with no background noise."
)


class IndicSpeechEngine:
    """Production-grade Indic & Hinglish Speech Synthesis Engine for JARVIS."""

    def __init__(self, vexyl_url: str = VEXYL_DEFAULT_URL, default_neural_voice: str = DEFAULT_NEURAL_VOICE):
        self.vexyl_url = vexyl_url.rstrip("/")
        self.default_neural_voice = default_neural_voice
        self._cache = OrderedDict()
        self._cache_lock = threading.Lock()
        self._max_cache_entries = 120
        self._vexyl_available: Optional[bool] = None
        self._last_vexyl_check = 0.0

    def check_vexyl_status(self) -> bool:
        """Check if local or remote Vexyl Indic-Parler-TTS server is running."""
        now = time.monotonic()
        if now - self._last_vexyl_check < 15.0 and self._vexyl_available is not None:
            return self._vexyl_available

        self._last_vexyl_check = now
        try:
            req = urllib.request.Request(
                f"{self.vexyl_url}/stats",
                headers={"User-Agent": "JARVIS-IndicSpeech/1.0"},
            )
            with urllib.request.urlopen(req, timeout=1.2) as resp:
                self._vexyl_available = resp.status in (200, 204)
                return self._vexyl_available
        except Exception:
            self._vexyl_available = False
            return False

    def _get_cache_key(self, text: str, voice_or_style: str) -> str:
        raw = f"{text.strip().lower()}|{voice_or_style}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    def _synthesize_vexyl_sync(self, text: str, description: str = DEFAULT_SPEAKER_DESCRIPTION) -> Optional[Tuple[bytes, int]]:
        """Request synthesis from Vexyl Indic-Parler-TTS REST endpoint."""
        try:
            payload = json.dumps({
                "text": text,
                "language": "hi-IN",
                "style": "formal",
                "description": description,
            }).encode("utf-8")

            req = urllib.request.Request(
                f"{self.vexyl_url}/batch/synthesize",
                data=payload,
                headers={"Content-Type": "application/json", "User-Agent": "JARVIS-IndicSpeech/1.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30.0) as resp:
                if resp.status not in (200, 201, 202):
                    return None
                data = json.loads(resp.read().decode("utf-8"))

            job_id = data.get("job_id")
            if not job_id:
                return None

            # Poll for completion if queued
            if data.get("status") == "completed" and data.get("audio_b64"):
                wav_bytes = base64.b64decode(data["audio_b64"])
                return wav_bytes, int(data.get("sample_rate", 22050))

            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                poll_req = urllib.request.Request(f"{self.vexyl_url}/batch/status/{job_id}")
                with urllib.request.urlopen(poll_req, timeout=5.0) as poll_resp:
                    poll_data = json.loads(poll_resp.read().decode("utf-8"))
                    if poll_data.get("status") == "completed" and poll_data.get("audio_b64"):
                        wav_bytes = base64.b64decode(poll_data["audio_b64"])
                        return wav_bytes, int(poll_data.get("sample_rate", 22050))
                    elif poll_data.get("status") == "failed":
                        return None
                time.sleep(0.1)
        except Exception as e:
            logger.debug("Vexyl Indic-Parler-TTS call failed: %s", e)
            return None
        return None

    def _synthesize_neural_sync(self, text: str, voice: Optional[str] = None) -> Optional[Tuple[np.ndarray, int]]:
        """Synthesize using Edge Neural Indian voice (hi-IN-MadhurNeural / en-IN-PrabhatNeural)."""
        selected_voice = voice or self.default_neural_voice
        try:
            import edge_tts
            import miniaudio

            async def _run():
                comm = edge_tts.Communicate(text, selected_voice)
                chunks = []
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        chunks.append(chunk["data"])
                return b"".join(chunks)

            raw_mp3 = asyncio.run(_run())
            if not raw_mp3:
                return None

            decoded = miniaudio.decode(raw_mp3)
            samples = np.frombuffer(decoded.samples, dtype=np.int16)
            if decoded.nchannels == 2:
                samples = samples[::2]  # mono
            return samples, decoded.sample_rate
        except Exception as e:
            logger.warning("Neural Indic TTS synthesis failed: %s", e)
            return None

    def synthesize_and_play(
        self,
        text: str,
        stop_event: Optional[threading.Event] = None,
        on_playing_cb: Optional[Callable[[], None]] = None,
        volume: int = 100,
        voice: Optional[str] = None,
    ) -> Tuple[bool, str]:
        """
        Synthesize and play Hinglish speech without robotic artifacts.
        Tries Vexyl Indic-Parler-TTS first, then Neural Indic.
        Supports instant barge-in via stop_event.
        """
        clean_text = text.strip()
        if not clean_text:
            return False, "Empty text"

        cache_key = self._get_cache_key(clean_text, voice or "default")
        cached_item = None
        with self._cache_lock:
            if cache_key in self._cache:
                cached_item = self._cache[cache_key]

        samples: Optional[np.ndarray] = None
        sample_rate: int = 44100
        provider = "Neural Indic (Madhur)"

        if cached_item is not None:
            samples, sample_rate, provider = cached_item
            logger.debug("[IndicSpeech] Cache hit for '%s...'", clean_text[:30])
        else:
            # 1. Try Vexyl Indic-Parler-TTS if active
            if self.check_vexyl_status():
                res = self._synthesize_vexyl_sync(clean_text)
                if res is not None:
                    wav_bytes, sr = res
                    try:
                        import miniaudio
                        decoded = miniaudio.decode(wav_bytes)
                        samples = np.frombuffer(decoded.samples, dtype=np.int16)
                        if decoded.nchannels == 2:
                            samples = samples[::2]
                        sample_rate = decoded.sample_rate
                        provider = "Vexyl Indic-Parler-TTS (ai4bharat)"
                    except Exception:
                        samples = None

            # 2. Fall back to Neural Indic (hi-IN-MadhurNeural)
            if samples is None:
                res = self._synthesize_neural_sync(clean_text, voice)
                if res is not None:
                    samples, sample_rate = res
                    provider = f"Neural Indic ({voice or self.default_neural_voice})"

            if samples is not None:
                with self._cache_lock:
                    self._cache[cache_key] = (samples, sample_rate, provider)
                    if len(self._cache) > self._max_cache_entries:
                        self._cache.popitem(last=False)

        if samples is None or len(samples) == 0:
            return False, "Synthesis failed on all neural backends"

        if stop_event and stop_event.is_set():
            return False, "Cancelled before playback"

        # Apply volume
        if volume != 100:
            vol_factor = max(0.0, min(1.0, volume / 100.0))
            samples = (samples.astype(np.float32) * vol_factor).astype(np.int16)

        # Output via sounddevice with small chunk writes for responsive barge-in
        try:
            import sounddevice as sd

            if on_playing_cb:
                try:
                    on_playing_cb()
                except Exception:
                    pass

            step = int(sample_rate * 0.05)  # 50ms chunk
            raw_pcm = samples.tobytes()
            step_bytes = step * 2  # 16-bit = 2 bytes per sample

            with sd.RawOutputStream(samplerate=sample_rate, channels=1, dtype="int16") as stream:
                for offset in range(0, len(raw_pcm), step_bytes):
                    if stop_event and stop_event.is_set():
                        stream.abort()
                        logger.info("[IndicSpeech] Playback stopped by barge-in.")
                        return True, provider
                    chunk = raw_pcm[offset:offset + step_bytes]
                    stream.write(chunk)

            logger.info("[IndicSpeech] Completed playback via %s (%.2fs)", provider, len(samples) / sample_rate)
            return True, provider
        except Exception as e:
            logger.error("[IndicSpeech] Sound playback failed: %s", e)
            return False, f"Playback error: {type(e).__name__}"


_GLOBAL_INDIC_ENGINE: Optional[IndicSpeechEngine] = None
_INDIC_LOCK = threading.Lock()


def get_indic_speech_engine() -> IndicSpeechEngine:
    """Thread-safe singleton getter."""
    global _GLOBAL_INDIC_ENGINE
    with _INDIC_LOCK:
        if _GLOBAL_INDIC_ENGINE is None:
            _GLOBAL_INDIC_ENGINE = IndicSpeechEngine()
        return _GLOBAL_INDIC_ENGINE
