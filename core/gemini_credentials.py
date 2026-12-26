"""Secure Gemini API key validation, credential swapping, redaction, and HTTP 429 diagnosis.

Security invariants:
- Never logs, prints, returns, or writes plaintext API keys to disk.
- Validates a candidate key BEFORE mutating Windows Credential Manager.
- Preserves the previous working keyring entry whenever validation or storage fails.
- Never rotates keys automatically or enables paid billing.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import math
import random
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger("JARVIS.GeminiCredentials")

_PLACEHOLDER_PREFIXES = ("your_", "replace_", "enter_", "paste_", "<", "xxx")
_EXHAUSTION_MARKERS = (
    "exceeded your current quota",
    "check your plan and billing",
    "plan and billing details",
    "billing",
    "dailylimitexceeded",
    "perday",
    "per_day",
    "per day",
    "limit: 0",
    '"limit": "0"',
    "quota_limit_value\": \"0\"",
    "free_tier_requests",
    "free tier",
)
_TEMPORARY_MARKERS = (
    "per minute",
    "perminute",
    "per_minute",
    "rpm",
    "tpm",
    "requests per minute",
    "tokens per minute",
    "try again in",
    "too many requests",
    "rate limit exceeded",
)
_SHORT_RETRY_CAP_S = 8.0


@dataclass(frozen=True)
class RateLimitInfo:
    """Structured, secret-free diagnosis of an HTTP 429 / quota failure."""

    is_429: bool
    kind: str  # "none" | "temporary_rate_limit" | "quota_exhausted"
    retry_after_seconds: Optional[float]
    retryable: bool
    reason: str
    suggested_action: str


def redact_key_text(text: Any, key: str = "") -> str:
    """Redact API keys and tokens from arbitrary error/diagnostic text."""
    if not text:
        return ""
    s = str(text)
    if key and len(key) >= 4:
        s = s.replace(key, "[REDACTED_KEY]")
        if len(key) >= 8:
            s = s.replace(key[:6], "[REDACTED_KEY]")
            s = s.replace(key[-6:], "[REDACTED_KEY]")
    try:
        from core.runtime_supervisor import redact_secrets

        s = redact_secrets(s)
    except Exception:
        pass
    s = re.sub(r"(AQ\.[0-9A-Za-z_\-\.]{16,})", "[REDACTED_GEMINI_KEY]", s)
    s = re.sub(r"(AIza[0-9A-Za-z_\-]{20,})", "[REDACTED_GOOGLE_KEY]", s)
    s = re.sub(r"([?&](?:key|api_key)=)[^&\s\"']+", r"\1[REDACTED_KEY]", s, flags=re.IGNORECASE)
    return s


def _key_fingerprint(value: str) -> str:
    """One-way truncated hash used strictly for equality checks without leaking key chars."""
    clean = (value or "").strip()
    if not clean:
        return ""
    return hashlib.sha256(clean.encode("utf-8")).hexdigest()[:10]


def _extract_retry_after_seconds(exc: Exception) -> Optional[float]:
    """Extract Retry-After header or google.rpc.RetryInfo delay (in seconds) if present."""
    candidates: list[float] = []

    resp = getattr(exc, "response", None)
    if resp is not None:
        headers = getattr(resp, "headers", None) or {}
        raw_header = headers.get("Retry-After") or headers.get("retry-after") or ""
        if raw_header:
            try:
                candidates.append(float(raw_header))
            except (ValueError, TypeError):
                try:
                    dt = parsedate_to_datetime(str(raw_header))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    candidates.append((dt - datetime.now(timezone.utc)).total_seconds())
                except (ValueError, TypeError, OverflowError):
                    pass
        try:
            body = resp.json()
        except Exception:
            body = None
        if isinstance(body, dict):
            err_obj = body.get("error") if isinstance(body.get("error"), dict) else body
            for item in err_obj.get("details") or []:
                if isinstance(item, dict) and str(item.get("@type", "")).endswith("/google.rpc.RetryInfo"):
                    try:
                        candidates.append(float(str(item.get("retryDelay", "")).removesuffix("s")))
                    except (ValueError, TypeError):
                        pass

    det = getattr(exc, "details", None)
    if isinstance(det, dict):
        err_obj = det.get("error") if isinstance(det.get("error"), dict) else det
        for item in err_obj.get("details") or []:
            if isinstance(item, dict) and str(item.get("@type", "")).endswith("/google.rpc.RetryInfo"):
                try:
                    candidates.append(float(str(item.get("retryDelay", "")).removesuffix("s")))
                except (ValueError, TypeError):
                    pass

    raw_msg = str(getattr(exc, "message", "") or exc)
    match = re.search(r"retry in\s+((?:\d+(?:\.\d+)?\s*[hms]\s*)+)", raw_msg[:2048], re.IGNORECASE)
    if match:
        total = sum(
            float(val) * {"h": 3600.0, "m": 60.0, "s": 1.0}[unit.lower()]
            for val, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([hms])", match.group(1), re.IGNORECASE)
        )
        candidates.append(total)

    valid = [c for c in candidates if math.isfinite(c) and c > 0]
    if not valid:
        return None
    return min(86400.0, max(valid))


def classify_rate_limit(exc: Exception) -> RateLimitInfo:
    """Distinguish project-level quota exhaustion from temporary HTTP 429 rate limits."""
    for child in getattr(exc, "exceptions", ()):
        info = classify_rate_limit(child)
        if info.is_429:
            return info

    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    resp = getattr(exc, "response", None)
    if code is None and resp is not None:
        code = getattr(resp, "status_code", None)

    parts = [str(getattr(exc, "message", "") or ""), str(exc)]
    det = getattr(exc, "details", None)
    if det is not None:
        try:
            parts.append(json.dumps(det) if not isinstance(det, str) else det)
        except Exception:
            parts.append(str(det))
    combined = " ".join(parts).lower()
    status_str = str(getattr(exc, "status", "") or "").upper()

    is_429 = (
        code == 429
        or status_str == "RESOURCE_EXHAUSTED"
        or "resource_exhausted" in combined
        or "ratelimitexceeded" in combined
        or "dailylimitexceeded" in combined
        or "429" in combined
        and ("quota" in combined or "rate" in combined or "limit" in combined)
    )
    if not is_429:
        return RateLimitInfo(
            is_429=False,
            kind="none",
            retry_after_seconds=None,
            retryable=False,
            reason="",
            suggested_action="",
        )

    retry_after = _extract_retry_after_seconds(exc)
    has_exhaustion = any(marker in combined for marker in _EXHAUSTION_MARKERS)
    has_temp = any(marker in combined for marker in _TEMPORARY_MARKERS)

    if has_exhaustion and not (retry_after is not None and retry_after <= 120.0 and not ("limit: 0" in combined or "billing" in combined)):
        return RateLimitInfo(
            is_429=True,
            kind="quota_exhausted",
            retry_after_seconds=retry_after,
            retryable=False,
            reason="Project-level quota exhausted or unavailable on current plan (no retry hint).",
            suggested_action=(
                "Check quota/plan in Google AI Studio (https://aistudio.google.com/rate-limit). "
                "Do not retry rapidly; JARVIS will not auto-rotate keys or enable billing."
            ),
        )

    if has_temp or (retry_after is not None and retry_after <= 120.0):
        retryable = retry_after is None or retry_after <= _SHORT_RETRY_CAP_S
        return RateLimitInfo(
            is_429=True,
            kind="temporary_rate_limit",
            retry_after_seconds=retry_after,
            retryable=retryable,
            reason=(
                f"Temporary rate limit (Retry-After ~{retry_after:.1f}s)."
                if retry_after is not None
                else "Temporary per-minute rate limit."
            ),
            suggested_action="Wait briefly and retry with bounded exponential backoff.",
        )

    if "quota" in combined and retry_after is None:
        return RateLimitInfo(
            is_429=True,
            kind="quota_exhausted",
            retry_after_seconds=None,
            retryable=False,
            reason="Quota exhausted without a temporary retry hint.",
            suggested_action="Check usage and limits in Google AI Studio.",
        )

    return RateLimitInfo(
        is_429=True,
        kind="temporary_rate_limit",
        retry_after_seconds=retry_after,
        retryable=True,
        reason="HTTP 429 rate limited.",
        suggested_action="Back off briefly before retrying.",
    )


def run_with_bounded_retry(
    fn: Callable[[], Any],
    *,
    max_retries: int = 2,
    base_delay: float = 0.5,
    max_delay: float = 4.0,
    sleep_fn: Callable[[float], None] = time.sleep,
    is_cancelled: Optional[Callable[[], bool]] = None,
) -> Any:
    """Execute a Gemini call with bounded jittered retries ONLY for retryable transient errors.

    Fails fast (0 retries) on project-level quota exhaustion, invalid credentials,
    permission errors, and missing models.
    """
    from core.ai_multitier_engine import provider_failure_detail

    attempts = max(1, int(max_retries) + 1)
    for attempt in range(attempts):
        if is_cancelled and is_cancelled():
            raise RuntimeError("EXECUTION_CANCELLED")
        try:
            return fn()
        except Exception as exc:
            is_last = attempt >= attempts - 1
            rl = classify_rate_limit(exc)
            if rl.is_429:
                if not rl.retryable or is_last:
                    raise
                hint = rl.retry_after_seconds if rl.retry_after_seconds is not None else base_delay * (2 ** attempt)
                delay = min(max_delay, max(0.25, hint)) * random.uniform(0.85, 1.15)
                if is_cancelled and is_cancelled():
                    raise
                sleep_fn(delay)
                continue

            category, detail = provider_failure_detail(exc)
            retryable_transient = (
                category == "NETWORK" and detail != "DNS_RESOLUTION_FAILED"
            )
            if not retryable_transient or is_last:
                raise
            delay = min(max_delay, base_delay * (2 ** attempt)) * random.uniform(0.8, 1.2)
            if is_cancelled and is_cancelled():
                raise
            sleep_fn(delay)


def check_key_format(api_key: str) -> Optional[str]:
    """Validate basic key hygiene locally before making any network request."""
    if not isinstance(api_key, str):
        return "API key must be text."
    clean = api_key.strip()
    if not clean:
        return "API key is empty."
    if any(ch.isspace() for ch in clean):
        return "API key must not contain spaces or newlines."
    if clean.lower().startswith(_PLACEHOLDER_PREFIXES):
        return "Placeholder text is not a valid API key."
    if len(clean) < 20:
        return "API key looks too short."
    return None


def validate_gemini_api_key(
    api_key: str,
    *,
    model: Optional[str] = None,
    timeout_ms: int = 12000,
) -> Dict[str, Any]:
    """Validate a candidate Gemini API key with a minimal live text probe.

    Never stores or logs the candidate key.
    """
    clean = (api_key or "").strip()
    fmt_err = check_key_format(clean)
    if fmt_err:
        return {
            "ok": False,
            "category": "INVALID_FORMAT",
            "detail": "FORMAT_CHECK_FAILED",
            "model": model or "",
            "latency_ms": 0.0,
            "rate_limit_kind": "none",
            "message": fmt_err,
        }

    from config import get_model_name
    from core.ai_multitier_engine import provider_failure_detail

    target_model = (model or get_model_name()).strip()
    t0 = time.perf_counter()
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=clean, http_options=types.HttpOptions(timeout=timeout_ms))
        try:
            resp = client.models.generate_content(
                model=target_model,
                contents="Reply with exactly OK.",
                config=types.GenerateContentConfig(max_output_tokens=16, temperature=0.0),
            )
        finally:
            try:
                client.close()
            except Exception:
                pass
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        ok = bool(resp and getattr(resp, "text", None) and resp.text.strip())
        return {
            "ok": ok,
            "category": "OK" if ok else "EMPTY_RESPONSE",
            "detail": "VALIDATED" if ok else "EMPTY_TEXT",
            "model": target_model,
            "latency_ms": latency_ms,
            "rate_limit_kind": "none",
            "message": (
                f"Key validated with {target_model} ({latency_ms:.0f} ms)."
                if ok
                else "Gemini responded without text; existing key preserved."
            ),
        }
    except Exception as exc:
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        cat, sub = provider_failure_detail(exc)
        rl = classify_rate_limit(exc)
        safe_msg = redact_key_text(getattr(exc, "message", "") or str(exc), clean)[:260]
        if rl.is_429:
            msg = f"HTTP 429 ({rl.kind}): {rl.reason}"
        elif cat == "CREDENTIAL":
            msg = "Key rejected by Gemini (invalid or expired)."
        elif cat == "PERMISSION":
            msg = "Key lacks permission for the configured Gemini model."
        elif cat == "MODEL":
            msg = f"Configured model '{target_model}' not found for this key."
        else:
            msg = f"Validation failed ({cat}:{sub}): {safe_msg}"
        return {
            "ok": False,
            "category": cat,
            "detail": sub,
            "model": target_model,
            "latency_ms": latency_ms,
            "rate_limit_kind": rl.kind,
            "message": msg,
        }


def _reload_runtime_clients() -> None:
    """Refresh singleton AI and TTS engines so a newly saved key applies immediately."""
    try:
        from core import ai_multitier_engine as ame

        if ame._GLOBAL_AI_ENGINE is not None:
            ame._GLOBAL_AI_ENGINE.reload_credentials()
        else:
            ame._EXHAUSTED_GEMINI_MODELS.clear()
    except Exception as exc:
        logger.debug("AI engine reload skipped: %s", type(exc).__name__)
    try:
        from core import tts_engine as te

        eng = getattr(te, "_GLOBAL_TTS_ENGINE", None)
        if eng is not None and hasattr(eng, "reset_credentials"):
            eng.reset_credentials()
    except Exception as exc:
        logger.debug("TTS engine credential reset skipped: %s", type(exc).__name__)


def replace_gemini_api_key(
    new_key: str,
    *,
    validate: bool = True,
    validator: Optional[Callable[..., Dict[str, Any]]] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate and atomically replace GEMINI_API_KEY in Windows Credential Manager.

    If validation or keyring storage fails, the previous working keyring entry is preserved.
    Never writes plaintext keys to config/api_keys.json.
    """
    clean = (new_key or "").strip()
    fmt_err = check_key_format(clean)
    if fmt_err:
        return {
            "saved": False,
            "preserved_previous": True,
            "category": "INVALID_FORMAT",
            "message": fmt_err,
            "validation": None,
        }

    validation: Optional[Dict[str, Any]] = None
    if validate:
        check_fn = validator or validate_gemini_api_key
        validation = check_fn(clean, model=model)
        if not validation.get("ok"):
            return {
                "saved": False,
                "preserved_previous": True,
                "category": validation.get("category", "VALIDATION_FAILED"),
                "message": f"New key NOT saved — previous key preserved. {validation.get('message', '')}".strip(),
                "validation": validation,
            }

    try:
        import keyring
        from core.user_storage import vault_service

        svc = vault_service()
        keyring.set_password(svc, "GEMINI_API_KEY", clean)
        readback = keyring.get_password(svc, "GEMINI_API_KEY") or ""
        if _key_fingerprint(readback) != _key_fingerprint(clean):
            return {
                "saved": False,
                "preserved_previous": True,
                "category": "KEYRING_VERIFY_FAILED",
                "message": "Windows Credential Manager read-back did not match; please verify Credential Manager.",
                "validation": validation,
            }
    except Exception as exc:
        logger.warning("Keyring write failed: %s", type(exc).__name__)
        return {
            "saved": False,
            "preserved_previous": True,
            "category": "KEYRING_WRITE_FAILED",
            "message": f"Windows Credential Manager could not save the key ({type(exc).__name__}).",
            "validation": validation,
        }

    _reload_runtime_clients()
    return {
        "saved": True,
        "preserved_previous": False,
        "category": "OK",
        "message": "Gemini API key validated and saved securely in Windows Credential Manager. Active immediately.",
        "validation": validation,
    }


