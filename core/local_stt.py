# core/local_stt.py
# 100% Local Multilingual Speech-to-Text Engine for JARVIS using faster-whisper
# Optimized for English & Indian Hinglish speech on NVIDIA CUDA (float16) with CPU fallback

import os
import io
import sys
import time
import wave
import site
import logging
import threading
import re
from pathlib import Path
from typing import Optional, Union, Tuple, Dict, Any
import numpy as np

logger = logging.getLogger("JARVIS.LocalSTT")

DEFAULT_MODEL = os.environ.get("JARVIS_STT_MODEL", "small")
_DEFAULT_ALLOWED_LANGS = tuple(
    x.strip().lower()
    for x in os.environ.get("JARVIS_STT_ALLOWED_LANGUAGES", "en,hi,ur").split(",")
    if x.strip()
) or ("en", "hi", "ur")
_OFF_SCRIPT_RE = re.compile(
    r"[\u0370-\u03FF\u1F00-\u1FFF\u0400-\u04FF\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF\u0E00-\u0E7F\u0590-\u05FF]"
)
_URDU_COMMAND_RESCORE_HINT_RE = re.compile(
    r"(?:گرو|روم|تروم|ونڈو|مینیمائز|منیمائز|میکسیمائز|کلوز|بند)",
)
_COMMAND_RESCORE_PREFER_EN_RE = re.compile(
    r"\b(?:chrome|google|notepad|calculator|explorer|whatsapp|window|minimize|maximize|restore|close|open|jarvis)\b",
    re.IGNORECASE,
)
_STT_INITIAL_PROMPT = (
    "Jarvis, Chrome kholo, Chrome minimize karo, Chrome ka naya window kholo, Close Google Chrome, "
    "Open Notepad and write a leave application, What can you do, Tu kya kar raha hai, Battery status."
)
_DLL_HANDLES = {}
_DLL_LOCK = threading.Lock()
_STT_LOADING = False

PUBLIC_STT_MODELS: Dict[str, Dict[str, Any]] = {
    "tiny": {"repo_id": "Systran/faster-whisper-tiny", "required_files": ("model.bin", "config.json", "tokenizer.json")},
    "base": {"repo_id": "Systran/faster-whisper-base", "required_files": ("model.bin", "config.json", "tokenizer.json")},
    "small": {"repo_id": "Systran/faster-whisper-small", "required_files": ("model.bin", "config.json", "tokenizer.json")},
    "medium": {"repo_id": "Systran/faster-whisper-medium", "required_files": ("model.bin", "config.json", "tokenizer.json")},
}


