"""core/smart_model_router.py
Unified Smart Tri-Model AI Router, Resource-Aware Memory Coordinator, and Telemetry Store.

Supports all three installed local Ollama models cleanly without deleting or replacing any:
  - gemma3:4b   (Fast AI: quick replies, short summaries, lightweight low-latency tasks)
  - llama3.1:8b (General Assistant: Hinglish/multi-turn dialogue, academic/deep reasoning)
  - qwen2.5:7b  (Coding & Structured: Python/C/C++ debugging, code generation, structured tasks)
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import re
import statistics
import subprocess
import threading
import time
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root

logger = logging.getLogger("JARVIS.SmartModelRouter")

MODE_AUTO = "auto"
MODE_GEMMA = "gemma"
MODE_LLAMA = "llama"
MODE_QWEN = "qwen"
VALID_MODES = (MODE_AUTO, MODE_GEMMA, MODE_LLAMA, MODE_QWEN)

CLOUD_HYBRID = "hybrid"
CLOUD_LOCAL_ONLY = "local_only"
VALID_CLOUD_POLICIES = (CLOUD_HYBRID, CLOUD_LOCAL_ONLY)

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"


@dataclass(frozen=True)
class ModelSpec:
    canonical_name: str
    mode_key: str
    role: str
    digest_prefix: str
    disk_size_gb: float
    est_vram_gb: float
    safe_num_ctx: int = 2048
    max_num_ctx: int = 4096
    bench_tok_per_sec: float = 60.0
    aliases: Tuple[str, ...] = ()


TRIAD_MODELS: Tuple[ModelSpec, ...] = (
    ModelSpec(
        canonical_name="gemma3:4b",
        mode_key=MODE_GEMMA,
        role="Fast AI",
        digest_prefix="68ceab7e468a",
        disk_size_gb=3.4,
        est_vram_gb=2.68,
        safe_num_ctx=2048,
        max_num_ctx=4096,
        bench_tok_per_sec=94.0,
        aliases=("gemma3:4b", "gemma3", "gemma", "gemma3:latest"),
    ),
    ModelSpec(
        canonical_name="llama3.1:8b",
        mode_key=MODE_LLAMA,
        role="General Assistant",
        digest_prefix="46e0c10c039e",
        disk_size_gb=4.9,
        est_vram_gb=4.67,
        safe_num_ctx=2048,
        max_num_ctx=4096,
        bench_tok_per_sec=62.5,
        aliases=("llama3.1:8b", "llama3.1", "llama", "llama3.1:latest"),
    ),
    ModelSpec(
        canonical_name="qwen2.5:7b",
        mode_key=MODE_QWEN,
        role="Coding & Structured",
        digest_prefix="845dbda0ea48",
        disk_size_gb=4.7,
        est_vram_gb=4.32,
        safe_num_ctx=2048,
        max_num_ctx=4096,
        bench_tok_per_sec=64.0,
        aliases=("qwen2.5:7b", "qwen2.5", "qwen", "qwen2.5:latest"),
    ),
)

SPEC_BY_CANONICAL: Dict[str, ModelSpec] = {m.canonical_name: m for m in TRIAD_MODELS}
SPEC_BY_MODE: Dict[str, ModelSpec] = {m.mode_key: m for m in TRIAD_MODELS}


_CODING_STRUCTURED_RE = re.compile(
    r"(?:\b(?:write|create|generate|fix|debug|refactor|review|optimize|explain|trace|compile|run|solve|convert|format)\b.{0,36}"
    r"\b(?:code|script|function|class|algorithm|traceback|stack\s*trace|syntax\s*error|segfault|bug|unit\s*test|pytest|"
    r"sql\s*query|json|yaml|regex|python|c\+\+|cpp|c\s+program|javascript|typescript|java|rust|golang|react|api\s+endpoint)\b"
    r"|\b(?:python|c\+\+|cpp|javascript|typescript|rust|pytest)\b.{0,24}\b(?:algorithm|script|function|debug|refactor|error|traceback|sorting|code|loop|pointer)\b"
    r"|```|\bdef\s+[a-z_][a-z0-9_]*|\bclass\s+[A-Z]|#include\s*<|code\s+(?:likh|likho|likhna|bana|banao|fix|debug|explain|review|optimize|samjh|check))",
    re.IGNORECASE,
)

_DEEP_REASONING_RE = re.compile(
    r"(?:\b(?:compare|contrast|difference\s+between|trade-?offs?|pros?\s+and\s+cons?|architecture|"
    r"step\s+by\s+step|in\s+detail|detailed|thorough|comprehensive|derive|derivation|proof|"
    r"analyze|analyse|evaluate|academic|syllabus|exam\s+prep|assignment|study\s+plan|essay|roadmap|"
    r"pointers?|recursion|virtual\s+memory|deadlock|binary\s+search|operating\s+system|linked\s+list)\b"
    r"|samjha\s+(?:de|do)|vistar\s+se|detail\s+mein|samjhao\s+kaise|kyun\s+hota\s+hai)",
    re.IGNORECASE,
)

_FAST_LIGHTWEIGHT_RE = re.compile(
    r"^(?:hi|hello|hey|namaste|haan|haa|no|nope|ok|okay|thanks|thank\s+you|thx|"
    r"good\s+(?:morning|afternoon|evening|night)|what\s+is\s+\w+|define\s+\w+|"
    r"summarize\s+in\s+(?:one|a\s+few|short)|short\s+summary)\b",
    re.IGNORECASE,
)


@dataclass
class ModelRuntimeStats:
    canonical_name: str
    role: str
    digest: str = ""
    installed: bool = False
    loaded: bool = False
    size_gb: float = 0.0
    vram_gb: float = 0.0
    active_requests: int = 0
    request_state: str = "IDLE"
    last_inference_ms: Optional[float] = None
    last_ttft_ms: Optional[float] = None
    last_tok_per_sec: Optional[float] = None
    last_error: str = ""
    total_requests: int = 0
    last_used_at: float = 0.0
    latencies_ms: Deque[float] = field(default_factory=lambda: deque(maxlen=40))

    def to_dict(self) -> Dict[str, Any]:
        lats = sorted(self.latencies_ms)
        n = len(lats)
        p50 = round(lats[n // 2], 2) if n else None
        p95 = round(lats[min(n - 1, int(n * 0.95))], 2) if n else None
        p99 = round(lats[min(n - 1, int(n * 0.99))], 2) if n else None
        healthy_or_cancelled = not self.last_error or (self.loaded and str(self.last_error).strip().upper() in {"CANCELLED", "PREEMPTED", "INTERRUPTED"})
        avail = "READY" if (self.installed and healthy_or_cancelled) else ("MISSING" if not self.installed else "DEGRADED")
        return {
            "name": self.canonical_name,
            "role": self.role,
            "digest": self.digest,
            "installed": self.installed,
            "availability": avail,
            "loaded": self.loaded,
            "size_gb": self.size_gb,
            "vram_gb": self.vram_gb,
            "active_requests": self.active_requests,
            "request_state": self.request_state,
            "last_inference_ms": self.last_inference_ms,
            "last_ttft_ms": self.last_ttft_ms,
            "last_tok_per_sec": self.last_tok_per_sec,
            "last_error": self.last_error,
            "total_requests": self.total_requests,
            "p50_ms": p50,
            "p95_ms": p95,
            "p99_ms": p99,
        }


def resolve_installed_tag(target: str, installed_models: List[str]) -> Optional[str]:
    """Match a canonical/alias model name cleanly against actual Ollama /api/tags names."""
    if not installed_models:
        return None
    norm = (target or "").strip().lower()
    if not norm:
        return None
    for m in installed_models:
        if m.lower() == norm or m.lower() == f"{norm}:latest":
            return m
    spec = SPEC_BY_CANONICAL.get(norm) or SPEC_BY_MODE.get(norm)
    if spec:
        for alias in spec.aliases:
            for m in installed_models:
                if m.lower() == alias or m.lower().startswith(f"{alias}:"):
                    return m
    prefix = norm.split(":")[0]
    for m in installed_models:
        if m.lower().split(":")[0] == prefix:
            return m
    return None


def canonical_key_for(model_name: Optional[str]) -> str:
    low = (model_name or "").strip().lower()
    if not low:
        return ""
    for spec in TRIAD_MODELS:
        if low == spec.canonical_name or any(low == a or low.startswith(a.split(":")[0] + ":") for a in spec.aliases):
            if spec.canonical_name.split(":")[0] in low:
                return spec.canonical_name
    for spec in TRIAD_MODELS:
        if low == spec.mode_key:
            return spec.canonical_name
    return low


def classify_task(prompt: str) -> str:
    """Classify prompt into fast_lightweight, general_reasoning, or coding_structured."""
    text = (prompt or "").strip()
    if not text:
        return "fast_lightweight"
    if _CODING_STRUCTURED_RE.search(text):
        return "coding_structured"
    words = text.split()
    if _DEEP_REASONING_RE.search(text) or len(words) > 16 or len(text) > 120:
        return "general_reasoning"
    if len(words) <= 14 or _FAST_LIGHTWEIGHT_RE.search(text):
        return "fast_lightweight"
    return "general_reasoning"


def read_system_memory_pressure() -> Dict[str, Any]:
    """Read host OS RAM utilization via kernel32 without external processes."""
    try:
        class _MSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        ms = _MSEX()
        ms.dwLength = ctypes.sizeof(_MSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
            total_gb = round(ms.ullTotalPhys / (1024.0 ** 3), 2)
            used_gb = round((ms.ullTotalPhys - ms.ullAvailPhys) / (1024.0 ** 3), 2)
            avail_gb = round(ms.ullAvailPhys / (1024.0 ** 3), 2)
            return {
                "ram_pct": int(ms.dwMemoryLoad),
                "used_gb": used_gb,
                "avail_gb": avail_gb,
                "commit_free_bytes": int(ms.ullAvailPageFile),
                "commit_limit_bytes": int(ms.ullTotalPageFile),
                "total_gb": total_gb,
            }
    except (AttributeError, OSError, RuntimeError, ctypes.ArgumentError) as exc:
        logger.debug("Memory telemetry unavailable (%s)", type(exc).__name__)
    return {"ram_pct": 0, "used_gb": 0.0, "avail_gb": 0.0, "total_gb": 0.0}


def defer_background_load(memory):
    """Only optional cold loads. Leave interactive commands and Stop responsive."""
    free = memory.get("commit_free_bytes")
    available = memory.get("avail_gb")
    return (memory.get("ram_pct", 0) >= 96 or
            (free is not None and free < 5 * 1024**3) or
            (available is not None and available < 2.5))


class SmartModelRouter:
    """Thread-safe smart tri-model router with residency awareness, persistence, and metrics."""

    def __init__(self, base_url: str = DEFAULT_OLLAMA_URL) -> None:
        self.base_url = base_url.rstrip("/")
        self._lock = threading.RLock()
        self._loaded_profile: Optional[Path] = None
        self._mode: str = MODE_AUTO
        self._cloud_policy: str = CLOUD_HYBRID
        self._stats: Dict[str, ModelRuntimeStats] = {
            m.canonical_name: ModelRuntimeStats(
                canonical_name=m.canonical_name,
                role=m.role,
                digest=m.digest_prefix,
                size_gb=m.disk_size_gb,
                vram_gb=0.0,
            )
            for m in TRIAD_MODELS
        }
        self._active_model: Optional[str] = None
        self._last_selected_model: Optional[str] = None
        self._last_routing_reason: str = "init"
        self._last_switch_ms: Optional[float] = None
        self._last_ttft_ms: Optional[float] = None
        self._last_response_ms: Optional[float] = None
        self._ps_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._tags_cache: Tuple[float, Dict[str, Dict[str, Any]]] = (0.0, {})
        self._vram_cache: Tuple[float, Dict[str, int]] = (0.0, {})
        # Single-GPU 8 GB VRAM host: serialize model inference slots so two heavy models never load concurrently.
        self._req_semaphore = threading.BoundedSemaphore(value=1)
        self._load_settings_for_active_profile()

    def _settings_path(self) -> Path:
        return profile_root() / "settings" / "ai_routing.json"

    def _load_settings_for_active_profile(self) -> None:
        cur_prof = profile_root()
        with self._lock:
            self._loaded_profile = cur_prof
            data = safe_read_json(cur_prof / "settings" / "ai_routing.json", default={}) or {}
            mode = str(data.get("model_mode") or MODE_AUTO).lower().strip()
            self._mode = mode if mode in VALID_MODES else MODE_AUTO
            cloud = str(data.get("cloud_policy") or "").lower().strip()
            if cloud in VALID_CLOUD_POLICIES:
                self._cloud_policy = cloud
            else:
                # Derive default from existing AI policy safely without circular imports
                try:
                    import core.ai_policy as ai_policy
                    self._cloud_policy = CLOUD_HYBRID if ai_policy.is_cloud_ai_allowed() else CLOUD_LOCAL_ONLY
                except Exception:
                    self._cloud_policy = CLOUD_HYBRID

    def _ensure_profile_synced(self) -> None:
        if self._loaded_profile != profile_root():
            self._load_settings_for_active_profile()

    def get_mode(self) -> str:
        self._ensure_profile_synced()
        with self._lock:
            return self._mode

    def set_mode(self, mode: str, *, persist: bool = True) -> str:
        norm = str(mode or MODE_AUTO).lower().strip()
        if norm in SPEC_BY_CANONICAL:
            norm = SPEC_BY_CANONICAL[norm].mode_key
        if norm not in VALID_MODES:
            raise ValueError(f"Unsupported AI model mode '{mode}'. Valid: {', '.join(VALID_MODES)}")
        self._ensure_profile_synced()
        with self._lock:
            self._mode = norm
            if persist:
                self._persist_settings_locked()
            # Synchronize MultiTierAIEngine preferred local model when manually pinned
            try:
                from core.ai_multitier_engine import get_ai_engine
                eng = get_ai_engine()
                if norm == MODE_GEMMA:
                    eng.ollama_model = "gemma3:4b"
                elif norm == MODE_LLAMA:
                    eng.ollama_model = "llama3.1:8b"
                elif norm == MODE_QWEN:
                    eng.ollama_model = "qwen2.5:7b"
                    eng.ollama_coding_model = "qwen2.5:7b"
                else:
                    eng.ollama_model = "llama3.1:8b"
                    eng.ollama_coding_model = "qwen2.5:7b"
            except Exception:
                pass
            return self._mode

    def get_cloud_policy(self) -> str:
        self._ensure_profile_synced()
        with self._lock:
            try:
                import core.ai_policy as ai_policy
                return CLOUD_HYBRID if ai_policy.is_cloud_ai_allowed() else CLOUD_LOCAL_ONLY
            except Exception:
                return self._cloud_policy

    def set_cloud_policy(self, policy: str, *, persist: bool = True) -> str:
        norm = str(policy or CLOUD_HYBRID).lower().strip()
        if norm in ("local", "local-only", "local only", "offline"):
            norm = CLOUD_LOCAL_ONLY
        if norm not in VALID_CLOUD_POLICIES:
            raise ValueError(f"Unsupported cloud policy '{policy}'. Valid: {', '.join(VALID_CLOUD_POLICIES)}")
        self._ensure_profile_synced()
        with self._lock:
            self._cloud_policy = norm
            if persist:
                self._persist_settings_locked()
            self._profile_mirror_error = None
            try:
                from core.profile_manager import get_profile_metadata, save_profile_metadata
                meta = get_profile_metadata()
                meta["setup_completed"] = True
                meta["basic_mode"] = False
                meta["ai_provider"] = "local_ai" if norm == CLOUD_LOCAL_ONLY else "gemini"
                if norm == CLOUD_LOCAL_ONLY:
                    meta["charon_reply_only"] = False
                if not save_profile_metadata(meta):
                    raise OSError("Profile metadata save returned False")
            except Exception as exc:
                self._profile_mirror_error = type(exc).__name__
                logger.warning(
                    "operation=cloud_policy phase=profile_mirror outcome=error exception_class=%s",
                    type(exc).__name__,
                )
            return self._cloud_policy

    def _persist_settings_locked(self) -> None:
        path = self._settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(
            path,
            {
                "model_mode": self._mode,
                "cloud_policy": self._cloud_policy,
                "updated_at": time.time(),
            },
        )

    def fetch_tags_metadata(self, *, force: bool = False, timeout: float = 1.2) -> Dict[str, Dict[str, Any]]:
        now = time.monotonic()
        with self._lock:
            if not force and self._tags_cache[1] and (now - self._tags_cache[0]) < 8.0:
                return dict(self._tags_cache[1])
        result: Dict[str, Dict[str, Any]] = {}
        try:
            req = urllib.request.Request(f"{self.base_url}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="ignore") or "{}")
            for entry in payload.get("models") or []:
                nm = str(entry.get("name") or "").strip()
                if not nm:
                    continue
                result[nm] = {
                    "name": nm,
                    "digest": str(entry.get("digest") or "")[:12],
                    "size_gb": round(float(entry.get("size") or 0) / (1024.0 ** 3), 2),
                }
        except Exception:
            pass
        with self._lock:
            if result:
                self._tags_cache = (now, result)
                for spec in TRIAD_MODELS:
                    st = self._stats[spec.canonical_name]
                    tag = resolve_installed_tag(spec.canonical_name, list(result.keys()))
                    st.installed = bool(tag)
                    if tag and tag in result:
                        st.digest = result[tag]["digest"] or spec.digest_prefix
                        st.size_gb = result[tag]["size_gb"] or spec.disk_size_gb
            elif force:
                # Server offline / unreachable: preserve known state cleanly
                self._tags_cache = (now, {})
        return result

    def fetch_ps_models(self, *, force: bool = False, timeout: float = 0.6) -> List[Dict[str, Any]]:
        now = time.monotonic()
        with self._lock:
            if not force and (now - self._ps_cache[0]) < 2.0:
                return list(self._ps_cache[1])
        loaded: List[Dict[str, Any]] = []
        try:
            req = urllib.request.Request(f"{self.base_url}/api/ps", method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="ignore") or "{}")
            for entry in payload.get("models") or []:
                nm = str(entry.get("name") or entry.get("model") or "").strip()
                if nm:
                    vram_bytes = float(entry.get("size_vram") or 0)
                    vram = round(vram_bytes / (1024.0 ** 3), 2)
                    loaded.append({
                        "name": nm,
                        "vram_gb": vram,
                        "canonical": canonical_key_for(nm),
                        "context_length": int(entry.get("context_length") or 0),
                    })
        except Exception:
            pass
        with self._lock:
            self._ps_cache = (now, loaded)
            loaded_keys = {item["canonical"]: item["vram_gb"] for item in loaded}
            for cname, st in self._stats.items():
                if cname in loaded_keys:
                    st.loaded = True
                    st.vram_gb = loaded_keys[cname]
                else:
                    st.loaded = False
                    if st.active_requests == 0:
                        st.vram_gb = 0.0
        return loaded

    def read_gpu_vram(self, *, force: bool = False) -> Dict[str, int]:
        now = time.monotonic()
        with self._lock:
            if not force and self._vram_cache[1] and (now - self._vram_cache[0]) < 4.0:
                return dict(self._vram_cache[1])
        vram: Dict[str, int] = {}
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            cp = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=1.0,
                creationflags=flags,
            )
            if cp.returncode == 0 and cp.stdout.strip():
                parts = [p.strip() for p in cp.stdout.strip().splitlines()[0].split(",")]
                if len(parts) >= 2:
                    vram = {"used_mb": int(parts[0]), "total_mb": int(parts[1])}
        except Exception:
            pass
        with self._lock:
            if vram:
                self._vram_cache = (now, vram)
        return vram

    def invalidate_ps_cache(self) -> None:
        with self._lock:
            self._ps_cache = (0.0, [])

    def get_whisper_vram_reserve_gb(self) -> float:
        """Reserve ~0.75 GB VRAM when local CUDA faster-whisper-small is resident."""
        try:
            from core.local_stt import peek_local_stt
            eng = peek_local_stt()
            if eng is not None:
                info = eng.get_info()
                if info.get("ready") and info.get("device") == "cuda":
                    return 0.75
        except Exception:
            pass
        return 0.0

    def recommended_keep_alive(self) -> str:
        """Long configurable Ollama keep_alive (default 2h) balancing warm reuse against host RAM pressure."""
        ram = read_system_memory_pressure()
        pct = float(ram.get("ram_pct") or 0)
        avail = float(ram.get("avail_gb") or 4.0)
        if pct >= 90 or (avail > 0 and avail < 2.0):
            return "10m"
        if pct >= 82 or (avail > 0 and avail < 3.5):
            return "30m"
        return os.environ.get("OLLAMA_KEEP_ALIVE", "2h")

    def maybe_evict_idle_under_pressure(self, idle_seconds: float = 300.0) -> List[str]:
        """Evict idle loaded Ollama models when host RAM pressure is high and models sat unused."""
        ram = read_system_memory_pressure()
        if float(ram.get("ram_pct") or 0) < 88 and float(ram.get("avail_gb") or 4.0) >= 2.2:
            return []
        ps = self.fetch_ps_models(force=True)
        if not ps:
            return []
        now = time.monotonic()
        keep: set[str] = set()
        with self._lock:
            for item in ps:
                cname = item.get("canonical") or ""
                st = self._stats.get(cname)
                if st and (st.active_requests > 0 or (st.last_used_at and (now - st.last_used_at) < idle_seconds)):
                    keep.add(cname)
        if len(keep) == len(ps):
            return []
        try:
            from core.ollama_provider import unload_idle_models
            unloaded = unload_idle_models(self.base_url, keep_models=keep)
            if unloaded:
                self.invalidate_ps_cache()
            return unloaded
        except Exception:
            return []

    def prepare_residency_for_switch(
        self,
        target_model: str,
        *,
        loaded_ps: Optional[List[Dict[str, Any]]] = None,
    ) -> List[str]:
        """Free conflicting idle heavy models before loading when 8 GB GPU VRAM (+ CUDA Whisper) is tight."""
        canon = canonical_key_for(target_model)
        spec = SPEC_BY_CANONICAL.get(canon)
        needed_gb = float(spec.est_vram_gb if spec else 4.0)
        ps = loaded_ps if loaded_ps is not None else self.fetch_ps_models(force=False)
        other_loaded = [item for item in ps if item.get("canonical") and item.get("canonical") != canon]
        if not other_loaded:
            return []
        loaded_vram_gb = sum(float(item.get("vram_gb") or 0.0) for item in other_loaded)
        vram_hw = self.read_gpu_vram(force=False)
        total_gb = round(float(vram_hw.get("total_mb") or 8151) / 1024.0, 2)
        used_gb = round(float(vram_hw.get("used_mb") or 0) / 1024.0, 2)
        whisper_gb = self.get_whisper_vram_reserve_gb()
        safety_reserve_gb = 0.75 + whisper_gb
        ram = read_system_memory_pressure()
        ram_tight = float(ram.get("ram_pct") or 0) >= 88
        headroom_needed = (
            (loaded_vram_gb + needed_gb) > (total_gb - safety_reserve_gb)
            or (used_gb + needed_gb) > (total_gb - 0.35)
            or (ram_tight and len(other_loaded) >= 1)
        )
        if not headroom_needed and len(other_loaded) < 2:
            return []
        try:
            from core.ollama_provider import unload_idle_models
            unloaded = unload_idle_models(self.base_url, keep_models={canon})
            if unloaded:
                self.invalidate_ps_cache()
            return unloaded
        except Exception:
            return []

    def any_model_busy(self) -> bool:
        with self._lock:
            return any(st.active_requests > 0 for st in self._stats.values())

    def busy_model_names(self) -> set[str]:
        with self._lock:
            return {name for name, st in self._stats.items() if st.active_requests > 0}

    def select_model(
        self,
        prompt: str = "",
        *,
        installed_models: Optional[List[str]] = None,
        loaded_models: Optional[List[str]] = None,
        explicit_model: Optional[str] = None,
        allow_substitution: bool = False,
        num_predict: int = 512,
    ) -> Dict[str, Any]:
        """Select optimal local model according to mode, task type, and loaded VRAM residency."""
        self._ensure_profile_synced()

        if installed_models is None:
            tags = self.fetch_tags_metadata()
            installed_models = list(tags.keys()) if tags else []
            if not installed_models:
                from core.ollama_provider import get_available_ollama_models
                installed_models = get_available_ollama_models(self.base_url)

        if loaded_models is None:
            ps = self.fetch_ps_models()
            loaded_models = [item["name"] for item in ps]

        loaded_canonical = [canonical_key_for(m) for m in loaded_models if m]
        mode = self.get_mode()
        task_kind = classify_task(prompt)

        # 1. Explicit caller override (e.g. direct API caller / warm selected button)
        if explicit_model:
            resolved = resolve_installed_tag(explicit_model, installed_models)
            spec = SPEC_BY_CANONICAL.get(canonical_key_for(explicit_model))
            ctx = (spec.max_num_ctx if (spec and (len(prompt or "") > 3600 or num_predict > 1200)) else (spec.safe_num_ctx if spec else 2048))
            if resolved:
                return {
                    "model": resolved,
                    "canonical": canonical_key_for(resolved),
                    "mode": mode,
                    "pinned": False,
                    "task_kind": task_kind,
                    "routing_reason": f"explicit:{explicit_model}",
                    "will_switch": bool(loaded_canonical and canonical_key_for(resolved) not in loaded_canonical),
                    "safe_num_ctx": ctx,
                    "error": None,
                }
            # Explicit model requested not available
            return {
                "model": explicit_model if not installed_models else None,
                "canonical": canonical_key_for(explicit_model),
                "mode": mode,
                "pinned": True,
                "task_kind": task_kind,
                "routing_reason": "explicit_unavailable",
                "will_switch": False,
                "safe_num_ctx": 2048,
                "error": "PINNED_MODEL_UNAVAILABLE",
                "message": f"Selected model '{explicit_model}' is unavailable in Ollama.",
            }

        # 2. Manual Pinned Mode (GEMMA / LLAMA / QWEN) — respect strict pinning unless substitution authorized
        if mode in SPEC_BY_MODE:
            spec = SPEC_BY_MODE[mode]
            resolved = resolve_installed_tag(spec.canonical_name, installed_models)
            if resolved:
                return {
                    "model": resolved,
                    "canonical": spec.canonical_name,
                    "mode": mode,
                    "pinned": True,
                    "task_kind": task_kind,
                    "routing_reason": f"pinned_{mode}",
                    "will_switch": bool(loaded_canonical and spec.canonical_name not in loaded_canonical),
                    "safe_num_ctx": spec.max_num_ctx if (len(prompt or "") > 3600 or num_predict > 1200) else spec.safe_num_ctx,
                    "error": None,
                }
            fallback = installed_models[0] if (allow_substitution and installed_models) else None
            if fallback:
                return {
                    "model": fallback,
                    "canonical": canonical_key_for(fallback),
                    "mode": mode,
                    "pinned": True,
                    "task_kind": task_kind,
                    "routing_reason": f"pinned_{mode}_authorized_fallback",
                    "will_switch": True,
                    "safe_num_ctx": 2048,
                    "error": None,
                }
            return {
                "model": None,
                "canonical": spec.canonical_name,
                "mode": mode,
                "pinned": True,
                "task_kind": task_kind,
                "routing_reason": "pinned_unavailable",
                "will_switch": False,
                "safe_num_ctx": spec.safe_num_ctx,
                "error": "PINNED_MODEL_UNAVAILABLE",
                "suggested_substitute": installed_models[0] if installed_models else None,
                "message": (
                    f"Pinned model '{spec.canonical_name}' abhi available nahi hai. "
                    "Settings mein Auto mode ya doosre model par switch karne ki permission dein."
                ),
            }

        # 3. AUTO — Smart Resource-Aware & Benchmarked Tri-Model Routing
        has_gemma = resolve_installed_tag("gemma3:4b", installed_models)
        has_llama = resolve_installed_tag("llama3.1:8b", installed_models)
        has_qwen = resolve_installed_tag("qwen2.5:7b", installed_models)

        primary_loaded = loaded_canonical[0] if loaded_canonical else None
        chosen = None
        reason = "auto_fallback"

        if task_kind == "coding_structured":
            # qwen2.5:7b benchmarked highest on strict zero-bloat code adherence & accuracy
            if has_qwen:
                chosen = has_qwen
                reason = "auto_coding_qwen"
            elif has_llama:
                chosen = has_llama
                reason = "auto_coding_llama_fallback"
            elif has_gemma:
                chosen = has_gemma
                reason = "auto_coding_gemma_fallback"
        elif task_kind == "fast_lightweight":
            # Anti-thrash: switching costs ~11-14s on this hardware; stay sticky if llama/qwen is already warm!
            if primary_loaded == "llama3.1:8b" and has_llama:
                chosen = has_llama
                reason = "sticky_loaded_llama_avoid_switch"
            elif primary_loaded == "qwen2.5:7b" and has_qwen:
                chosen = has_qwen
                reason = "sticky_loaded_qwen_avoid_switch"
            elif has_gemma:
                chosen = has_gemma
                reason = "auto_fast_gemma"
            elif has_llama:
                chosen = has_llama
                reason = "auto_fast_llama_fallback"
        else:
            # Owner decision (rc.8): Auto general_reasoning prefers llama3.1:8b (12.09s cold vs 14.69s gemma3:4b).
            # Stay sticky on gemma3:4b only when gemma3:4b is already resident and the query is short/non-deep.
            words = len((prompt or "").split())
            deep_trigger = bool(_DEEP_REASONING_RE.search(prompt or "")) or words > 24
            if primary_loaded == "gemma3:4b" and has_gemma and not deep_trigger:
                chosen = has_gemma
                reason = "sticky_loaded_gemma_avoid_switch"
            elif has_llama:
                chosen = has_llama
                reason = "auto_general_llama"
            elif has_gemma:
                chosen = has_gemma
                reason = "auto_general_gemma_fallback"
            elif has_qwen:
                chosen = has_qwen
                reason = "auto_general_qwen_fallback"

        if not chosen and installed_models:
            chosen = installed_models[0]
            reason = "auto_first_installed"

        canon = canonical_key_for(chosen)
        spec = SPEC_BY_CANONICAL.get(canon)
        ctx = (
            spec.max_num_ctx
            if (spec and (len(prompt or "") > 3600 or num_predict > 1200))
            else (spec.safe_num_ctx if spec else 2048)
        )
        return {
            "model": chosen,
            "canonical": canon,
            "mode": mode,
            "pinned": False,
            "task_kind": task_kind,
            "routing_reason": reason,
            "will_switch": bool(loaded_canonical and canon and canon not in loaded_canonical),
            "safe_num_ctx": ctx,
            "error": None,
        }

    def get_preferred_prewarm_model(self, installed_models: Optional[List[str]] = None) -> Optional[str]:
        """Prewarm ONLY 1 primary model: pinned choice if pinned, else llama3.1:8b in Auto (faster cold load)."""
        if installed_models is None:
            from core.ollama_provider import get_available_ollama_models
            installed_models = get_available_ollama_models(self.base_url)
        if not installed_models:
            return None
        mode = self.get_mode()
        if mode in SPEC_BY_MODE:
            pinned = resolve_installed_tag(SPEC_BY_MODE[mode].canonical_name, installed_models)
            if pinned:
                return pinned
        return (
            resolve_installed_tag("llama3.1:8b", installed_models)
            or resolve_installed_tag("gemma3:4b", installed_models)
            or installed_models[0]
        )

    def acquire_slot(self, timeout: float = 25.0) -> bool:
        return self._req_semaphore.acquire(timeout=timeout)

    def release_slot(self) -> None:
        try:
            self._req_semaphore.release()
        except ValueError:
            pass

    def begin_request(self, model_name: Optional[str], *, routing_reason: str = "", switching: bool = False) -> None:
        canon = canonical_key_for(model_name)
        with self._lock:
            self._last_routing_reason = routing_reason or self._last_routing_reason
            st = self._stats.get(canon)
            if st is not None:
                st.active_requests += 1
                st.total_requests += 1
                st.request_state = "LOADING" if switching else "GENERATING"
                st.last_error = ""
            if model_name:
                self._active_model = canon or model_name

    def finish_request(
        self,
        model_name: Optional[str],
        *,
        success: bool = True,
        total_ms: float = 0.0,
        ttft_ms: Optional[float] = None,
        tok_per_sec: Optional[float] = None,
        switch_ms: Optional[float] = None,
        error: str = "",
    ) -> None:
        canon = canonical_key_for(model_name)
        with self._lock:
            if success and model_name:
                self._active_model = canon or model_name
                self._last_selected_model = canon or model_name
            if switch_ms is not None and switch_ms > 0:
                self._last_switch_ms = round(float(switch_ms), 2)
                self._ps_cache = (0.0, [])
            if ttft_ms is not None and ttft_ms >= 0:
                self._last_ttft_ms = round(float(ttft_ms), 2)
            if total_ms > 0:
                self._last_response_ms = round(float(total_ms), 2)
            st = self._stats.get(canon)
            if st is not None:
                st.active_requests = max(0, st.active_requests - 1)
                st.last_used_at = time.monotonic()
                if success:
                    st.loaded = True
                    st.vram_gb = SPEC_BY_CANONICAL[canon].est_vram_gb if canon in SPEC_BY_CANONICAL else st.vram_gb
                    st.request_state = "GENERATING" if st.active_requests > 0 else "IDLE"
                    if total_ms > 0:
                        st.last_inference_ms = round(float(total_ms), 2)
                        st.latencies_ms.append(float(total_ms))
                    if ttft_ms is not None:
                        st.last_ttft_ms = round(float(ttft_ms), 2)
                    if tok_per_sec is not None:
                        st.last_tok_per_sec = round(float(tok_per_sec), 2)
                    st.last_error = ""
                else:
                    if str(error or "").strip().upper() in {"CANCELLED", "PREEMPTED", "INTERRUPTED"}:
                        st.request_state = "GENERATING" if st.active_requests > 0 else "IDLE"
                    else:
                        st.request_state = "ERROR" if st.active_requests == 0 else "GENERATING"
                        st.last_error = str(error or "Inference failed")[:140]

    def reset_failed_models(self) -> None:
        with self._lock:
            for st in self._stats.values():
                if st.request_state == "ERROR":
                    st.request_state = "IDLE"
                st.last_error = ""

    def get_dashboard_snapshot(self, *, live_probe: bool = False) -> Dict[str, Any]:
        """Build complete read-only telemetry snapshot for Settings -> AI Models & Diagnostics."""
        self._ensure_profile_synced()
        tags = self.fetch_tags_metadata(force=live_probe) if live_probe else self._tags_cache[1]
        ps = self.fetch_ps_models(force=live_probe) if live_probe else self._ps_cache[1]
        vram = self.read_gpu_vram(force=live_probe) if live_probe else self._vram_cache[1]
        ram = read_system_memory_pressure()

        # Derive active loaded model name
        loaded_canon = [item["canonical"] for item in ps if item.get("canonical")]
        with self._lock:
            active_model = (loaded_canon[0] if loaded_canon else self._active_model) or (
                SPEC_BY_MODE[self._mode].canonical_name if self._mode in SPEC_BY_MODE else "gemma3:4b"
            )
            models_list = [self._stats[m.canonical_name].to_dict() for m in TRIAD_MODELS]
            return {
                "mode": self._mode,
                "cloud_policy": self.get_cloud_policy(),
                "active_model": active_model,
                "auto_routing_status": "ACTIVE (Smart 3-Model)" if self._mode == MODE_AUTO else f"PINNED ({self._mode.upper()})",
                "last_routing_reason": self._last_routing_reason,
                "loaded_models": loaded_canon,
                "installed_count": len(tags) if tags else sum(1 for m in models_list if m["installed"]),
                "vram": vram,
                "ram": ram,
                "whisper_vram_reserve_gb": self.get_whisper_vram_reserve_gb(),
                "recommended_keep_alive": self.recommended_keep_alive(),
                "model_switch_ms": self._last_switch_ms,
                "ttft_ms": self._last_ttft_ms,
                "last_response_ms": self._last_response_ms,
                "models": models_list,
            }


_ROUTER_LOCK = threading.Lock()
_GLOBAL_ROUTER: Optional[SmartModelRouter] = None


def get_smart_model_router() -> SmartModelRouter:
    global _GLOBAL_ROUTER
    with _ROUTER_LOCK:
        if _GLOBAL_ROUTER is None:
            _GLOBAL_ROUTER = SmartModelRouter()
        return _GLOBAL_ROUTER