def credential_source_status() -> Dict[str, Any]:
    """Inspect configured Gemini credential sources using booleans and hashes only."""
    import os
    from core.user_storage import vault_service

    svc = vault_service()
    keyring_present = False
    keyring_fp = ""
    backend = "unavailable"
    try:
        import keyring

        backend = type(keyring.get_keyring()).__name__
        val = keyring.get_password(svc, "GEMINI_API_KEY") or ""
        keyring_present = bool(val.strip())
        keyring_fp = _key_fingerprint(val)
    except Exception:
        pass

    env_val = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    env_present = bool(env_val.strip())
    env_fp = _key_fingerprint(env_val)

    file_present = False
    file_fp = ""
    try:
        cfg_path = Path(__file__).resolve().parent.parent / "config" / "api_keys.json"
        if cfg_path.exists():
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            fv = str(data.get("gemini_api_key") or "").strip()
            if fv and not fv.lower().startswith(_PLACEHOLDER_PREFIXES):
                file_present = True
                file_fp = _key_fingerprint(fv)
    except Exception:
        pass

    return {
        "vault_service": svc,
        "keyring_backend": backend,
        "keyring_present": keyring_present,
        "env_present": env_present,
        "env_differs_from_keyring": bool(keyring_present and env_present and env_fp != keyring_fp),
        "plaintext_file_present": file_present,
        "plaintext_file_matches_keyring": bool(keyring_present and file_present and file_fp == keyring_fp),
        "active_source": (
            "keyring" if keyring_present else ("environment" if env_present else ("api_keys.json" if file_present else "none"))
        ),
    }


