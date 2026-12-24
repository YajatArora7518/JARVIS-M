"""core/piper_tts_engine.py
Lightweight local offline TTS using OHF-Voice/piper1-gpl (piper-tts 1.9.2).

Responsibilities:
  - Fast CPU ONNX local speech synthesis with low memory footprint
  - Bounded FIFO sentence queue (prevents overlapping/stale speech)
  - Immediate cancellation via stop() / interrupt()
  - Clean playback via sounddevice with graceful recovery when no model is downloaded yet
  - Explicit license note: piper-tts (GPL-3.0, OHF-Voice/piper1-gpl); voice model licenses vary.
"""
from __future__ import annotations

import logging
import os
import queue
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np

logger = logging.getLogger("JARVIS.PiperTTS")

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+")


def split_sentences(text: str, max_chunk: int = 260) -> List[str]:
    clean = " ".join(str(text or "").split()).strip()
    if not clean:
        return []
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(clean) if p.strip()]
    out: List[str] = []
    for p in parts:
        if len(p) <= max_chunk:
            out.append(p)
        else:
            words = p.split()
            buf: List[str] = []
            blen = 0
            for w in words:
                if buf and blen + len(w) + 1 > max_chunk:
                    out.append(" ".join(buf))
                    buf = [w]
                    blen = len(w)
                else:
                    buf.append(w)
                    blen += len(w) + 1
            if buf:
                out.append(" ".join(buf))
    return out


