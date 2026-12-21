# core/ollama_provider.py
# Ollama Autonomous Local LLM Provider & Hardened Lifecycle Engine for JARVIS
# Models: 'fotiecodes/jarvis' (Stark Dialogue Fine-Tune) & 'gemma4:12b' (Tool-Use Model)

import os
import sys
import time
import json
import logging
import platform
import subprocess
import urllib.request
import urllib.error
import re
from urllib.parse import urlsplit
from core.conversation_style import CONVERSATION_STYLE
from typing import Dict, Any, List, Optional

logger = logging.getLogger("JARVIS.Ollama")

OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
DEFAULT_STARK_MODEL = "llama3.1:8b"
DEFAULT_FAST_MODEL = "gemma3:4b"
DEFAULT_CODING_MODEL = "qwen2.5:7b"
DEFAULT_TOOL_MODEL = "llama3.1:8b"
DEFAULT_KEEP_ALIVE = os.environ.get("OLLAMA_KEEP_ALIVE", "2h")


def unload_idle_models(
    base_url: str = OLLAMA_BASE_URL,
    timeout: float = 1.5,
    keep_models: Optional[set[str]] = None,
) -> List[str]:
    """Release loaded idle Ollama models cleanly from VRAM/RAM without touching busy or kept models."""
    unloaded: List[str] = []
    busy_keys: set[str] = set()
    keep_keys: set[str] = set()
    try:
        from core.smart_model_router import canonical_key_for, get_smart_model_router
        busy_keys = get_smart_model_router().busy_model_names()
        keep_keys = {canonical_key_for(k) for k in (keep_models or set()) if k}
    except Exception:
        busy_keys = set()
        canonical_key_for = lambda s: (s or "").strip().lower()
        keep_keys = {canonical_key_for(k) for k in (keep_models or set()) if k}
    try:
        req = urllib.request.Request(f"{base_url.rstrip('/')}/api/ps", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore") or "{}")
        for entry in payload.get("models") or []:
            name = str(entry.get("name") or entry.get("model") or "").strip()
            if not name:
                continue
            cname = canonical_key_for(name)
            if cname in busy_keys or cname in keep_keys or name in (keep_models or set()):
                if cname in busy_keys:
                    logger.info(f"[Ollama] Skipping unload for busy model '{name}'.")
                continue
            body = json.dumps({"model": name, "keep_alive": 0}).encode("utf-8")
            ureq = urllib.request.Request(
                f"{base_url.rstrip('/')}/api/generate",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(ureq, timeout=timeout):
                unloaded.append(name)
        if unloaded:
            try:
                get_smart_model_router().fetch_ps_models(force=True)
            except Exception:
                pass
    except Exception:
        pass
    return unloaded

_CODING_PROMPT_RE = re.compile(
    r"(?:\b(?:write|create|generate|fix|debug|refactor|review|optimize|explain|trace|compile|run)\b.{0,32}"
    r"\b(?:code|script|function|class|algorithm|traceback|syntax\s+error|unit\s*test|pytest|sql\s+query|regex|python|c\+\+|cpp|javascript|typescript|java|rust|golang|react|api\s+endpoint)\b"
    r"|\b(?:python|c\+\+|cpp|javascript|typescript|rust|pytest)\b.{0,24}\b(?:algorithm|script|function|debug|refactor|error|traceback|sorting|code)\b"
    r"|code\s+(?:likh|likho|likhna|bana|banao|fix|debug|explain|review|optimize|samjh|check))",
    re.IGNORECASE,
)


def is_coding_request(text: str) -> bool:
    """Return True when the prompt explicitly asks to write, debug, refactor, or explain code."""
    return bool(text and _CODING_PROMPT_RE.search(str(text)))

# Provider Status Constants
OLLAMA_STARTING = "OLLAMA_STARTING"
OLLAMA_READY = "OLLAMA_READY"
OLLAMA_UNAVAILABLE = "OLLAMA_UNAVAILABLE"
OLLAMA_MODEL_MISSING = "OLLAMA_MODEL_MISSING"
OLLAMA_ERROR = "OLLAMA_ERROR"
OLLAMA_INCOMPLETE = "OLLAMA_INCOMPLETE"
INCOMPLETE_REPLY_NOTICE = "Local Ollama reached its response limit. This answer is incomplete."
CHAT_TOKEN_BUDGET = 1536


class OllamaResponseLimit(RuntimeError):
    """Ollama stopped at its generation budget."""


def _generation_limit(response, budget):
    reason = response.get("done_reason")
    return reason == "length" or (not reason and isinstance(response.get("eval_count"), int)
                                  and response["eval_count"] >= budget)

# Global Process Lifecycle Guard
_OLLAMA_STARTUP_ATTEMPTED = False
_OLLAMA_LAST_STARTUP_TS = 0.0
_OLLAMA_PROCESS: Optional[subprocess.Popen] = None


# Availability cache: avoids repeated 1.5s-timeout HTTP requests
_AVAIL_CACHE_RESULT: Optional[bool] = None
_AVAIL_CACHE_TIME: float = 0.0
_AVAIL_CACHE_TTL_OK: float = 10.0    # cache positive result for 10s
_AVAIL_CACHE_TTL_FAIL: float = 5.0   # cache negative result for 5s (allows faster recovery detection)


# Models list cache
_MODELS_CACHE_RESULT: Optional[List[str]] = None
_MODELS_CACHE_TIME: float = 0.0
_MODELS_CACHE_TTL: float = 15.0


def invalidate_ollama_cache() -> None:
    """Explicitly invalidate the availability cache (e.g. after restart attempt)."""
    global _AVAIL_CACHE_RESULT, _AVAIL_CACHE_TIME, _MODELS_CACHE_RESULT, _MODELS_CACHE_TIME
    global _CACHED_HEALTH_RESULT, _LAST_HEALTH_CHECK_TIME
    _AVAIL_CACHE_RESULT = None
    _AVAIL_CACHE_TIME = 0.0
    _MODELS_CACHE_RESULT = None
    _MODELS_CACHE_TIME = 0.0
    _CACHED_HEALTH_RESULT = None
    _LAST_HEALTH_CHECK_TIME = 0.0


def _loopback_endpoint(url):
    try:
        parts = urlsplit(url)
        return (parts.scheme in {"http", "https"} and parts.hostname in {"127.0.0.1", "localhost", "::1"}
                and parts.username is None and parts.password is None and not parts.query
                and not parts.fragment and parts.path in {"", "/"})
    except ValueError:
        return False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def open_local_inference(base_url, request, timeout):
    if not _loopback_endpoint(base_url):
        raise ValueError("Local inference requires a loopback endpoint.")
    return _LOOPBACK_OPENER.open(request, timeout=timeout)


def is_ollama_available(base_url: str = OLLAMA_BASE_URL) -> bool:
    """Checks if local Ollama server is running and reachable. Results cached with short TTL."""
    global _AVAIL_CACHE_RESULT, _AVAIL_CACHE_TIME, _MODELS_CACHE_RESULT, _MODELS_CACHE_TIME
    if not _loopback_endpoint(base_url):
        return False
    if "localhost" in base_url:
        base_url = base_url.replace("localhost", "127.0.0.1")
    now = time.time()
    if _AVAIL_CACHE_RESULT is not None:
        ttl = _AVAIL_CACHE_TTL_OK if _AVAIL_CACHE_RESULT else _AVAIL_CACHE_TTL_FAIL
        if (now - _AVAIL_CACHE_TIME) < ttl:
            return _AVAIL_CACHE_RESULT
    try:
        resp = _LOOPBACK_OPENER.open(f"{base_url}/api/tags", timeout=1.5)
        try:
            result = resp.status == 200
            if result:
                try:
                    raw = resp.read()
                    if isinstance(raw, (bytes, bytearray)) and raw:
                        data = json.loads(raw.decode("utf-8"))
                        models = data.get("models", [])
                        names = [m["name"] for m in models if isinstance(m, dict) and isinstance(m.get("name"), str) and m["name"].strip()]
                        if names:
                            _MODELS_CACHE_RESULT = names
                            _MODELS_CACHE_TIME = now
                except Exception:
                    pass
        finally:
            resp.close()
    except Exception:
        result = False
    _AVAIL_CACHE_RESULT = result
    _AVAIL_CACHE_TIME = now
    return result


def get_available_ollama_models(base_url: str = OLLAMA_BASE_URL) -> List[str]:
    """Returns list of installed local Ollama models with short TTL caching."""
    global _MODELS_CACHE_RESULT, _MODELS_CACHE_TIME
    if not _loopback_endpoint(base_url):
        return []
    if "localhost" in base_url:
        base_url = base_url.replace("localhost", "127.0.0.1")
    now = time.time()
    if _MODELS_CACHE_RESULT is not None and (now - _MODELS_CACHE_TIME) < _MODELS_CACHE_TTL:
        return _MODELS_CACHE_RESULT

    try:
        with _LOOPBACK_OPENER.open(f"{base_url}/api/tags", timeout=1.5) as req:
            if req.status == 200:
                data = json.loads(req.read().decode("utf-8"))
                models = data.get("models", [])
                names = [m["name"] for m in models if isinstance(m, dict) and isinstance(m.get("name"), str) and m["name"].strip()]
                _MODELS_CACHE_RESULT = names
                _MODELS_CACHE_TIME = now
                return names
    except Exception as e:
        logger.debug(f"Failed to fetch Ollama models: {e}")
    return []


_LAST_HEALTH_CHECK_TIME: float = 0.0
_CACHED_HEALTH_RESULT: Optional[Dict[str, Any]] = None

def check_ollama_health(base_url: str = OLLAMA_BASE_URL, required_model: Optional[str] = None) -> Dict[str, Any]:
    """
    Full readiness sequence:
    1. Server reachable? (GET /api/tags)
    2. API healthy?
    3. Required model present?
    4. Returns diagnostic dict with status token (cached for 15s when healthy).
    """
    global _LAST_HEALTH_CHECK_TIME, _CACHED_HEALTH_RESULT
    if not _loopback_endpoint(base_url):
        return {"ready": False, "models": [], "status": OLLAMA_ERROR, "error": "Loopback endpoint required."}
    now = time.time()
    if _CACHED_HEALTH_RESULT and _CACHED_HEALTH_RESULT.get("ready") and (now - _LAST_HEALTH_CHECK_TIME < 15.0):
        if not required_model or any(required_model.lower() in m.lower() for m in _CACHED_HEALTH_RESULT.get("models", [])):
            return _CACHED_HEALTH_RESULT

    if not is_ollama_available(base_url):
        res = {
            "ready": False,
            "status": OLLAMA_UNAVAILABLE,
            "models": [],
            "error": f"Ollama server is not reachable at {base_url}."
        }
        _CACHED_HEALTH_RESULT = res
        _LAST_HEALTH_CHECK_TIME = now
        return res

    models = get_available_ollama_models(base_url)
    if not models:
        return {"ready": False, "models": [], "status": OLLAMA_MODEL_MISSING,
                "error": "No local Ollama model is installed."}
    if required_model:
        model_found = any(required_model.lower() in m.lower() for m in models)
        if not model_found:
            res = {
                "ready": False,
                "status": OLLAMA_MODEL_MISSING,
                "missing_model": required_model,
                "models": models,
                "error": f"Required model '{required_model}' is not installed in local Ollama."
            }
            _CACHED_HEALTH_RESULT = res
            _LAST_HEALTH_CHECK_TIME = now
            return res

    res = {
        "ready": True,
        "status": OLLAMA_READY,
        "models": models,
        "error": None
    }
    _CACHED_HEALTH_RESULT = res
    _LAST_HEALTH_CHECK_TIME = now
    return res


def find_ollama_executable() -> Optional[str]:
    """Finds Ollama executable from PATH or standard Windows installation locations."""
    import shutil
    in_path = shutil.which("ollama")
    if in_path:
        return in_path

    candidates = [
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Ollama\ollama.exe"),
        r"C:\Program Files\Ollama\ollama.exe",
        r"C:\Program Files (x86)\Ollama\ollama.exe"
    ]
    for cand in candidates:
        if os.path.exists(cand):
            return cand
    return None


def auto_start_ollama(base_url: str = OLLAMA_BASE_URL, max_wait_sec: float = 4.0) -> bool:
    """
    Safely attempts to start local 'ollama serve' in background if not already running.
    - Non-blocking terminal (creationflags=subprocess.CREATE_NO_WINDOW on Windows).
    - Prevents duplicate process launching.
    - Bounded startup retry loop.
    """
    global _OLLAMA_STARTUP_ATTEMPTED, _OLLAMA_LAST_STARTUP_TS, _OLLAMA_PROCESS

    if not _loopback_endpoint(base_url):
        return False
    if is_ollama_available(base_url):
        logger.info("[Ollama] Server is already running and healthy.")
        return True

    if _OLLAMA_STARTUP_ATTEMPTED and (time.monotonic() - _OLLAMA_LAST_STARTUP_TS) < 120.0:
        logger.info("[Ollama] Auto-start already attempted recently in this session.")
        return is_ollama_available(base_url)

    _OLLAMA_STARTUP_ATTEMPTED = True
    _OLLAMA_LAST_STARTUP_TS = time.monotonic()

    exe_path = find_ollama_executable()
    if not exe_path:
        logger.warning("[Ollama] Ollama executable not found in PATH or standard installation paths. Download official installer from https://ollama.com/download/OllamaSetup.exe to enable local offline AI.")
        return False

    logger.info(f"[Ollama] Server not detected. Attempting background startup via executable '{exe_path}'...")

    try:
        cflags = subprocess.CREATE_NO_WINDOW if platform.system() == "Windows" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        _OLLAMA_PROCESS = subprocess.Popen(
            [exe_path, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=cflags
        )
        logger.info(f"[Ollama] Spawned background process pid={_OLLAMA_PROCESS.pid}")

        # Invalidate availability cache so health checks make real HTTP requests
        invalidate_ollama_cache()
        # Bounded health-check poll loop
        start_time = time.time()
        while time.time() - start_time < max_wait_sec:
            time.sleep(0.5)
            invalidate_ollama_cache()
            if is_ollama_available(base_url):
                logger.info("[Ollama] Background startup succeeded. Server is now ONLINE.")
                return True

    except Exception as e:
        logger.warning(f"[Ollama] Autonomous startup failed: {e}")

    return is_ollama_available(base_url)


def ensure_ollama_ready(
    base_url: str = OLLAMA_BASE_URL,
    required_model: Optional[str] = None,
    auto_start: bool = True
) -> Dict[str, Any]:
    """
    Guarantees readiness check + optional safe auto-start sequence.
    """
    health = check_ollama_health(base_url, required_model)
    if health["ready"]:
        return health

    if auto_start and health["status"] == OLLAMA_UNAVAILABLE:
        started = auto_start_ollama(base_url)
        if started:
            health = check_ollama_health(base_url, required_model)

    return health


def generate_ollama_response(
    prompt: str,
    system_prompt: str = "",
    model: Optional[str] = None,
    temperature: float = 0.7,
    base_url: str = OLLAMA_BASE_URL,
    auto_start: bool = True,
    timeout: float = 15.0,
    num_predict: int = 128,
    is_prewarm: bool = False,
) -> Dict[str, Any]:
    """
    Generates response from local Ollama model with hardened lifecycle.
    Defaults to 'fotiecodes/jarvis' or 'gemma4:12b' if installed.
    """
    from core.execution_control import execution_cancelled

    if execution_cancelled():
        return {"success": False, "text": "", "status": "CANCELLED", "error": "Local inference cancelled."}
    if not _loopback_endpoint(base_url):
        return {"success": False, "text": "", "error": "Loopback endpoint required.", "status": OLLAMA_ERROR}
    if "localhost" in base_url:
        base_url = base_url.replace("localhost", "127.0.0.1")

    readiness = ensure_ollama_ready(base_url, required_model=model, auto_start=auto_start)
    if not readiness["ready"]:
        return {
            "success": False,
            "text": "",
            "error": readiness.get("error") or "Ollama service unavailable.",
            "status": readiness.get("status", OLLAMA_UNAVAILABLE)
        }

    available_models = readiness.get("models", [])
    selected_model = model or _preferred_model(available_models)
    if not selected_model:
        return {"success": False, "text": "", "status": OLLAMA_MODEL_MISSING,
                "error": "No local Ollama model is installed."}

    router = None
    active_router = None
    slot_acquired = False
    t_queue0 = time.monotonic()
    queue_ms = 0.0
    mem_snapshot: Dict[str, Any] = {}
    vram_snapshot: Dict[str, int] = {}
    try:
        from core.smart_model_router import get_smart_model_router, read_system_memory_pressure
        active_router = get_smart_model_router()
        mem_snapshot = read_system_memory_pressure()
        vram_snapshot = active_router.read_gpu_vram()
        slot_acquired = active_router.acquire_slot(timeout=max(1.0, min(timeout, 25.0)))
        queue_ms = round((time.monotonic() - t_queue0) * 1000.0, 2)
        if not slot_acquired:
            return {"success": False, "text": "", "status": OLLAMA_ERROR,
                    "error": "Local model request queue busy; please retry."}
    except Exception as exc:
        logger.warning("Local model admission failed (%s)", type(exc).__name__)
        return {"success": False, "text": "", "status": OLLAMA_ERROR,
                "error": "Local model scheduler unavailable."}

    t0 = time.monotonic()
    try:
        active_router.prepare_residency_for_switch(selected_model)
        active_router.begin_request(selected_model, routing_reason="generate_ollama_response")
        router = active_router
        num_ctx, num_gpu = _adaptive_ctx_and_gpu(
            selected_model, num_predict, router or active_router, prompt_len=len(prompt or "")
        )
        options_payload = {
            "temperature": temperature,
            "num_predict": num_predict,
            "num_ctx": num_ctx,
        }
        if num_gpu is not None:
            options_payload["num_gpu"] = num_gpu

        try:
            dynamic_keep_alive = active_router.recommended_keep_alive()
        except Exception:
            dynamic_keep_alive = DEFAULT_KEEP_ALIVE
        payload = {
            "model": selected_model,
            "think": False,
            "prompt": prompt,
            "system": system_prompt or CONVERSATION_STYLE,
            "stream": True,
            "options": options_payload,
            "keep_alive": dynamic_keep_alive
        }

        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{base_url}/api/generate",
            data=data,
            headers={"Content-Type": "application/json", "Connection": "keep-alive"},
            method="POST"
        )
        with open_local_inference(base_url, req, timeout) as resp:
            chunks: List[str] = []
            res_json: Dict[str, Any] = {}
            first_token_ms: Optional[float] = None
            raw_lines = 0
            for raw_line in resp:
                raw_lines += 1
                if execution_cancelled():
                    if router:
                        router.finish_request(selected_model, success=False, error="CANCELLED")
                    return {"success": False, "text": "", "status": "CANCELLED", "error": "Local inference cancelled."}
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                obj = json.loads(line)
                if isinstance(obj, dict):
                    piece = obj.get("response") or ""
                    if piece:
                        if first_token_ms is None:
                            first_token_ms = round((time.monotonic() - t0) * 1000.0, 2)
                        chunks.append(piece)
                    res_json = obj
                    if obj.get("done") is True:
                        break
            if raw_lines == 0 and hasattr(resp, "read"):
                raw_body = resp.read()
                if raw_body:
                    for seg in raw_body.decode("utf-8", errors="replace").splitlines():
                        seg = seg.strip()
                        if not seg:
                            continue
                        obj = json.loads(seg)
                        if isinstance(obj, dict):
                            piece = obj.get("response") or ""
                            if piece:
                                if first_token_ms is None:
                                    first_token_ms = round((time.monotonic() - t0) * 1000.0, 2)
                                chunks.append(piece)
                            res_json = obj
            if execution_cancelled():
                if router:
                    router.finish_request(selected_model, success=False, error="CANCELLED")
                return {"success": False, "text": "", "status": "CANCELLED", "error": "Local inference cancelled."}
            response_text = ("".join(chunks) or str(res_json.get("response") or "")).strip()
            done_reason = res_json.get("done_reason")
            total_ms = round((time.monotonic() - t0) * 1000.0, 2)
            load_ms = round(float(res_json.get("load_duration") or 0) / 1e6, 2)
            eval_cnt = int(res_json.get("eval_count") or 0)
            eval_ns = int(res_json.get("eval_duration") or 0)
            gen_ms = round(eval_ns / 1e6, 2) if eval_ns > 0 else round(max(0.0, total_ms - (first_token_ms or 0.0)), 2)
            tps = round(eval_cnt / (eval_ns / 1e9), 2) if eval_ns > 0 and eval_cnt > 0 else None
            ttft_val = first_token_ms if first_token_ms is not None else total_ms
            stage_timings = {
                "queue_ms": queue_ms,
                "load_ms": load_ms,
                "first_token_ms": ttft_val,
                "gen_ms": gen_ms,
                "total_ms": total_ms,
            }
            resource_snapshot = {
                "free_ram_gb": mem_snapshot.get("avail_gb"),
                "commit_free_gb": round(float(mem_snapshot.get("commit_free_bytes", 0)) / (1024.0 ** 3), 2) if mem_snapshot.get("commit_free_bytes") else None,
                "vram_used_mb": vram_snapshot.get("used_mb"),
                "vram_total_mb": vram_snapshot.get("total_mb"),
            }
            try:
                from core.trace_context import get_trace_id
                tid = get_trace_id() or "-"
            except Exception:
                tid = "-"
            logger.info(
                "Ollama terminal trace=%s model=%s reason=%s tokens=%s budget=%d queue_ms=%.1f load_ms=%.1f ttft_ms=%.1f gen_ms=%.1f duration_ms=%d free_ram_gb=%s commit_free_gb=%s vram_used_mb=%s",
                tid, selected_model, done_reason or "unspecified", res_json.get("eval_count"),
                num_predict, queue_ms, load_ms, ttft_val, gen_ms, int(total_ms),
                resource_snapshot.get("free_ram_gb"), resource_snapshot.get("commit_free_gb"), resource_snapshot.get("vram_used_mb"),
            )
            if not response_text or res_json.get("error") or res_json.get("done") is False:
                if router:
                    router.finish_request(selected_model, success=False, total_ms=total_ms, error="EMPTY_RESPONSE")
                return {"success": False, "text": "", "status": OLLAMA_ERROR,
                        "error": "Local inference returned no complete answer."}
            if (not is_prewarm) and _generation_limit(res_json, num_predict):
                if router:
                    router.finish_request(selected_model, success=False, total_ms=total_ms, error=OLLAMA_INCOMPLETE)
                return {"success": False, "text": response_text, "status": OLLAMA_INCOMPLETE,
                        "error": INCOMPLETE_REPLY_NOTICE, "model_used": selected_model,
                        "done_reason": "length"}
            if router:
                router.finish_request(
                    selected_model,
                    success=True,
                    total_ms=total_ms,
                    tok_per_sec=tps,
                    switch_ms=load_ms if load_ms >= 350.0 else None,
                )
            try:
                import core.ai_policy as ai_policy
                ai_policy.record_local_ai_call(selected_model)
            except Exception:
                pass
            return {
                "success": True,
                "text": response_text,
                "model_used": selected_model,
                "done_reason": done_reason,
                "queue_ms": queue_ms,
                "first_token_ms": ttft_val,
                "gen_ms": gen_ms,
                "total_ms": int(total_ms),
                "load_ms": load_ms,
                "tok_per_sec": tps,
                "stage_timings": stage_timings,
                "resource_snapshot": resource_snapshot,
                "status": OLLAMA_READY
            }
    except Exception as e:
        logger.warning("Ollama generation failed model=%s error_type=%s", selected_model, type(e).__name__)
        if router:
            router.finish_request(selected_model, success=False, total_ms=round((time.monotonic() - t0) * 1000.0, 2), error=str(e))
        return {
            "success": False,
            "text": "",
            "error": str(e),
            "status": OLLAMA_ERROR
        }
    finally:
        if slot_acquired and active_router is not None:
            active_router.release_slot()


import threading

_OLLAMA_PROVIDER_LOCK = threading.Lock()
_GLOBAL_OLLAMA_PROVIDER_INSTANCE: Optional['OllamaProvider'] = None


def get_ollama_provider(base_url: str = OLLAMA_BASE_URL) -> 'OllamaProvider':
    """Thread-safe singleton accessor for OllamaProvider to avoid repeated re-initialization overhead."""
    global _GLOBAL_OLLAMA_PROVIDER_INSTANCE
    with _OLLAMA_PROVIDER_LOCK:
        if _GLOBAL_OLLAMA_PROVIDER_INSTANCE is None or (
            base_url and getattr(_GLOBAL_OLLAMA_PROVIDER_INSTANCE, "base_url", OLLAMA_BASE_URL) != base_url
        ):
            _GLOBAL_OLLAMA_PROVIDER_INSTANCE = OllamaProvider(base_url=base_url)
        return _GLOBAL_OLLAMA_PROVIDER_INSTANCE

def _adaptive_ctx_and_gpu(
    selected_model: str,
    num_predict: int,
    router: Any = None,
    *,
    prompt_len: int = 0,
) -> tuple[int, Optional[int]]:
    """Keep resident models at stable num_ctx (2048 for normal turns) to avoid KV-cache reloads."""
    lower = (selected_model or "").lower()
    is_8b = "8b" in lower or "llama3.1" in lower
    free_mb = None
    resident_ctx = 0
    if router is not None:
        if hasattr(router, "fetch_ps_models"):
            try:
                for entry in router.fetch_ps_models(force=False) or []:
                    if str(entry.get("name") or "").lower() == lower:
                        resident_ctx = int(entry.get("context_length") or 0)
                        break
            except Exception:
                resident_ctx = 0
        if hasattr(router, "read_gpu_vram"):
            try:
                vram = router.read_gpu_vram(force=False) or {}
                total_mb = int(vram.get("total_mb") or 0)
                used_mb = int(vram.get("used_mb") or 0)
                if total_mb > 0:
                    free_mb = max(0, total_mb - used_mb)
            except Exception:
                free_mb = None
    needs_wide_ctx = prompt_len > 3600 or num_predict > 960
    if resident_ctx == 2048 and not needs_wide_ctx:
        num_ctx = 2048
    elif is_8b:
        num_ctx = 4096 if (needs_wide_ctx and free_mb is not None and free_mb >= 6400) else 2048
    else:
        num_ctx = 4096 if needs_wide_ctx else 2048
    # Only pass num_gpu=99 when VRAM headroom permits or loading cold without an already resident context;
    # for resident_ctx == 2048 on exact matching num_ctx, preserve runner stability.
    if resident_ctx > 0 and num_ctx == resident_ctx and not needs_wide_ctx:
        num_gpu = None
    else:
        num_gpu = 99 if (free_mb is None or free_mb >= 4200 or not is_8b) else None
    return num_ctx, num_gpu


def _preferred_model(models):
    for name in (
        "llama3.1:8b",
        "llama3.1:latest",
        "llama3.1",
        "fotiecodes/jarvis:latest",
        "fotiecodes/jarvis",
        "gemma4:12b",
        "gemma:12b",
        "llama3:latest",
    ):
        if name in models:
            return name
    return next(iter(models), None)


def _preferred_coding_model(models):
    for name in (
        "qwen2.5:7b",
        "qwen2.5-coder:7b",
        "qwen2.5-coder:latest",
        "qwen2.5:latest",
        "qwen2.5",
    ):
        if name in models:
            return name
    for m in models:
        if m.lower().startswith("qwen2.5"):
            return m
    return _preferred_model(models)


class OllamaProvider:
    """
    Authoritative Ollama Local LLM Provider Class for JARVIS.
    Supports chat, streaming, structured output, model auto-discovery,
    general (Llama 3.1 8B) vs coding (Qwen 2.5) selection, health checks, metrics tracking, and cancellation.
    """
    def __init__(
        self,
        base_url: str = OLLAMA_BASE_URL,
        persona_model: Optional[str] = None,
        tool_model: Optional[str] = None,
        coding_model: Optional[str] = None,
        fast_model: Optional[str] = None,
    ):
        self.base_url = base_url
        self._available_models = get_available_ollama_models(base_url)

        self.fast_model = fast_model or (DEFAULT_FAST_MODEL if DEFAULT_FAST_MODEL in self._available_models else None)
        self.persona_model = persona_model or _preferred_model(self._available_models)
        self.tool_model = tool_model or self.persona_model
        self.coding_model = coding_model or _preferred_coding_model(self._available_models) or self.persona_model

        logger.info(
            f"[OllamaProvider] Initialized. Fast model: '{self.fast_model}', "
            f"Persona model: '{self.persona_model}', Coding model: '{self.coding_model}', Tool model: '{self.tool_model}'"
        )

    def select_model_for_prompt(self, prompt: str, explicit_model: Optional[str] = None) -> Optional[str]:
        """Delegate model choice to SmartModelRouter (Auto tri-model or pinned user choice)."""
        cached = getattr(self, "_available_models", None) or []
        if not explicit_model and not self.persona_model and not cached:
            try:
                from core.smart_model_router import get_smart_model_router, MODE_AUTO
                if get_smart_model_router().get_mode() == MODE_AUTO:
                    return None
            except Exception:
                return None
        models = cached or get_available_ollama_models(self.base_url) or []
        try:
            from core.smart_model_router import get_smart_model_router
            dec = get_smart_model_router().select_model(
                prompt,
                installed_models=models,
                explicit_model=explicit_model,
            )
            if dec.get("model"):
                return dec["model"]
            if dec.get("error") == "PINNED_MODEL_UNAVAILABLE":
                return None
        except Exception:
            pass
        if explicit_model:
            return explicit_model
        if is_coding_request(prompt):
            resolved = _preferred_coding_model(models) if models else None
            return resolved or getattr(self, "coding_model", None) or self.persona_model
        return self.persona_model

    def health_check(self) -> Dict[str, Any]:
        """Returns structured diagnostic status dict."""
        installed = find_ollama_executable() is not None or is_ollama_available(self.base_url)
        online = is_ollama_available(self.base_url)
        models = get_available_ollama_models(self.base_url) if online else []
        ready = online and bool(models)
        return {
            "ready": ready,
            "installed": installed,
            "service": "ONLINE" if online else "OFFLINE",
            "status": "OLLAMA_READY" if ready else ("OLLAMA_UNAVAILABLE" if not online else "OLLAMA_MODEL_MISSING"),
            "models": models,
            "selected_persona_model": self.persona_model,
            "selected_coding_model": getattr(self, "coding_model", self.persona_model),
            "selected_tool_model": self.tool_model
        }

    def chat(self, prompt: str, system_prompt: str = "", model: Optional[str] = None, temperature: float = 0.7, timeout: float = 60.0) -> Dict[str, Any]:
        """Synchronous chat response generation with latency metrics."""
        target_model = self.select_model_for_prompt(prompt, explicit_model=model)
        result = generate_ollama_response(
            prompt=prompt,
            system_prompt=system_prompt,
            model=target_model,
            temperature=temperature,
            base_url=self.base_url,
            timeout=timeout,
            num_predict=CHAT_TOKEN_BUDGET,
        )
        # A provider first created while Ollama was offline can discover the
        # installed model when the service becomes available.
        if not self.persona_model and not model and result.get("model_used"):
            self.persona_model = result["model_used"]
            self.tool_model = self.tool_model or self.persona_model
            self.coding_model = getattr(self, "coding_model", None) or self.persona_model
        return result

    def chat_stream(self, prompt: str, system_prompt: str = "", model: Optional[str] = None, temperature: float = 0.7, timeout: float = 60.0):
        """Streaming chat response token generator. Does not block audio capture/VAD."""
        from core.execution_control import execution_cancelled

        try:
            from core.smart_model_router import get_smart_model_router
            router = get_smart_model_router()
            live_models = get_available_ollama_models(self.base_url)
            installed_for_stream = live_models or [
                m for m in (getattr(self, "fast_model", None), self.persona_model, getattr(self, "coding_model", None)) if m
            ]
            dec = router.select_model(prompt, installed_models=installed_for_stream, explicit_model=model)
            if dec.get("error") == "PINNED_MODEL_UNAVAILABLE":
                raise RuntimeError(dec.get("message") or "Pinned Ollama model unavailable.")
            target_model = dec.get("model") or self.select_model_for_prompt(prompt, explicit_model=model) or self.persona_model
            safe_ctx = int(dec.get("safe_num_ctx") or 2048)
        except RuntimeError:
            raise
        except Exception:
            router = None
            target_model = self.select_model_for_prompt(prompt, explicit_model=model) or _preferred_model(get_available_ollama_models(self.base_url))
            safe_ctx = 2048
        if not target_model:
            raise RuntimeError("Local response stream interrupted: no installed model available.")
        slot_acquired = False
        if router is not None:
            slot_acquired = router.acquire_slot(timeout=min(timeout, 25.0))
            if not slot_acquired:
                raise RuntimeError("Local response stream queue busy.")
        t0 = time.monotonic()
        first_token_time = None
        ttft_ms = None
        begun = False
        try:
            if router is not None:
                router.prepare_residency_for_switch(target_model)
                router.begin_request(target_model, routing_reason="chat_stream")
                begun = True
            safe_ctx, num_gpu = _adaptive_ctx_and_gpu(target_model, CHAT_TOKEN_BUDGET, router)
            stream_opts = {
                "temperature": temperature,
                "num_predict": CHAT_TOKEN_BUDGET,
                "num_ctx": safe_ctx,
            }
            if num_gpu is not None:
                stream_opts["num_gpu"] = num_gpu
            payload = {
                "model": target_model,
                "think": False,
                "prompt": prompt,
                "system": system_prompt or CONVERSATION_STYLE,
                "stream": True,
                "options": stream_opts,
                "keep_alive": DEFAULT_KEEP_ALIVE
            }
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                f"{self.base_url}/api/generate",
                data=data,
                headers={"Content-Type": "application/json", "Connection": "keep-alive"},
                method="POST"
            )
            if execution_cancelled():
                raise RuntimeError("Local inference cancelled.")
            with open_local_inference(self.base_url, req, timeout) as resp:
                for line in resp:
                    if execution_cancelled() or time.monotonic() - t0 >= timeout:
                        raise RuntimeError("Local inference cancelled or timed out.")
                    if not line.strip():
                        continue
                    chunk = json.loads(line)
                    if chunk.get("error"):
                        raise RuntimeError("Ollama rejected the stream.")
                    token = chunk.get("response", "")
                    if token:
                        if first_token_time is None:
                            first_token_time = time.monotonic()
                            ttft_ms = round((first_token_time - t0) * 1000.0, 2)
                            logger.info("Ollama first token in %d ms", ttft_ms)
                        yield token
                    if chunk.get("done") is True:
                        if first_token_time is None:
                            raise RuntimeError("Empty local stream.")
                        total_ms = round((time.monotonic() - t0) * 1000.0, 2)
                        eval_cnt = int(chunk.get("eval_count") or 0)
                        eval_ns = int(chunk.get("eval_duration") or 0)
                        tps = round(eval_cnt / (eval_ns / 1e9), 2) if eval_ns > 0 and eval_cnt > 0 else None
                        load_ms = round(float(chunk.get("load_duration") or 0) / 1e6, 2)
                        logger.info("Ollama stream terminal model=%s reason=%s tokens=%s budget=%d",
                                    target_model, chunk.get("done_reason"), chunk.get("eval_count"), CHAT_TOKEN_BUDGET)
                        if _generation_limit(chunk, CHAT_TOKEN_BUDGET):
                            if router is not None:
                                router.finish_request(target_model, success=False, total_ms=total_ms, ttft_ms=ttft_ms, error=OLLAMA_INCOMPLETE)
                            raise OllamaResponseLimit(INCOMPLETE_REPLY_NOTICE)
                        if router is not None:
                            router.finish_request(
                                target_model,
                                success=True,
                                total_ms=total_ms,
                                ttft_ms=ttft_ms,
                                tok_per_sec=tps,
                                switch_ms=load_ms if load_ms >= 350.0 else None,
                            )
                        from core.ai_policy import record_local_ai_call
                        record_local_ai_call(target_model)
                        return
                raise RuntimeError("Ollama stream ended before completion.")
        except GeneratorExit:
            if begun:
                router.finish_request(target_model, success=False, error="CANCELLED")
            raise
        except OllamaResponseLimit:
            raise
        except Exception as exc:
            if begun:
                router.finish_request(
                    target_model,
                    success=False,
                    total_ms=round((time.monotonic() - t0) * 1000.0, 2),
                    ttft_ms=ttft_ms,
                    error=type(exc).__name__,
                )
            raise RuntimeError("Local response stream interrupted.") from exc
        finally:
            if router is not None and slot_acquired:
                router.release_slot()

    def generate_structured_action(self, prompt: str, allowed_tools: List[str], model: Optional[str] = None, timeout: float = 60.0) -> Dict[str, Any]:
        """
        Generates structured JSON action proposals using tool model.
        Strictly validates JSON structure, limits token prediction for ultra-low latency,
        enforces format='json', and blocks raw shell / subprocess execution.
        """
        target_model = model or self.tool_model or DEFAULT_TOOL_MODEL
        sys_prompt = (
            f"You are JARVIS reasoning engine. Output ONLY a raw valid JSON object matching this schema:\n"
            f'{{"type": "action", "capability": "<tool_name>", "action": "<action_name>", "target": "<target_or_args>"}}\n'
            f"Allowed capabilities: {allowed_tools}.\n"
            f"CRITICAL: Do NOT output thinking, reasoning, explanation, shell commands, or markdown formatting."
        )

        # High-performance payload with format='json', low num_predict and keep_alive
        payload = {
            "model": target_model,
            "think": False,
            "prompt": prompt,
            "system": sys_prompt,
            "format": "json",
            "stream": False,
            "options": {
                "temperature": 0.0,
                "num_predict": 128,
                "num_ctx": 2048,
            },
            "keep_alive": DEFAULT_KEEP_ALIVE
        }

        t0 = time.monotonic()
        try:
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                f"{self.base_url}/api/generate",
                data=data,
                headers={"Content-Type": "application/json", "Connection": "keep-alive"},
                method="POST"
            )
            with open_local_inference(self.base_url, req, timeout) as resp:
                res_json = json.loads(resp.read().decode("utf-8"))
                if res_json.get("error") or res_json.get("done") is False or _generation_limit(res_json, 128):
                    return {"success": False, "error": "Ollama structured generation did not complete."}
                raw_text = res_json.get("response", "").strip()
                total_ms = int((time.time() - t0) * 1000)

                # Clean markdown or thought tags if present
                if "<thought>" in raw_text and "</thought>" in raw_text:
                    raw_text = raw_text.split("</thought>")[-1].strip()
                if "```" in raw_text:
                    lines = raw_text.split("\n")
                    lines = [l for l in lines if not l.strip().startswith("```")]
                    raw_text = "\n".join(lines).strip()

                try:
                    parsed = json.loads(raw_text)
                except Exception:
                    import re
                    match = re.search(r'\{.*\}', raw_text, re.DOTALL)
                    if match:
                        parsed = json.loads(match.group(0))
                    else:
                        raise

                if not isinstance(parsed, dict):
                    return {"success": False, "error": "Invalid structured response: not a JSON object"}
                
                # Security Rule Validation
                cap = parsed.get("capability") or parsed.get("tool") or parsed.get("type")
                if not isinstance(cap, str) or cap not in allowed_tools:
                    logger.warning("Rejected an unregistered Ollama capability")
                    return {"success": False, "error": "SECURITY_REJECT: Unregistered capability."}

                return {
                    "success": True,
                    "action_proposal": parsed,
                    "model_used": target_model,
                    "total_ms": total_ms
                }
        except Exception as parse_err:
            logger.warning(f"[OllamaProvider] Structured action generation/parse failed: {parse_err}")
            return {"success": False, "error": f"Structured action error: {parse_err}"}


def prewarm_ollama(model: Optional[str] = None, base_url: str = OLLAMA_BASE_URL) -> None:
    """Non-blocking background pre-warming of Ollama model."""
    def _run():
        try:
            from core.smart_model_router import defer_background_load, read_system_memory_pressure
            if defer_background_load(read_system_memory_pressure()):
                return
            if is_ollama_available(base_url):
                logger.info(f"[Ollama] Pre-warming local model '{model or DEFAULT_STARK_MODEL}'...")
                result = generate_ollama_response(
                    prompt="System readiness ping.",
                    system_prompt="You are JARVIS. Reply in 1 word.",
                    model=model,
                    timeout=15.0,
                    base_url=base_url
                )
                logger.info("[Ollama] Model pre-warm %s.", "complete" if result.get("success") else "unavailable")
        except Exception as e:
            logger.debug(f"[Ollama] Pre-warm non-fatal error: {e}")

    threading.Thread(target=_run, daemon=True, name="Ollama_Prewarm_Daemon").start()