def run_gemini_capability_check(
    api_key: Optional[str] = None,
    *,
    timeout_ms: int = 15000,
) -> Dict[str, Any]:
    """Run safe live probes for all 6 Gemini capabilities with full secret redaction."""
    from config import get_api_key, get_model_name, get_runtime_config
    from core.ai_multitier_engine import provider_failure_detail

    key = (api_key if api_key is not None else get_api_key("gemini_api_key") or "").strip()
    if not key:
        return {"ok": False, "error": "GEMINI_KEY_MISSING", "capabilities": {}}

    model = get_model_name()
    rt = get_runtime_config()
    tts_model = rt.get("tts_model", "gemini-3.8-flash-lite-tts")
    voice_name = rt.get("voice_name", "Charon")

    from google import genai
    from google.genai import types
    from PIL import Image

    client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=timeout_ms))
    caps: Dict[str, Dict[str, Any]] = {}

    def _record_err(name: str, t0: float, exc: Exception) -> None:
        cat, sub = provider_failure_detail(exc)
        rl = classify_rate_limit(exc)
        caps[name] = {
            "status": rl.kind.upper() if rl.is_429 else "FAIL",
            "category": cat,
            "detail": sub,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            "retry_after_seconds": rl.retry_after_seconds,
            "message": rl.reason if rl.is_429 else redact_key_text(getattr(exc, "message", "") or str(exc), key)[:220],
        }

    try:
        # 1. Text generation
        t0 = time.perf_counter()
        try:
            r = client.models.generate_content(
                model=model,
                contents="Reply with exactly OK.",
                config=types.GenerateContentConfig(max_output_tokens=16, temperature=0.0),
            )
            caps["text"] = {
                "status": "PASS" if (r.text or "").strip() else "FAIL",
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                "model": model,
                "message": "Text generation OK",
            }
        except Exception as e:
            _record_err("text", t0, e)

        # 2. Streaming
        t0 = time.perf_counter()
        try:
            ttft = None
            chunks = []
            for ch in client.models.generate_content_stream(model=model, contents="Reply with OK."):
                if ttft is None:
                    ttft = round((time.perf_counter() - t0) * 1000.0, 1)
                if getattr(ch, "text", None):
                    chunks.append(ch.text)
            caps["streaming"] = {
                "status": "PASS" if "".join(chunks).strip() else "FAIL",
                "ttft_ms": ttft,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                "model": model,
                "message": f"Streaming OK (TTFT {ttft} ms)",
            }
        except Exception as e:
            _record_err("streaming", t0, e)

        # 3. Structured JSON
        t0 = time.perf_counter()
        try:
            r = client.models.generate_content(
                model=model,
                contents='Return JSON object with status="ok" and num=42.',
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            parsed = json.loads(r.text)
            ok = isinstance(parsed, dict) and parsed.get("num") == 42
            caps["structured_json"] = {
                "status": "PASS" if ok else "FAIL",
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                "model": model,
                "message": "Structured JSON OK" if ok else "Unexpected JSON payload",
            }
        except Exception as e:
            _record_err("structured_json", t0, e)

        # 4. Multimodal Vision
        t0 = time.perf_counter()
        try:
            buf = io.BytesIO()
            Image.new("RGB", (32, 32), (0, 80, 255)).save(buf, format="PNG")
            r = client.models.generate_content(
                model=model,
                contents=[
                    "What is the single dominant color name?",
                    types.Part.from_bytes(data=buf.getvalue(), mime_type="image/png"),
                ],
            )
            ok = "blue" in (r.text or "").lower()
            caps["multimodal_vision"] = {
                "status": "PASS" if ok else "FAIL",
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                "model": model,
                "message": "Vision OK (identified blue)" if ok else "Unexpected color reply",
            }
        except Exception as e:
            _record_err("multimodal_vision", t0, e)

        # 5. Charon TTS
        t0 = time.perf_counter()
        try:
            r = client.models.generate_content(
                model=tts_model,
                contents="Say OK.",
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)
                        )
                    ),
                ),
            )
            audio_len = 0
            for cand in getattr(r, "candidates", None) or []:
                for part in getattr(getattr(cand, "content", None), "parts", None) or []:
                    idat = getattr(part, "inline_data", None)
                    if idat and getattr(idat, "data", None):
                        audio_len = len(idat.data)
                        break
                if audio_len:
                    break
            caps["charon_tts"] = {
                "status": "PASS" if audio_len > 0 else "FAIL",
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                "model": tts_model,
                "bytes": audio_len,
                "message": f"{voice_name} TTS OK ({audio_len} bytes)" if audio_len else "No audio returned",
            }
        except Exception as e:
            _record_err("charon_tts", t0, e)

        # 6. Google Search Grounding
        t0 = time.perf_counter()
        try:
            r = client.models.generate_content(
                model=model,
                contents="Who is the current CEO of Google?",
                config=types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())]),
            )
            has_chunks = False
            for cand in getattr(r, "candidates", None) or []:
                gm = getattr(cand, "grounding_metadata", None)
                if getattr(gm, "grounding_chunks", None):
                    has_chunks = True
                    break
            caps["search_grounding"] = {
                "status": "PASS" if (r.text or "").strip() and has_chunks else "UNGROUNDED",
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                "model": model,
                "has_sources": has_chunks,
                "message": "Search grounding OK" if has_chunks else "Response returned without grounding sources",
            }
        except Exception as e:
            _record_err("search_grounding", t0, e)
    finally:
        try:
            client.close()
        except Exception:
            pass

    return {
        "ok": all(v.get("status") == "PASS" for v in caps.values()),
        "passed": sum(1 for v in caps.values() if v.get("status") == "PASS"),
        "total": len(caps),
        "capabilities": caps,
    }