def _sha256_file(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_readonly_real_hf_model(model_size: str, repo_id: str) -> Optional[Path]:
    """Resolve ONLY public Systran/faster-whisper-* cache snapshots under JARVIS_REAL_USERPROFILE."""
    if not repo_id.startswith("Systran/faster-whisper-") or ".." in repo_id or "\\" in repo_id:
        return None
    repo_folder = f"models--{repo_id.replace('/', '--')}"
    for env_k in ("JARVIS_REAL_USERPROFILE", "JARVIS_REAL_HOME"):
        real_home = os.environ.get(env_k, "").strip()
        if not real_home:
            continue
        home_p = Path(real_home)
        rel_parts = (".cache", "huggingface", "hub", repo_folder, "snapshots")
        cur = home_p
        chain_safe = cur.is_dir() and not cur.is_symlink()
        for part in rel_parts:
            cur = cur / part
            if not cur.is_dir() or cur.is_symlink():
                chain_safe = False
                break
        if not chain_safe:
            continue
        repo_root = (home_p / ".cache" / "huggingface" / "hub" / repo_folder).resolve(strict=True)
        for cand in sorted(cur.iterdir()):
            if not cand.is_dir() or cand.is_symlink():
                continue
            try:
                resolved_cand = cand.resolve(strict=True)
                if not resolved_cand.is_relative_to(repo_root):
                    continue
                mbin = resolved_cand / "model.bin"
                if mbin.is_file() and not mbin.is_symlink():
                    return resolved_cand
            except OSError:
                continue
    return None


def ensure_verified_stt_model(
    model_size: str = DEFAULT_MODEL,
    *,
    cache_dir: Optional[Union[str, Path]] = None,
    expected_hashes: Optional[Dict[str, str]] = None,
    allow_download: bool = False,
) -> Dict[str, Any]:
    """Verify local Faster-Whisper model cache with SHA-256 checks (never silently faking readiness on empty cache)."""
    info = PUBLIC_STT_MODELS.get(model_size, {"repo_id": f"Systran/faster-whisper-{model_size}", "required_files": ("model.bin", "config.json")})
    resolved_dir: Optional[Path] = None
    if cache_dir is not None:
        base = Path(cache_dir)
        direct_bin = base / "model.bin"
        if direct_bin.is_file():
            resolved_dir = base
        elif (base / model_size / "model.bin").is_file():
            resolved_dir = base / model_size
    else:
        env_dir = os.environ.get("JARVIS_STT_MODEL_DIR", "").strip()
        if env_dir and (Path(env_dir) / "model.bin").is_file():
            resolved_dir = Path(env_dir)
        else:
            try:
                from faster_whisper.utils import download_model
                snap = download_model(model_size, local_files_only=True)
                if snap and Path(snap).is_dir():
                    resolved_dir = Path(snap)
            except Exception:
                resolved_dir = None
            if resolved_dir is None or not (resolved_dir / "model.bin").is_file():
                resolved_dir = _resolve_readonly_real_hf_model(model_size, info["repo_id"])

    if (resolved_dir is None or not (resolved_dir / "model.bin").is_file()) and allow_download:
        try:
            from faster_whisper.utils import download_model
            dl_kw: Dict[str, Any] = {"local_files_only": False}
            if cache_dir is not None:
                dl_kw["output_dir"] = str(cache_dir)
            snap = download_model(model_size, **dl_kw)
            if snap and Path(snap).is_dir():
                resolved_dir = Path(snap)
        except Exception as exc:
            return {
                "ready": False,
                "status": "MODEL_MISSING",
                "model": model_size,
                "repo_id": info["repo_id"],
                "message": f"Speech model missing (download failed: {type(exc).__name__}).",
            }

    if resolved_dir is None or not (resolved_dir / "model.bin").is_file():
        return {
            "ready": False,
            "status": "MODEL_MISSING",
            "model": model_size,
            "repo_id": info["repo_id"],
            "message": f"Speech model missing for '{model_size}' ({info['repo_id']}).",
        }

    file_hashes: Dict[str, str] = {}
    for fname in info["required_files"]:
        fpath = resolved_dir / fname
        if not fpath.is_file():
            return {
                "ready": False,
                "status": "MODEL_INCOMPLETE",
                "model": model_size,
                "repo_id": info["repo_id"],
                "missing_file": fname,
                "message": f"Speech model missing required file '{fname}'.",
            }
        digest = _sha256_file(fpath)
        file_hashes[fname] = digest
        if expected_hashes and fname in expected_hashes:
            if digest.lower() != str(expected_hashes[fname]).strip().lower():
                return {
                    "ready": False,
                    "status": "MODEL_HASH_MISMATCH",
                    "model": model_size,
                    "file": fname,
                    "expected_sha256": expected_hashes[fname],
                    "actual_sha256": digest,
                    "message": f"Speech model checksum mismatch for '{fname}'.",
                }

    return {
        "ready": True,
        "status": "READY",
        "model": model_size,
        "repo_id": info["repo_id"],
        "model_dir": str(resolved_dir),
        "hashes": file_hashes,
        "message": "Speech model verified.",
    }


def _probe_microphone_available() -> Tuple[bool, str]:
    try:
        import sounddevice as sd
        dev = sd.query_devices(kind="input")
        if not dev or int(dev.get("max_input_channels", 0) or 0) <= 0:
            return False, "No active input microphone channel detected."
        return True, str(dev.get("name") or "default input")
    except Exception as exc:
        return False, f"Microphone query failed: {type(exc).__name__}"


def check_local_speech_readiness(
    model_size: str = DEFAULT_MODEL,
    *,
    probe_mic: bool = True,
    cache_dir: Optional[Union[str, Path]] = None,
) -> Dict[str, Any]:
    """Pre-unmute readiness check distinguishing missing model, loading model, and missing microphone."""
    if _STT_LOADING:
        return {
            "ready": False,
            "status": "MODEL_LOADING",
            "message": "Speech model loading — please wait until local recognition is ready.",
        }

    inst = peek_local_stt()
    if inst is not None and getattr(inst, "_is_ready", False):
        model_ok = True
        model_info: Dict[str, Any] = {"ready": True, "status": "READY", "model": inst.model_size}
    else:
        model_info = ensure_verified_stt_model(model_size=model_size, cache_dir=cache_dir, allow_download=False)
        model_ok = bool(model_info.get("ready"))

    if not model_ok:
        return {
            "ready": False,
            "status": model_info.get("status", "MODEL_MISSING"),
            "message": "Speech model missing — configure or download the local speech model before unmuting."
            if model_info.get("status") in {"MODEL_MISSING", "MODEL_INCOMPLETE"}
            else str(model_info.get("message") or "Speech model unavailable."),
            "details": model_info,
        }

    if probe_mic:
        mic_ok, mic_detail = _probe_microphone_available()
        if not mic_ok:
            return {
                "ready": False,
                "status": "MICROPHONE_UNAVAILABLE",
                "message": f"Microphone unavailable ({mic_detail}).",
                "details": {"mic": mic_detail},
            }

    return {
        "ready": True,
        "status": "READY",
        "message": "Local speech recognition and microphone ready.",
        "details": model_info,
    }


def _windows_cuda_dirs():
    """Find existing CUDA 12/cuDNN 9 runtimes without installing or copying DLLs."""
    if sys.platform != "win32":
        return ()

    roots = [Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"]
    roots.extend(Path(path) / "nvidia" for path in site.getsitepackages())
    if getattr(sys, "frozen", False):
        local = os.environ.get("LOCALAPPDATA")
        if local:
            # PyInstaller replaces sys.prefix. Include this Python version's
            # separate Windows Python Install Manager runtime, when installed.
            version = f"{sys.version_info.major}.{sys.version_info.minor}"
            runtime = Path(local) / "Python" / f"pythoncore-{version}-64"
            roots.append(runtime / "Lib" / "site-packages" / "nvidia")

    toolkit = os.environ.get("CUDA_PATH")
    if toolkit and Path(toolkit).is_absolute():
        bin_dir = Path(toolkit) / "bin"
        if (bin_dir / "cublas64_12.dll").is_file() and (bin_dir / "cudnn64_9.dll").is_file():
            return (bin_dir,)

    for root in roots:
        blas, dnn, nvrtc = (root / package / "bin" for package in ("cublas", "cudnn", "cuda_nvrtc"))
        if ((blas / "cublas64_12.dll").is_file() and (blas / "cublasLt64_12.dll").is_file()
                and (dnn / "cudnn64_9.dll").is_file()):
            return tuple(path for path in (blas, dnn, nvrtc) if path.is_dir())
    return ()


def _register_windows_cuda_dirs():
    with _DLL_LOCK:
        directories = []
        for path in _windows_cuda_dirs():
            directory = str(path)
            if directory not in _DLL_HANDLES:
                try:
                    _DLL_HANDLES[directory] = os.add_dll_directory(directory)
                except OSError:
                    logger.warning("[LocalSTT] CUDA DLL directory could not be registered.")
                    continue
            directories.append(directory)
        existing = os.environ.get("PATH", "").split(os.pathsep)
        if directories:
            os.environ["PATH"] = os.pathsep.join(dict.fromkeys(directories + existing))


class LocalSTTEngine:
    """
    Local Speech-To-Text Engine powered by faster-whisper.
    Zero cloud dependencies. High-speed CUDA float16 transcription with CPU int8 fallback.
    """
    def __init__(self, model_size: str = DEFAULT_MODEL):
        self.model_size = model_size
        self._lock = threading.Lock()
        self._model = None
        self._device = "cpu"
        self._compute_type = "int8"
        self._is_ready = False
        self._last_latency_ms = 0.0
        self._allowed_languages = set(_DEFAULT_ALLOWED_LANGS)
        self._min_lang_prob = 0.45
        self._last_meta: Dict[str, Any] = {}

        self._init_model()

    def _resolved_model_arg(self) -> Tuple[str, bool]:
        info = ensure_verified_stt_model(self.model_size, allow_download=False)
        if info.get("ready") and info.get("model_dir"):
            return str(info["model_dir"]), True
        return self.model_size, False

    def _init_model(self) -> None:
        """Initializes the Whisper model on CUDA if available, else CPU."""
        _register_windows_cuda_dirs()
        from faster_whisper import WhisperModel
        import ctranslate2

        model_ref, is_local_dir = self._resolved_model_arg()
        extra_kw: Dict[str, Any] = {"local_files_only": True} if is_local_dir else {}
        cuda_available = ctranslate2.get_cuda_device_count() > 0
        if cuda_available:
            try:
                logger.info(f"[LocalSTT] Attempting CUDA load for model '{self.model_size}' (float16)...")
                t0 = time.time()
                self._model = WhisperModel(model_ref, device="cuda", compute_type="float16", **extra_kw)
                self._device = "cuda"
                self._compute_type = "float16"
                self._is_ready = True
                logger.info(f"[LocalSTT] Loaded on CUDA in {time.time() - t0:.2f}s")
                return
            except Exception as e:
                logger.warning(f"[LocalSTT] CUDA load failed ({e}), falling back to CPU (int8)...")

        self._load_cpu_model()

    def _load_cpu_model(self) -> None:
        from faster_whisper import WhisperModel

        t0 = time.time()
        self._is_ready = False
        self._model = None
        model_ref, is_local_dir = self._resolved_model_arg()
        extra_kw: Dict[str, Any] = {"local_files_only": True} if is_local_dir else {}
        self._model = WhisperModel(model_ref, device="cpu", compute_type="int8", **extra_kw)
        self._device = "cpu"
        self._compute_type = "int8"
        self._is_ready = True
        logger.info(f"[LocalSTT] Loaded on CPU (int8) in {time.time() - t0:.2f}s")

    @staticmethod
    def _reset_seek(audio_input):
        if isinstance(audio_input, io.BytesIO):
            audio_input.seek(0)
        elif hasattr(audio_input, "seek"):
            try:
                audio_input.seek(0)
            except Exception:
                pass

    def _run_whisper_pass(self, audio_input, language: Optional[str], beam_size: int, *, initial_prompt: Optional[str] = None) -> Tuple[str, Dict[str, Any]]:
        self._reset_seek(audio_input)
        kw: Dict[str, Any] = {
            "beam_size": beam_size,
            "language": language,
            # A decoder prompt can be echoed from background noise as a real command.
            "condition_on_previous_text": False,
            "vad_filter": True,
            "vad_parameters": dict(min_silence_duration_ms=500),
        }
        if initial_prompt:
            kw["initial_prompt"] = initial_prompt
        segments, info = self._model.transcribe(audio_input, **kw)
        seg_list = list(segments or [])
        text = " ".join(str(getattr(seg, "text", "") or "").strip() for seg in seg_list).strip()
        no_speech_probs = [float(getattr(seg, "no_speech_prob", 0.0) or 0.0) for seg in seg_list if hasattr(seg, "no_speech_prob")]
        avg_logprobs = [float(getattr(seg, "avg_logprob", -0.5) or -0.5) for seg in seg_list if hasattr(seg, "avg_logprob")]
        det_lang = str(getattr(info, "language", "") or "").lower().strip() if info is not None else (language or "")
        lang_prob = float(getattr(info, "language_probability", 1.0) or 0.0) if info is not None else 1.0
        meta = {
            "language": det_lang,
            "language_probability": round(lang_prob, 3),
            "avg_no_speech_prob": round(sum(no_speech_probs) / len(no_speech_probs), 3) if no_speech_probs else 0.0,
            "avg_logprob": round(sum(avg_logprobs) / len(avg_logprobs), 3) if avg_logprobs else -0.5,
            "segment_count": len(seg_list),
            "second_pass": False,
            "rejected_reason": None,
        }
        return text, meta

    def _read_transcript(self, audio, language, beam_size) -> str:
        text, meta = self._read_transcript_with_meta(audio, language, beam_size)
        self._last_meta = meta
        return text

    def _read_transcript_with_meta(self, audio, language, beam_size) -> Tuple[str, Dict[str, Any]]:
        t_p1 = time.monotonic()
        text, meta = self._run_whisper_pass(audio, language, beam_size)
        pass1_ms = round((time.monotonic() - t_p1) * 1000.0, 1)
        meta["pass1_ms"] = pass1_ms
        meta["rescore_ms"] = 0.0
        meta["passes_run"] = 1
        if language is not None:
            return text, meta

        det_lang = meta["language"]
        lang_prob = meta["language_probability"]
        off_lang = bool(det_lang and det_lang not in self._allowed_languages)
        low_prob = bool(det_lang and lang_prob < self._min_lang_prob)
        off_script = bool(text and _OFF_SCRIPT_RE.search(text))
        urdu_short_cmd = bool(
            det_lang == "ur"
            and meta["avg_no_speech_prob"] < 0.72
            and (
                lang_prob < 0.72
                or len((text or "").split()) <= 6
                or _URDU_COMMAND_RESCORE_HINT_RE.search(text or "")
            )
        )

        # Reject automatic Greek/foreign low-confidence decodes like "Τα αλετήρα." (prob=0.14),
        # and rescue short Urdu phonetic decodes of English/Hinglish commands ("گرو مینیمائز کر").
        if off_lang or low_prob or off_script or urdu_short_cmd:
            # If audio wasn't mostly silence, try English first (with Hinglish vocabulary hint) and short-circuit on clean hit.
            if meta["avg_no_speech_prob"] < 0.72:
                t_res = time.monotonic()
                best_txt = ""
                best_meta = dict(meta)
                best_score = -999.0
                cand_langs = ("en",) if urdu_short_cmd and not (off_lang or low_prob or off_script) else ("en", "hi")
                passes_run = 1
                for cand_lang in cand_langs:
                    passes_run += 1
                    try:
                        c_txt, c_meta = self._run_whisper_pass(
                            audio,
                            cand_lang,
                            beam_size=min(beam_size, 2),
                            initial_prompt=_STT_INITIAL_PROMPT if cand_lang == "en" else None,
                        )
                    except TypeError:
                        c_txt, c_meta = self._run_whisper_pass(audio, cand_lang, beam_size=min(beam_size, 2))
                    if (
                        c_txt
                        and not _OFF_SCRIPT_RE.search(c_txt)
                        and c_meta["avg_no_speech_prob"] < 0.72
                        and c_meta["avg_logprob"] > -1.35
                        and c_txt.strip() != _STT_INITIAL_PROMPT.strip()
                    ):
                        if c_meta["avg_logprob"] > best_score:
                            best_score = c_meta["avg_logprob"]
                            best_txt = c_txt
                            best_meta = {
                                **c_meta,
                                "second_pass": True,
                                "initial_detected_lang": det_lang,
                                "initial_lang_prob": lang_prob,
                                "pass1_ms": pass1_ms,
                            }
                        # Fast short-circuit: skip redundant second Hindi decode when English is already clear/confident
                        if cand_lang == "en" and c_meta["avg_no_speech_prob"] < 0.65 and c_meta["avg_logprob"] > -0.80:
                            break
                rescore_ms = round((time.monotonic() - t_res) * 1000.0, 1)
                if best_txt:
                    prefer_en = True
                    if urdu_short_cmd and not (off_lang or low_prob or off_script):
                        # Only replace a valid Urdu decode if English has clean confidence or recognized command keywords
                        prefer_en = bool(
                            _COMMAND_RESCORE_PREFER_EN_RE.search(best_txt)
                            or best_meta["avg_logprob"] >= (meta["avg_logprob"] - 0.15)
                        )
                    if prefer_en:
                        best_meta["rescore_ms"] = rescore_ms
                        best_meta["passes_run"] = passes_run
                        logger.info(
                            "[LocalSTT] Rescored (%s %.2f) -> %s (%r) pass1=%.0fms rescore=%.0fms",
                            det_lang, lang_prob, best_meta["language"], best_txt[:60], pass1_ms, rescore_ms,
                        )
                        return best_txt, best_meta
                meta["rescore_ms"] = rescore_ms
                meta["passes_run"] = passes_run

            if off_lang or low_prob or off_script:
                meta["rejected_reason"] = f"low_confidence:{det_lang}:{lang_prob:.2f}"
                logger.warning(
                    "[LocalSTT] Rejected low-confidence/off-language transcript (lang=%s prob=%.2f no_speech=%.2f)",
                    det_lang, lang_prob, meta["avg_no_speech_prob"],
                )
                return "", meta

        if text and (meta["avg_no_speech_prob"] > 0.85 or meta["avg_logprob"] < -1.65):
            meta["rejected_reason"] = f"low_acoustic_confidence:{meta['avg_logprob']:.2f}"
            return "", meta

        return text, meta

    def get_last_meta(self) -> Dict[str, Any]:
        return dict(self._last_meta)

    def transcribe(
        self,
        audio: Union[str, bytes, np.ndarray],
        language: Optional[str] = None,
        beam_size: int = 5
    ) -> Tuple[str, float]:
        """
        Transcribes audio into text.
        audio can be:
        - str: path to audio file (wav, mp3, etc.)
        - bytes: 16kHz 16-bit mono raw PCM bytes
        - np.ndarray: float32 audio waveform normalized to [-1.0, 1.0]

        Returns (transcribed_text, latency_ms).
        """
        t0 = time.time()
        with self._lock:
            if not self._is_ready or self._model is None:
                raise RuntimeError("LocalSTTEngine model is not loaded.")
            # Handle raw PCM bytes by wrapping into a temporary WAV buffer
            if isinstance(audio, (bytes, bytearray)):
                wav_io = io.BytesIO()
                with wave.open(wav_io, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(16000)
                    wf.writeframes(audio)
                wav_io.seek(0)
                audio_input = wav_io
            else:
                audio_input = audio

            try:
                try:
                    text = self._read_transcript(audio_input, language, beam_size)
                except RuntimeError as error:
                    if self._device != "cuda":
                        raise
                    # CUDA dependencies can fail on first inference, after model loading succeeded.
                    logger.warning("[LocalSTT] CUDA inference failed (%s), retrying on CPU", error)
                    self._load_cpu_model()
                    if isinstance(audio_input, io.BytesIO):
                        audio_input.seek(0)
                    text = self._read_transcript(audio_input, language, beam_size)
            except Exception as error:
                logger.error("[LocalSTT] Transcription error: %s", error)
                text = ""

        latency_ms = (time.time() - t0) * 1000.0
        self._last_latency_ms = latency_ms
        if isinstance(self._last_meta, dict):
            self._last_meta["latency_ms"] = round(latency_ms, 1)
        return text, latency_ms

    def get_info(self) -> dict:
        """Returns metadata about STT engine."""
        return {
            "model": self.model_size,
            "device": self._device,
            "compute_type": self._compute_type,
            "ready": self._is_ready,
            "last_latency_ms": round(self._last_latency_ms, 1)
        }


# Thread-safe singleton
_STT_LOCK = threading.Lock()
_STT_INSTANCE: Optional[LocalSTTEngine] = None

def get_local_stt(model_size: str = DEFAULT_MODEL) -> LocalSTTEngine:
    """Thread-safe singleton accessor for LocalSTTEngine."""
    global _STT_INSTANCE, _STT_LOADING
    with _STT_LOCK:
        if _STT_INSTANCE is None:
            _STT_LOADING = True
            try:
                _STT_INSTANCE = LocalSTTEngine(model_size=model_size)
            finally:
                _STT_LOADING = False
        return _STT_INSTANCE


def peek_local_stt() -> Optional[LocalSTTEngine]:
    """Return initialized LocalSTTEngine if already loaded, without triggering CUDA allocation."""
    with _STT_LOCK:
        return _STT_INSTANCE


def check_speech_with_silero(audio_pcm16: bytes, *, min_probability: float = 0.35) -> Dict[str, Any]:
    """Pre-filter raw 16 kHz mono int16 PCM using Silero VAD before running Whisper.

    Returns {"has_speech": bool, "max_prob": float, "backend": str, "checked": bool}.
    If Silero VAD is disabled in config or unavailable, returns has_speech=True so
    valid commands are never dropped.
    """
    try:
        from config import get_runtime_config
        if not get_runtime_config().get("silero_vad_enabled", True):
            return {"has_speech": True, "max_prob": 1.0, "backend": "disabled", "checked": False}
    except Exception:
        pass
    if not audio_pcm16 or len(audio_pcm16) < 1024:
        return {"has_speech": False, "max_prob": 0.0, "backend": "short_buffer", "checked": True}
    try:
        from core.silero_vad_engine import get_silero_vad, FRAME_SAMPLES
        vad = get_silero_vad()
        step_bytes = FRAME_SAMPLES * 2  # int16 mono
        max_prob = 0.0
        for off in range(0, len(audio_pcm16), step_bytes):
            frame = audio_pcm16[off : off + step_bytes]
            if len(frame) < 64:
                continue
            p = vad.speech_probability(frame)
            if p > max_prob:
                max_prob = p
                if max_prob >= min_probability:
                    break
        return {
            "has_speech": max_prob >= min_probability,
            "max_prob": round(max_prob, 4),
            "backend": vad.backend_name(),
            "checked": True,
        }
    except Exception as exc:
        logger.debug("[LocalSTT] Silero VAD pre-filter skipped (%s)", type(exc).__name__)
        return {"has_speech": True, "max_prob": 1.0, "backend": "error_bypass", "checked": False}
