# core/ai_multitier_engine.py
# Universal Multi-Tier AI Brain for J.A.R.V.I.S
# Tier 1: Local Ollama (fotiecodes/jarvis:latest) — Primary brain for conversations, Hinglish, intent, memory
# Tier 2: Cloud Gemini (gemini-3.6-flash) — Resilient fallback when local model is offline/times out
# Tier 3: OpenRouter — Optional tertiary fallback
# Strict Privacy Guard: Never silently sends camera frames, private files, or credentials to cloud providers.

import os
import sys
import json
import time
import logging
import threading
from core.conversation_style import get_conversation_style
from core.user_storage import profile_root, DEFAULT_PROFILE
from pathlib import Path
from typing import Dict, Any, Optional, List

logger = logging.getLogger("JARVIS.AIBrain")

_GLOBAL_AI_ENGINE: Optional['MultiTierAIEngine'] = None
_AI_ENGINE_LOCK = threading.Lock()
_EXHAUSTED_GEMINI_MODELS: Dict[str, float] = {}


def provider_failure_detail(exc) -> tuple:
    """Returns (canonical_category, specific_reason) without exposing sensitive error payloads."""
    for child in getattr(exc, "exceptions", ()):
        cat, sub = provider_failure_detail(child)
        if cat != "PROVIDER_ERROR":
            return cat, sub
    detail = str(exc).upper()
    tname = type(exc).__name__
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    resp = getattr(exc, "response", None)
    if code is None and resp is not None:
        code = getattr(resp, "status_code", None)
    if code == 401 or "API_KEY_INVALID" in detail or "API KEY NOT VALID" in detail or "API KEY EXPIRED" in detail:
        return "CREDENTIAL", "INVALID_OR_EXPIRED_KEY"
    if code == 429 or "RESOURCE_EXHAUSTED" in detail or "RATELIMITEXCEEDED" in detail or "DAILYLIMITEXCEEDED" in detail:
        try:
            from core.gemini_credentials import classify_rate_limit
            rl = classify_rate_limit(exc)
            if rl.kind == "quota_exhausted":
                return "QUOTA", "QUOTA_EXHAUSTED_429"
        except Exception:
            pass
        return "QUOTA", "RATE_LIMITED_429"
    if code == 403:
        if "RATE" in detail or "QUOTA" in detail:
            return "QUOTA", "RATE_LIMITED_403"
        return "PERMISSION", "PERMISSION_DENIED_403"
    if code == 404:
        return "MODEL", "MODEL_NOT_FOUND_404"
    if (
        code in (408, 504)
        or "DEADLINE_EXCEEDED" in detail
        or "TIMED OUT" in detail
        or isinstance(exc, TimeoutError)
        or tname in {"TimeoutException", "ReadTimeout", "ConnectTimeout", "WriteTimeout", "PoolTimeout"}
    ):
        return "TIMEOUT", tname.upper() or "TIMEOUT"
    if "NO SUCH HOST" in detail or "GETADDRINFO" in detail or "NAMERESOLUTIONERROR" in detail or tname == "gaierror":
        return "NETWORK", "DNS_RESOLUTION_FAILED"
    if "CONNECTION RESET" in detail or isinstance(exc, ConnectionResetError) or "REMOTEPROTOCOLERROR" in detail:
        return "NETWORK", "CONNECTION_RESET"
    if isinstance(exc, OSError) or tname in {"ConnectError", "NetworkError", "ConnectionError", "SSLError"}:
        return "NETWORK", tname.upper() or "NETWORK_ERROR"
    return "PROVIDER_ERROR", tname.upper() or "PROVIDER_ERROR"


def provider_failure(exc):
    """Classify transport failures without forwarding provider error bodies."""
    return provider_failure_detail(exc)[0]


def get_ai_engine() -> 'MultiTierAIEngine':
    """Thread-safe accessor for the MultiTierAIEngine singleton."""
    global _GLOBAL_AI_ENGINE
    with _AI_ENGINE_LOCK:
        if _GLOBAL_AI_ENGINE is None or _GLOBAL_AI_ENGINE.profile != profile_root():
            _GLOBAL_AI_ENGINE = MultiTierAIEngine()
        return _GLOBAL_AI_ENGINE