class PiperTTSEngine:
    """Thread-safe local Piper TTS engine with bounded queue & instant cancellation."""

    def __init__(self, *, model_path: Optional[Path] = None, max_queue: int = 16):
        self._explicit_model = Path(model_path) if model_path else None
        self._voice = None
        self._model_loaded_path: Optional[Path] = None
        self._lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._speaking = False
        self._queue: "queue.Queue[Optional[Dict[str, Any]]]" = queue.Queue(maxsize=max(2, max_queue))
        self._worker: Optional[threading.Thread] = None
        self._stop_worker = False
        self._on_audio_level: Optional[Callable[[float], None]] = None
        self._last_ttfa_ms: float = 0.0

    def is_installed(self) -> bool:
        try:
            import piper_tts  # noqa: F401
            return True
        except ImportError:
            try:
                import piper  # noqa: F401
                return True
            except ImportError:
                return False

    def find_model(self) -> Optional[Path]:
        if self._explicit_model and self._explicit_model.is_file():
            return self._explicit_model
        env_p = os.environ.get("JARVIS_PIPER_MODEL", "").strip()
        if env_p and Path(env_p).is_file():
            return Path(env_p)
        base = Path(__file__).resolve().parent.parent / "assets" / "models" / "piper"
        if base.is_dir():
            for cand in sorted(base.glob("*.onnx")):
                if cand.with_suffix(".onnx.json").is_file() or Path(str(cand) + ".json").is_file():
                    return cand
        return None

    def status(self) -> Dict[str, Any]:
        model = self.find_model()
        installed = self.is_installed()
        return {
            "installed": installed,
            "model_path": str(model) if model else None,
            "ready": bool(installed and model is not None),
            "speaking": self._speaking,
            "last_ttfa_ms": self._last_ttfa_ms,
            "license": "GPL-3.0 (OHF-Voice/piper1-gpl)",
        }

    def set_audio_level_callback(self, cb: Optional[Callable[[float], None]]) -> None:
        self._on_audio_level = cb

    def _ensure_voice(self):
        with self._lock:
            model = self.find_model()
            if model is None:
                return None
            if self._voice is not None and self._model_loaded_path == model:
                return self._voice
            try:
                try:
                    from piper_tts.voice import PiperVoice
                except ImportError:
                    from piper.voice import PiperVoice
                self._voice = PiperVoice.load(str(model))
                self._model_loaded_path = model
                logger.info("[PiperTTS] Loaded local voice model: %s", model.name)
                return self._voice
            except Exception as exc:
                logger.warning("[PiperTTS] Failed to load model %s: %s", model, type(exc).__name__)
                self._voice = None
                return None

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                return
            self._stop_worker = False
            self._worker = threading.Thread(target=self._loop, daemon=True, name="PiperTTSWorker")
            self._worker.start()

    def is_speaking(self) -> bool:
        return self._speaking

    def speak(
        self,
        text: str,
        *,
        on_complete: Optional[Callable[[bool], None]] = None,
        interrupt_existing: bool = True,
    ) -> bool:
        """Queue text sentence-by-sentence for low-latency offline playback."""
        chunks = split_sentences(text)
        if not chunks:
            return False
        if not self.is_installed() or self.find_model() is None:
            if on_complete:
                on_complete(False)
            return False
        if interrupt_existing:
            self.stop()
        self._cancel_event.clear()
        self._ensure_worker()
        for idx, chunk in enumerate(chunks):
            item = {
                "text": chunk,
                "on_complete": on_complete if idx == len(chunks) - 1 else None,
                "is_first": idx == 0,
                "queued_at": time.perf_counter(),
            }
            try:
                self._queue.put_nowait(item)
            except queue.Full:
                logger.warning("[PiperTTS] Speech queue full; dropping oldest tail chunk.")
                try:
                    self._queue.get_nowait()
                    self._queue.put_nowait(item)
                except Exception:
                    return False
        return True

    def stop(self) -> None:
        """Immediately cancel current playback & drain stale queued sentences."""
        self._cancel_event.set()
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        try:
            import sounddevice as sd
            sd.stop()
        except Exception:
            pass
        self._speaking = False

    def shutdown(self) -> None:
        self._stop_worker = True
        self.stop()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        with self._lock:
            self._voice = None
            self._model_loaded_path = None

    def _loop(self) -> None:
        import sounddevice as sd
        while not self._stop_worker:
            item = self._queue.get()
            if item is None:
                break
            cb = item.get("on_complete")
            if self._cancel_event.is_set():
                if cb:
                    cb(False)
                continue
            voice = self._ensure_voice()
            if voice is None:
                if cb:
                    cb(False)
                continue
            self._speaking = True
            ok = False
            try:
                sample_rate = int(getattr(getattr(voice, "config", None), "sample_rate", 22050) or 22050)
                first = bool(item.get("is_first"))
                t_queued = float(item.get("queued_at") or time.perf_counter())
                for audio_chunk in voice.synthesize(item["text"]):
                    if self._cancel_event.is_set():
                        break
                    pcm = getattr(audio_chunk, "audio_int16_bytes", None)
                    if not pcm:
                        continue
                    arr = np.frombuffer(pcm, dtype=np.int16)
                    if first:
                        self._last_ttfa_ms = round((time.perf_counter() - t_queued) * 1000.0, 1)
                        first = False
                    if self._on_audio_level is not None and arr.size:
                        rms = float(np.sqrt(np.mean((arr.astype(np.float32) / 32768.0) ** 2)))
                        try:
                            self._on_audio_level(min(1.0, rms * 3.8))
                        except Exception:
                            pass
                    sd.play(arr, samplerate=sample_rate, blocking=True)
                ok = not self._cancel_event.is_set()
            except Exception as exc:
                logger.warning("[PiperTTS] Playback error: %s", type(exc).__name__)
                ok = False
            finally:
                self._speaking = False
                if self._on_audio_level is not None:
                    try:
                        self._on_audio_level(0.0)
                    except Exception:
                        pass
                if cb:
                    try:
                        cb(ok)
                    except Exception:
                        pass


_GLOBAL_PIPER: Optional[PiperTTSEngine] = None
_PIPER_LOCK = threading.Lock()


def get_piper_tts() -> PiperTTSEngine:
    global _GLOBAL_PIPER
    with _PIPER_LOCK:
        if _GLOBAL_PIPER is None:
            _GLOBAL_PIPER = PiperTTSEngine()
        return _GLOBAL_PIPER