class MultiTierAIEngine:
    """
    Universal Multi-Tier Intelligence Coordinator.
    Implements:
    - Tier 1: Local Ollama with configurable keep_alive and startup prewarming.
    - Tier 2: Google GenAI gemini-3.6-flash fallback.
    - Tier 3: OpenRouter fallback.
    - Charismatic Stark-inspired Hinglish & English personality.
    - Context injection (time, battery, memories, active window).
    - Privacy protection against sending private/sensitive files to cloud.
    """

    def __init__(self):
        self.base_dir = Path(__file__).resolve().parent.parent
        self.config_path = self.base_dir / "config" / "api_keys.json"
        self.profile = profile_root()
        from memory.memory_manager import active_memory_path
        self.memory_path = active_memory_path()

        self.gemini_api_key: Optional[str] = None
        self.openrouter_api_key: Optional[str] = None
        self.ollama_fast_model: Optional[str] = "gemma3:4b"
        self.ollama_model: Optional[str] = "llama3.1:8b"
        self.ollama_coding_model: Optional[str] = "qwen2.5:7b"
        self.cloud_model: str = "gemini-3.5-flash-lite"

        self._load_config()
        self._prewarmed = False
        self._warmed_models: set[str] = set()
        self._prewarm_lock = threading.Lock()
        self._warmup_state: str = "IDLE"
        self._warmup_model: Optional[str] = None
        self._warmup_listener = None

        # Conversational Sliding Window (Max 6 meaningful turns)
        self._history_lock = threading.Lock()
        self._conversation_history: List[Dict[str, Any]] = []
        self._max_history_turns = 6

    def set_warmup_listener(self, callback) -> None:
        self._warmup_listener = callback
        if callable(callback) and self._warmup_state != "IDLE":
            try:
                callback(self._warmup_state, self._warmup_model or "")
            except Exception:
                pass

    def get_warmup_state(self) -> Dict[str, Any]:
        return {"state": self._warmup_state, "model": self._warmup_model or ""}

    def _emit_warmup(self, state: str, model: str = "") -> None:
        self._warmup_state = state
        self._warmup_model = model or None
        cb = self._warmup_listener
        if callable(cb):
            try:
                cb(state, model)
            except Exception:
                pass

    def redact_sensitive_content(self, text: str) -> str:
        """Redacts API keys, tokens, passwords, and credentials from context and logs."""
        import re
        if not text or not isinstance(text, str):
            return ""
        redacted = re.sub(r'(sk-[a-zA-Z0-9_\-]{16,})', '[REDACTED_API_KEY]', text)
        redacted = re.sub(r'(AQ\.[a-zA-Z0-9_\-]{20,})', '[REDACTED_GEMINI_KEY]', redacted)
        redacted = re.sub(r'(AIzaSy[a-zA-Z0-9_\-]{30,})', '[REDACTED_GOOGLE_KEY]', redacted)
        redacted = re.sub(r'(Bearer\s+[a-zA-Z0-9_\-\.]{10,})', 'Bearer [REDACTED_TOKEN]', redacted, flags=re.IGNORECASE)
        redacted = re.sub(r'([a-zA-Z0-9_]*password\s*[:=]\s*)\S+', r'\1[REDACTED_PASSWORD]', redacted, flags=re.IGNORECASE)
        redacted = re.sub(r'([a-zA-Z0-9_]*token\s*[:=]\s*)\S+', r'\1[REDACTED_TOKEN]', redacted, flags=re.IGNORECASE)
        redacted = re.sub(r'([a-zA-Z0-9_]*secret\s*[:=]\s*)\S+', r'\1[REDACTED_SECRET]', redacted, flags=re.IGNORECASE)
        redacted = re.sub(r'([a-zA-Z0-9_]*api_key\s*[:=]\s*)\S+', r'\1[REDACTED_API_KEY]', redacted, flags=re.IGNORECASE)
        return redacted

    def add_turn(self, role: str, content: str):
        """Safely records a conversational turn into sliding window memory."""
        if not content or not isinstance(content, str) or not content.strip():
            return
        cleaned = self.redact_sensitive_content(content.strip())
        with self._history_lock:
            # Prevent duplicate insertion of the same message
            same_role_turns = [t for t in self._conversation_history if t.get("role") == role]
            if same_role_turns and same_role_turns[-1].get("content") == cleaned:
                same_role_turns[-1]["timestamp"] = time.time()
                return
            self._conversation_history.append({
                "role": role,
                "content": cleaned,
                "timestamp": time.time()
            })
            if len(self._conversation_history) > self._max_history_turns:
                self._conversation_history = self._conversation_history[-self._max_history_turns:]

    def clear_history(self):
        """Clears recent conversational turns."""
        with self._history_lock:
            self._conversation_history.clear()

    def get_history_formatted(self) -> str:
        """Returns formatted sliding-window dialogue turns."""
        with self._history_lock:
            if not self._conversation_history:
                return ""
            lines = []
            for turn in self._conversation_history:
                speaker = "User" if turn.get("role") == "user" else "JARVIS"
                lines.append(f"{speaker}: {turn.get('content')}")
            return "\n".join(lines)

    def reload_credentials(self) -> None:
        """Hot-reload API keys from secure storage and clear model cooldown caches."""
        self._load_config()
        _EXHAUSTED_GEMINI_MODELS.clear()
        self._router_retry_after = 0.0

    def _load_config(self):
        """Loads API keys and provider preferences."""
        from config import get_api_key, get_model_name, get_runtime_config
        self.gemini_api_key = get_api_key("gemini_api_key")
        self.openrouter_api_key = get_api_key("openrouter_api_key")
        self.cloud_model = get_model_name()
        self.openrouter_model = (os.environ.get("OPENROUTER_MODEL") or get_runtime_config().get("openrouter_model") or "openrouter/free").strip()
        self._router_retry_after = 0.0
        rt_cfg = get_runtime_config()
        self.llm_provider: str = str(rt_cfg.get("llm_provider", "gemini")).strip().lower() or "gemini"
        self.ollama_enabled: bool = bool(rt_cfg.get("ollama_enabled", False)) and self.llm_provider != "gemini"
        self.search_grounding_enabled: bool = bool(rt_cfg.get("search_grounding_enabled", True))
        self.prefer_cloud = bool(rt_cfg.get("prefer_cloud", self.llm_provider == "gemini"))
        if self.config_path.exists():
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                model_cfg = cfg.get("ollama_model")
                coding_cfg = cfg.get("ollama_coding_model")
                if isinstance(model_cfg, str) and model_cfg.strip():
                    self.ollama_model = model_cfg.strip()
                if isinstance(coding_cfg, str) and coding_cfg.strip():
                    self.ollama_coding_model = coding_cfg.strip()
            except Exception as e:
                logger.warning(f"[AIBrain] Failed to read api_keys.json: {e}")
        if not self.ollama_model:
            self.ollama_model = "llama3.1:8b"
        if not self.ollama_coding_model:
            self.ollama_coding_model = "qwen2.5:7b"

    def _select_local_decision(self, prompt: str = "", *, allow_substitution: bool = False, num_predict: int = 512) -> Dict[str, Any]:
        """Consult SmartModelRouter for Auto (gemma3:4b/llama3.1:8b/qwen2.5:7b) or user-pinned mode."""
        from core.ollama_provider import get_available_ollama_models
        from core.smart_model_router import get_smart_model_router
        installed = get_available_ollama_models()
        return get_smart_model_router().select_model(
            prompt,
            installed_models=installed,
            allow_substitution=allow_substitution,
            num_predict=num_predict,
        )

    def _selected_local_model(self, prompt: str = ""):
        """Select optimal installed model tag via SmartModelRouter while keeping string return contract."""
        dec = self._select_local_decision(prompt)
        if dec.get("model"):
            return dec["model"]
        if dec.get("error") == "PINNED_MODEL_UNAVAILABLE":
            return None
        return self.ollama_model or "llama3.1:8b"

    def prewarm_background(self):
        """Runs non-blocking readiness update. In Gemini sole-LLM mode, skips Ollama completely."""
        if self.llm_provider == "gemini" or not self.ollama_enabled:
            self._prewarmed = True
            if self.gemini_api_key:
                self._emit_warmup("READY", self.cloud_model)
                logger.info("[AIBrain] Gemini sole-LLM mode active ('%s'); Ollama prewarm skipped.", self.cloud_model)
            else:
                self._emit_warmup("UNAVAILABLE", self.cloud_model)
                logger.info("[AIBrain] Gemini sole-LLM mode active but API key missing; Ollama prewarm skipped.")
            return
        if self._prewarmed or not self._prewarm_lock.acquire(blocking=False):
            return
        t = threading.Thread(target=self._prewarm_worker, daemon=True, name="JARVIS_Ollama_Prewarm")
        t.start()

    def _prewarm_worker(self):
        """Pre-warm the single preferred primary model (llama3.1:8b in Auto, or pinned choice) respecting RAM pressure."""
        try:
            from core.ollama_provider import is_ollama_available, generate_ollama_response, get_available_ollama_models
            from core.smart_model_router import get_smart_model_router, read_system_memory_pressure, defer_background_load
            if not is_ollama_available():
                logger.info("[AIBrain] Ollama server offline during prewarm; skipping.")
                self._emit_warmup("OFFLINE", "")
                return
            mem = read_system_memory_pressure()
            if defer_background_load(mem):
                logger.info("Prewarm deferred: RAM usage %s%%, commit headroom %s bytes",
                            mem.get("ram_pct"), mem.get("commit_free_bytes"))
                self._emit_warmup("DEFERRED", "")
                return
            router = get_smart_model_router()
            installed = get_available_ollama_models()
            selected_model = router.get_preferred_prewarm_model(installed)
            if not selected_model:
                self._emit_warmup("UNAVAILABLE", "")
                return
            self._emit_warmup("WARMING", selected_model)
            logger.info(f"[AIBrain] 🚀 Pre-warming Tier 1 primary model '{selected_model}' into memory...")
            t0 = time.monotonic()
            res = generate_ollama_response(
                prompt="Ready?",
                system_prompt="Reply OK.",
                model=selected_model,
                num_predict=1,
                timeout=30.0,
                is_prewarm=True,
            )
            elapsed = round(time.monotonic() - t0, 1)
            if res.get("success"):
                self._prewarmed = True
                used = str(res.get("model_used") or selected_model or "")
                self._warmed_models.add(used)
                self._emit_warmup("READY", used)
                logger.info(f"[AIBrain] ✅ Tier 1 model '{used}' pre-warmed in {elapsed}s")
            else:
                self._emit_warmup("UNAVAILABLE", selected_model)
                logger.warning(f"[AIBrain] ⚠️ Pre-warm did not complete: {res.get('error')}")
        except Exception as ex:
            self._emit_warmup("UNAVAILABLE", "")
            logger.debug(f"[AIBrain] Pre-warm exception (non-fatal): {ex}")
        finally:
            self._prewarm_lock.release()

    def _build_contextual_prompt(self, user_prompt: str, *, include_history: bool = True) -> str:
        """Injects dynamic context (current time, memory facts, user preferences)."""
        now = time.strftime("%A, %d %B %Y, %I:%M %p")
        memory_snippets = []

        if self.memory_path.exists():
            try:
                with open(self.memory_path, "r", encoding="utf-8") as f:
                    mem = json.load(f)
                
                # Extract key user attributes
                identity = mem.get("identity", {})
                prefs = mem.get("preferences", {})
                projects = mem.get("projects", {})
                
                if "language" in prefs:
                    memory_snippets.append(f"Preferred Language: {prefs['language'].get('value')}")
                if "college_plan" in projects:
                    memory_snippets.append(f"College: {projects['college_plan'].get('value')}")
            except Exception:
                pass

        mem_text = " | ".join(memory_snippets) if memory_snippets else "None"
        history_str = self.get_history_formatted() if include_history else ""
        history_block = f"\nRecent Dialogue History:\n{history_str}\n" if history_str else ""

        from core.user_storage import get_user_display_name
        u_name = get_user_display_name()
        system_instructions = (
            f"You are JARVIS, {u_name}'s practical personal laptop assistant.\n"
            f"Current Time: {now}\n"
            f"User Context: {mem_text}\n"
            f"{history_block}"
            "Personality Guidelines:\n"
            "- Be calm, direct, natural and helpful. No movie roleplay, invented protocols, theatrical jokes or repeated introductions.\n"
            "- ALWAYS reply in the same language/register the user used: natural English for English prompts, Hindi for Devanagari Hindi prompts, and everyday Hinglish (Hindi in Latin script) for Hinglish prompts.\n"
            "- Never bring up coffee, lectures, college or old personal facts unless they answer the current request.\n"
            "- Never invent missing phone numbers, contacts, background tasks or unavailable tools. Only state runtime/task status you actually know from the verified prompt context.\n"
            "- Installed Capabilities: This desktop JARVIS application HAS 31 registered local tools for Windows app/window control, Notepad writing, file management, Chrome tabs/web search, reminders, WhatsApp Desktop, and SNU college intelligence, powered by Google Gemini API (" + self.cloud_model + ") plus local Silero VAD, Faster-Whisper STT, PaddleOCR-ONNX, and Playwright MCP executed via JARVIS's verified command pipeline. Never falsely claim to be a text-only AI with no access to apps or laptop controls. Only distinguish confirmation-gated or unsupported actions truthfully.\n"
            "- Conversation vs Action Reporting: During this text turn, never claim you ALREADY opened/closed an app, changed settings, created a reminder, or wrote to Notepad unless verified execution output for this turn says so.\n"
            "- Use familiar, natural address such as an occasional 'Boss' or 'bhai'; do not overuse titles.\n"
            "- Keep ordinary conversation crisp (1-3 sentences); provide clear, complete explanations and code/writing drafts when asked.\n"
            "- Explicit current user instructions MUST always override remembered context.\n"
            "- Never say robotic phrases like 'As an AI model' or technical errors like 'Requested action not verified' unless an actual requested desktop action failed."
        )
        from agent.emotional_context import get_emotional_context
        emotional = get_emotional_context()
        emotional.detect_state(user_prompt)
        from agent.daily_planner import get_daily_planner
        return system_instructions + '\n' + get_conversation_style(user_text=user_prompt) + '\n' + emotional.get_response_modifier() + '\n' + get_daily_planner().prompt_context()

    def _contains_sensitive_content(self, text: str) -> bool:
        """Checks if text contains private credentials or local security data."""
        lower = text.lower()
        triggers = ["password", "private key", "auth_token", "api_key", "secret_key", "credentials", "credit card"]
        return any(t in lower for t in triggers)

    def generate_response(
        self,
        prompt: str,
        system_override: Optional[str] = None,
        prefer_cloud: Optional[bool] = None,
        allow_sensitive_cloud: bool = False,
        _local_fallback: bool = False,
        response_tokens: int = 896,
        record_history: bool = True,
        include_history: bool = True,
        temperature: float = 0.7
    ) -> Dict[str, Any]:
        """
        Executes multi-tier AI inference:
        Tier 1: Local Ollama (unless prefer_cloud is True or Ollama fails)
        Tier 2: Cloud Gemini (gemini-3.6-flash)
        Tier 3: OpenRouter Fallback
        """
        # Record user turn in conversational memory
        if record_history and not _local_fallback:
            self.add_turn("user", prompt)

        system_prompt = system_override or self._build_contextual_prompt(prompt, include_history=include_history)
        is_sensitive = self._contains_sensitive_content(prompt)
        import core.ai_policy as ai_policy
        if prefer_cloud is None:
            prefer_cloud = self.prefer_cloud
        prefer_cloud = bool(prefer_cloud and ai_policy.is_cloud_ai_allowed()
                            and (self.gemini_api_key or self.openrouter_api_key)
                            and (not is_sensitive or allow_sensitive_cloud))

        # -------------------------------------------------------------
        # TIER 1: Legacy Local Ollama (ONLY when explicitly enabled; disabled in Gemini sole-LLM mode)
        # -------------------------------------------------------------
        if not prefer_cloud and self.ollama_enabled and self.llm_provider != "gemini":
            from core.ollama_provider import OLLAMA_INCOMPLETE, is_ollama_available, generate_ollama_response
            if is_ollama_available():
                try:
                    decision = self._select_local_decision(prompt, num_predict=response_tokens)
                    if decision.get("error") == "PINNED_MODEL_UNAVAILABLE":
                        return {
                            "success": False,
                            "tier": "PINNED_MODEL_UNAVAILABLE",
                            "model": decision.get("canonical"),
                            "routing_reason": decision.get("routing_reason"),
                            "suggested_substitute": decision.get("suggested_substitute"),
                            "text": decision.get("message") or "Pinned model unavailable.",
                            "error": "PINNED_MODEL_UNAVAILABLE",
                        }
                    target_local = decision.get("model") or self._selected_local_model(prompt)
                    is_model_warm = bool(target_local and (target_local in self._warmed_models or not decision.get("will_switch")))
                    logger.info(
                        f"[AIBrain] [Tier 1: Ollama] Invoking '{target_local or self.ollama_model}' "
                        f"(mode={decision.get('mode')}, reason={decision.get('routing_reason')})..."
                    )
                    t0 = time.monotonic()
                    req_timeout = 60.0 if response_tokens > 512 else (18.0 if is_model_warm else 35.0)
                    res = generate_ollama_response(
                        prompt=prompt,
                        system_prompt=system_prompt,
                        model=target_local,
                        timeout=req_timeout,
                        num_predict=response_tokens,
                        temperature=temperature
                    )
                    if res.get("status") == OLLAMA_INCOMPLETE:
                        return {"success": False, "tier": "TIER_1_OLLAMA", "model": res["model_used"],
                                "text": f"{res['error']}\n\n{res['text']}", "error": OLLAMA_INCOMPLETE}
                    if res.get("success") and res.get("text", "").strip():
                        self._prewarmed = True
                        used_model = str(res.get("model_used") or target_local or self.ollama_model)
                        self._warmed_models.add(used_model)
                        duration_ms = int((time.monotonic() - t0) * 1000)
                        reply = res["text"].strip()
                        if record_history: self.add_turn("assistant", reply)
                        logger.info(f"[AIBrain] [Tier 1: Ollama] '{used_model}' responded in {duration_ms}ms")
                        try:
                            from core.runtime_supervisor import get_runtime_supervisor
                            get_runtime_supervisor().record_success("OLLAMA", provider=f"Tier 1: {used_model}", latency_ms=duration_ms)
                        except Exception:
                            pass
                        return {
                            "success": True,
                            "tier": "TIER_1_OLLAMA",
                            "model": used_model,
                            "routing_mode": decision.get("mode"),
                            "routing_reason": decision.get("routing_reason"),
                            "load_ms": res.get("load_ms"),
                            "tok_per_sec": res.get("tok_per_sec"),
                            "text": reply,
                            "duration_ms": duration_ms
                        }
                    else:
                        err_msg = str(res.get('error', 'empty_response'))
                        logger.warning(f"[AIBrain] [Tier 1: Ollama] Failed or empty: {err_msg}. Falling back to Tier 2...")
                        if decision.get("pinned") and not ai_policy.is_cloud_ai_allowed():
                            return {
                                "success": False,
                                "tier": "PINNED_MODEL_UNAVAILABLE",
                                "model": target_local,
                                "text": (
                                    f"Pinned model '{target_local}' temporarily unavailable ({err_msg}). "
                                    "Authorization required before substituting another model."
                                ),
                                "error": "PINNED_MODEL_UNAVAILABLE",
                            }
                        try:
                            from core.runtime_supervisor import get_runtime_supervisor
                            get_runtime_supervisor().record_failure("OLLAMA", offline=False, error_msg=err_msg, category="OLLAMA_DEGRADED")
                        except Exception:
                            pass
                except Exception as oe:
                    logger.warning(f"[AIBrain] [Tier 1: Ollama] Exception: {oe}. Falling back to Tier 2...")
                    try:
                        from core.runtime_supervisor import get_runtime_supervisor
                        get_runtime_supervisor().record_failure("OLLAMA", offline=True, error_msg=str(oe), category="OLLAMA_EXCEPTION")
                    except Exception:
                        pass
            else:
                logger.info("[AIBrain] [Tier 1: Ollama] Offline. Escalating to Tier 2 Cloud Fallback...")
                try:
                    from core.runtime_supervisor import get_runtime_supervisor
                    get_runtime_supervisor().record_failure("OLLAMA", offline=True, error_msg="Ollama server unreachable", category="OLLAMA_OFFLINE")
                except Exception:
                    pass

        # Guard: Check sensitive content before sending to cloud
        if is_sensitive and not allow_sensitive_cloud:
            return {
                "success": False,
                "tier": "PRIVACY_GUARD",
                "text": "Boss, this query contains sensitive credentials or private tokens. I cannot upload this to cloud AI without your confirmation.",
                "error": "SENSITIVE_CONTENT_CLOUD_BLOCKED"
            }

        # -------------------------------------------------------------
        # TIER 2 & 3: Cloud Fallbacks (Guarded by AI Policy Gate)
        # -------------------------------------------------------------
        if _local_fallback:
            return {"success": False, "tier": "FAILED_ALL_TIERS",
                    "text": "AI connection unavailable hai. Apps aur basic laptop commands phir bhi chala sakta hoon.",
                    "error": "ALL_AI_TIERS_UNAVAILABLE"}
        if not ai_policy.is_cloud_ai_allowed():
            try:
                ai_policy.assert_cloud_ai_allowed("Gemini Cloud Fallback")
            except ai_policy.CloudAIBlocked as cb:
                logger.info(f"[AIBrain] Cloud AI blocked by policy: {cb}")
                return {
                    "success": False,
                    "tier": "LOCAL_ZERO_CLOUD_GATE",
                    "text": "Sir, cloud AI is disabled by security policy (100% Local Mode). Local reasoning was unable to complete this query.",
                    "error": "CLOUD_AI_BLOCKED"
                }

        # TIER 2: Cloud Gemini
        if self.gemini_api_key:
            from google import genai
            from google.genai import types
            import random
            from core.execution_control import execution_cancelled

            gemini_candidates = [
                self.cloud_model,
            ]

            now_t = time.time()
            gemini_candidates.sort(key=lambda m: 1 if _EXHAUSTED_GEMINI_MODELS.get(m, 0) > now_t else 0)

            for model_name in gemini_candidates:
                if _EXHAUSTED_GEMINI_MODELS.get(model_name, 0) > time.time():
                    continue
                for attempt in range(2):
                    if execution_cancelled():
                        return {
                            "success": False,
                            "tier": "CANCELLED",
                            "text": "Cancelled.",
                            "error": "EXECUTION_CANCELLED",
                        }
                    try:
                        ai_policy.assert_cloud_ai_allowed("Gemini Conversation")
                        logger.info(f"[AIBrain] [Tier 2: Gemini] Querying '{model_name}' (attempt {attempt + 1})...")
                        t0 = time.monotonic()
                        client = genai.Client(api_key=self.gemini_api_key, http_options=types.HttpOptions(timeout=10000))

                        config = types.GenerateContentConfig(
                            temperature=temperature,
                            max_output_tokens=response_tokens,
                            system_instruction=system_prompt
                        )
                        response = client.models.generate_content(
                            model=model_name,
                            contents=prompt,
                            config=config
                        )

                        if response and getattr(response, "text", None) and response.text.strip():
                            reply = response.text.strip()
                            if record_history:
                                self.add_turn("assistant", reply)
                            duration_ms = int((time.monotonic() - t0) * 1000)
                            logger.info(f"[AIBrain] [Tier 2: Gemini] Generated response with '{model_name}' in {duration_ms}ms")
                            _EXHAUSTED_GEMINI_MODELS.pop(model_name, None)
                            try:
                                from core.runtime_supervisor import get_runtime_supervisor
                                get_runtime_supervisor().record_success("CLOUD_PROVIDER", provider=f"Tier 2: {model_name}", latency_ms=duration_ms)
                            except Exception:
                                pass
                            return {
                                "success": True,
                                "tier": "TIER_2_GEMINI",
                                "model": model_name,
                                "text": reply,
                                "duration_ms": duration_ms
                            }
                        try:
                            from core.runtime_supervisor import get_runtime_supervisor
                            get_runtime_supervisor().record_failure("CLOUD_PROVIDER", offline=False, error_msg="Gemini returned empty completion", category="GEMINI_EMPTY")
                        except Exception:
                            pass
                        break
                    except Exception as ge:
                        category, detail_cat = provider_failure_detail(ge)
                        from core.gemini_credentials import classify_rate_limit
                        rl = classify_rate_limit(ge)
                        if category == "QUOTA":
                            cooldown_s = 300.0 if rl.kind == "quota_exhausted" else min(120.0, max(15.0, rl.retry_after_seconds or 60.0))
                            _EXHAUSTED_GEMINI_MODELS[model_name] = time.time() + cooldown_s
                        elif category in {"TIMEOUT", "NETWORK", "CREDENTIAL", "PERMISSION", "MODEL"}:
                            _EXHAUSTED_GEMINI_MODELS[model_name] = time.time() + 30.0
                        logger.warning("[AIBrain] Gemini fallback: %s (%s)", category, detail_cat)
                        try:
                            from core.runtime_supervisor import get_runtime_supervisor
                            get_runtime_supervisor().record_failure(
                                "CLOUD_PROVIDER",
                                offline=(category == "NETWORK"),
                                error_msg=f"{category}:{detail_cat}",
                                category="GEMINI_FAILOVER",
                            )
                        except Exception:
                            pass
                        if (
                            attempt == 0
                            and not execution_cancelled()
                            and (
                                (category == "NETWORK" and detail_cat != "DNS_RESOLUTION_FAILED")
                                or (rl.is_429 and rl.retryable)
                            )
                        ):
                            delay = min(4.0, max(0.25, rl.retry_after_seconds or random.uniform(0.3, 0.6)))
                            time.sleep(delay)
                            continue
                        break

        # -------------------------------------------------------------
        # TIER 3: OpenRouter Fallback
        # -------------------------------------------------------------
        if self.openrouter_api_key and time.monotonic() >= self._router_retry_after:
            try:
                ai_policy.assert_cloud_ai_allowed("OpenRouter Conversation")
                logger.info("[AIBrain] [Tier 3: OpenRouter] Querying fallback provider...")
                import urllib.request
                t0 = time.time()
                payload = {
                    "model": self.openrouter_model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": prompt}
                    ],
                    "max_tokens": response_tokens,
                    "temperature": temperature
                }
                req = urllib.request.Request(
                    "https://openrouter.ai/api/v1/chat/completions",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={
                        "Authorization": f"Bearer {self.openrouter_api_key}",
                        "Content-Type": "application/json",
                        "HTTP-Referer": "https://github.com/jarvis",
                        "X-Title": "JARVIS Personal Assistant"
                    },
                    method="POST"
                )
                with urllib.request.urlopen(req, timeout=20.0) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    choices = data.get("choices", [])
                    if choices:
                        reply = choices[0].get("message", {}).get("content", "").strip()
                        if not reply:
                            raise ValueError("Empty OpenRouter completion")
                        if record_history: self.add_turn("assistant", reply)
                        duration_ms = int((time.time() - t0) * 1000)
                        logger.info(f"[AIBrain] [Tier 3: OpenRouter] Generated response in {duration_ms}ms")
                        return {
                            "success": True,
                            "tier": "TIER_3_OPENROUTER",
                            "model": data.get("model") or self.openrouter_model,
                            "text": reply,
                            "duration_ms": duration_ms
                        }
            except Exception as ore:
                category = provider_failure(ore)
                self._router_retry_after = time.monotonic() + (60 if category in {"MODEL", "CREDENTIAL", "QUOTA", "PERMISSION"} else 10)
                logger.warning("[AIBrain] OpenRouter fallback: %s", category)



        # Cloud-first mode still has a bounded local fallback; never recurse twice.
        if prefer_cloud:
            return self.generate_response(prompt, system_override=system_prompt,
                                          prefer_cloud=False, _local_fallback=True,
                                           response_tokens=response_tokens, record_history=record_history,
                                           temperature=temperature)
        # All tiers failed
        return {
            "success": False,
            "tier": "FAILED_ALL_TIERS",
            "text": (
                "Boss, Gemini AI abhi respond nahi kar raha hai. Network/API key check kar lijiye — "
                "apps aur basic laptop commands phir bhi offline chalenge."
                if self.llm_provider == "gemini"
                else "Boss, mere AI systems respond nahi kar rahe hain. AI provider status check kar lijiye."
            ),
            "error": "ALL_AI_TIERS_UNAVAILABLE"
        }

    def generate_response_stream(
        self,
        prompt: str,
        *,
        on_chunk=None,
        system_override: Optional[str] = None,
        temperature: float = 0.7,
        response_tokens: int = 896,
        record_history: bool = True,
        timeout_ms: int = 20000,
    ) -> Dict[str, Any]:
        """Stream Gemini response tokens with cancellation support and honest error states."""
        import core.ai_policy as ai_policy
        from core.execution_control import execution_cancelled

        if self._contains_sensitive_content(prompt):
            return {"success": False, "error": "SENSITIVE_CONTENT_CLOUD_BLOCKED", "text": ""}
        if not ai_policy.is_cloud_ai_allowed():
            return {"success": False, "error": "CLOUD_AI_BLOCKED", "text": ""}
        if not self.gemini_api_key:
            return {"success": False, "error": "GEMINI_KEY_MISSING", "text": ""}
        if record_history:
            self.add_turn("user", prompt)

        system_prompt = system_override or self._build_contextual_prompt(prompt)
        parts: List[str] = []
        t0 = time.monotonic()
        ttft_ms: Optional[float] = None
        try:
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=self.gemini_api_key, http_options=types.HttpOptions(timeout=timeout_ms))
            cfg = types.GenerateContentConfig(
                temperature=temperature,
                max_output_tokens=response_tokens,
                system_instruction=system_prompt,
            )
            from core.gemini_credentials import run_with_bounded_retry

            def _open_stream():
                return client.models.generate_content_stream(
                    model=self.cloud_model,
                    contents=prompt,
                    config=cfg,
                )

            stream_iter = run_with_bounded_retry(
                _open_stream,
                max_retries=2,
                base_delay=0.5,
                max_delay=4.0,
                is_cancelled=execution_cancelled,
            )
            for chunk in stream_iter:
                if execution_cancelled():
                    return {
                        "success": False,
                        "error": "EXECUTION_CANCELLED",
                        "text": "".join(parts).strip(),
                        "ttft_ms": ttft_ms,
                    }
                txt = getattr(chunk, "text", None) or ""
                if txt:
                    if ttft_ms is None:
                        ttft_ms = round((time.monotonic() - t0) * 1000.0, 1)
                    parts.append(txt)
                    if callable(on_chunk):
                        try:
                            on_chunk(txt)
                        except Exception:
                            pass
            full_text = "".join(parts).strip()
            if record_history and full_text:
                self.add_turn("assistant", full_text)
            return {
                "success": bool(full_text),
                "tier": "TIER_2_GEMINI_STREAM",
                "model": self.cloud_model,
                "text": full_text,
                "ttft_ms": ttft_ms,
                "duration_ms": round((time.monotonic() - t0) * 1000.0, 1),
            }
        except Exception as exc:
            cat, sub = provider_failure_detail(exc)
            return {
                "success": False,
                "error": cat,
                "detail": sub,
                "model": self.cloud_model,
                "text": "".join(parts).strip(),
                "ttft_ms": ttft_ms,
            }

    def generate_structured_response(
        self,
        prompt: str,
        *,
        response_schema: Optional[Dict[str, Any]] = None,
        system_instruction: Optional[str] = None,
        temperature: float = 0.2,
        max_output_tokens: int = 1024,
        timeout_ms: int = 15000,
    ) -> Dict[str, Any]:
        """Structured JSON generation using google-genai (Gemini sole-LLM mode)."""
        import core.ai_policy as ai_policy
        if self._contains_sensitive_content(prompt):
            return {"success": False, "error": "SENSITIVE_CONTENT_CLOUD_BLOCKED", "data": None}
        if not ai_policy.is_cloud_ai_allowed():
            return {"success": False, "error": "CLOUD_AI_BLOCKED", "data": None}
        if not self.gemini_api_key:
            return {"success": False, "error": "GEMINI_KEY_MISSING", "data": None}
        try:
            from google import genai
            from google.genai import types
            t0 = time.monotonic()
            client = genai.Client(api_key=self.gemini_api_key, http_options=types.HttpOptions(timeout=timeout_ms))
            cfg_kw: Dict[str, Any] = {
                "temperature": temperature,
                "max_output_tokens": max_output_tokens,
                "response_mime_type": "application/json",
            }
            if response_schema:
                cfg_kw["response_schema"] = response_schema
            if system_instruction:
                cfg_kw["system_instruction"] = system_instruction
            from core.gemini_credentials import run_with_bounded_retry
            resp = run_with_bounded_retry(
                lambda: client.models.generate_content(
                    model=self.cloud_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(**cfg_kw),
                ),
                max_retries=2,
                base_delay=0.5,
                max_delay=4.0,
            )
            raw = (getattr(resp, "text", None) or "").strip()
            data = json.loads(raw) if raw else None
            return {
                "success": data is not None,
                "model": self.cloud_model,
                "data": data,
                "raw_text": raw,
                "duration_ms": int((time.monotonic() - t0) * 1000),
            }
        except Exception as exc:
            cat, sub = provider_failure_detail(exc)
            return {"success": False, "error": cat, "detail": sub, "model": self.cloud_model, "data": None}

    def generate_grounded_response(
        self,
        prompt: str,
        *,
        system_instruction: Optional[str] = None,
        timeout_ms: int = 15000,
    ) -> Dict[str, Any]:
        """Google Search-grounded Gemini response. Cleanly reports 429 grounding quota limits."""
        import core.ai_policy as ai_policy
        if not self.search_grounding_enabled:
            return {"success": False, "error": "GROUNDING_DISABLED", "sources": [], "text": ""}
        if self._contains_sensitive_content(prompt):
            return {"success": False, "error": "SENSITIVE_CONTENT_CLOUD_BLOCKED", "sources": [], "text": ""}
        if not ai_policy.is_cloud_ai_allowed():
            return {"success": False, "error": "CLOUD_AI_BLOCKED", "sources": [], "text": ""}
        if not self.gemini_api_key:
            return {"success": False, "error": "GEMINI_KEY_MISSING", "sources": [], "text": ""}
        try:
            from google import genai
            from google.genai import types
            t0 = time.monotonic()
            client = genai.Client(api_key=self.gemini_api_key, http_options=types.HttpOptions(timeout=timeout_ms))
            cfg_kw: Dict[str, Any] = {
                "tools": [types.Tool(google_search=types.GoogleSearch())],
                "temperature": 0.3,
            }
            if system_instruction:
                cfg_kw["system_instruction"] = system_instruction
            from core.gemini_credentials import classify_rate_limit, run_with_bounded_retry
            resp = run_with_bounded_retry(
                lambda: client.models.generate_content(
                    model=self.cloud_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(**cfg_kw),
                ),
                max_retries=1,
                base_delay=0.6,
                max_delay=3.0,
            )
            sources: List[Dict[str, str]] = []
            for cand in (getattr(resp, "candidates", None) or []):
                gm = getattr(cand, "grounding_metadata", None)
                for chunk in (getattr(gm, "grounding_chunks", None) or []):
                    web = getattr(chunk, "web", None)
                    if web and getattr(web, "uri", None):
                        sources.append({"title": str(getattr(web, "title", "") or ""), "url": str(web.uri)})
            return {
                "success": bool(getattr(resp, "text", None)),
                "model": self.cloud_model,
                "text": (getattr(resp, "text", None) or "").strip(),
                "sources": sources,
                "grounded": bool(sources),
                "duration_ms": int((time.monotonic() - t0) * 1000),
            }
        except Exception as exc:
            cat, sub = provider_failure_detail(exc)
            from core.gemini_credentials import classify_rate_limit
            rl = classify_rate_limit(exc)
            err = "GROUNDING_QUOTA" if cat == "QUOTA" else cat
            if rl.is_429 and rl.kind == "quota_exhausted":
                msg = (
                    "Project-level Google Search grounding quota exhausted (HTTP 429 RESOURCE_EXHAUSTED, no retry hint). "
                    "Check plan/billing in Google AI Studio; no sources fabricated."
                )
            elif rl.is_429:
                msg = (
                    f"Google Search grounding temporarily rate limited (HTTP 429; {rl.reason}) — "
                    "please retry shortly; no sources fabricated."
                )
            else:
                msg = f"Search grounding unavailable ({err}:{sub}); no sources fabricated."
            return {
                "success": False,
                "error": err,
                "detail": sub,
                "rate_limit_kind": rl.kind,
                "retry_after_seconds": rl.retry_after_seconds,
                "model": self.cloud_model,
                "grounded": False,
                "sources": [],
                "text": "",
                "message": msg,
            }

    def recommend_tier(self, prompt: str, *, allow_cloud: Optional[bool] = None) -> Dict[str, Any]:
        """Selects optimal local/cloud tier via SmartModelRouter while preserving Charon voice settings."""
        from core.ollama_provider import is_coding_request
        from core.hermes_planner import requested_observations
        from core.language_policy import detect_turn_language
        from core.smart_model_router import get_smart_model_router

        dec = get_smart_model_router().select_model(prompt)
        coding = bool(is_coding_request(prompt))
        hermes_obs = requested_observations(prompt)
        lang = detect_turn_language(prompt).language
        preferred_local = dec.get("model") or ((self.ollama_coding_model or "qwen2.5:7b") if coding else (self.ollama_model or "llama3.1:8b"))
        return {
            "task_kind": "hermes_hardware" if hermes_obs else dec.get("task_kind", "coding" if coding else "general"),
            "recommended_local_model": preferred_local,
            "routing_mode": dec.get("mode", "auto"),
            "routing_reason": dec.get("routing_reason", "auto"),
            "hermes_observations": hermes_obs,
            "language": lang,
            "voice_backend_preserved": "Charon",
            "cloud_allowed": bool(self.prefer_cloud if allow_cloud is None else allow_cloud),
        }

    def get_routing_telemetry(self) -> Dict[str, Any]:
        """Returns non-invasive runtime routing status for Workspace / Diagnostics."""
        from core.anika_voice import active_voice
        import core.ai_policy as ai_policy
        from core.smart_model_router import get_smart_model_router
        router = get_smart_model_router()
        mode = "cloud_prefer" if self.prefer_cloud else ("hybrid" if ai_policy.is_cloud_ai_allowed() else "local_only")
        return {
            "llm_provider": self.llm_provider,
            "ollama_enabled": self.ollama_enabled,
            "ai_mode": mode,
            "model_mode": router.get_mode(),
            "cloud_policy": router.get_cloud_policy(),
            "fast_model": self.cloud_model if self.llm_provider == "gemini" else (self.ollama_fast_model or "gemma3:4b"),
            "general_model": self.cloud_model if self.llm_provider == "gemini" else (self.ollama_model or "llama3.1:8b"),
            "coding_model": self.cloud_model if self.llm_provider == "gemini" else (self.ollama_coding_model or "qwen2.5:7b"),
            "cloud_model": self.cloud_model or "gemini-3.5-flash-lite",
            "active_voice": active_voice(),
            "voice_name": "Charon",
            "router_snapshot": router.get_dashboard_snapshot(live_probe=False),
        }
