# core/runtime_supervisor.py
# Autonomous Runtime Supervisor & Self-Healing Telemetry Manager for J.A.R.V.I.S.

import sys
import os
import time
import random
import threading
import logging
from pathlib import Path
from typing import Dict, Any, Optional, Callable, List

import re

logger = logging.getLogger("JARVIS.RuntimeSupervisor")

# Bounded Exponential Backoff Parameters
MIN_BACKOFF_SECONDS = 5.0
MAX_BACKOFF_SECONDS = 60.0
BACKOFF_MULTIPLIER = 2.0


def redact_secrets(text: str) -> str:
    """Strictly redacts API keys, tokens, passwords, and sensitive credentials."""
    if not text or not isinstance(text, str):
        return ""
    redacted = re.sub(r'(sk-[a-zA-Z0-9_\-]{16,})', '[REDACTED_API_KEY]', text)
    redacted = re.sub(r'(AQ\.[a-zA-Z0-9_\-\.]{16,})', '[REDACTED_GEMINI_KEY]', redacted)
    redacted = re.sub(r'(AIza[a-zA-Z0-9_\-]{20,})', '[REDACTED_GOOGLE_KEY]', redacted)
    redacted = re.sub(r'([?&](?:key|api_key)=)[^&\s"\']+', r'\1[REDACTED_API_KEY]', redacted, flags=re.IGNORECASE)
    redacted = re.sub(r'(Bearer\s+[a-zA-Z0-9_\-\.]{10,})', 'Bearer [REDACTED_TOKEN]', redacted, flags=re.IGNORECASE)
    redacted = re.sub(r'([a-zA-Z0-9_]*password\s*[:=]\s*)\S+', r'\1[REDACTED_PASSWORD]', redacted, flags=re.IGNORECASE)
    redacted = re.sub(r'([a-zA-Z0-9_]*token\s*[:=]\s*)\S+', r'\1[REDACTED_TOKEN]', redacted, flags=re.IGNORECASE)
    redacted = re.sub(r'([a-zA-Z0-9_]*secret\s*[:=]\s*)\S+', r'\1[REDACTED_SECRET]', redacted, flags=re.IGNORECASE)
    redacted = re.sub(r'([a-zA-Z0-9_]*api_key\s*[:=]\s*)\S+', r'\1[REDACTED_API_KEY]', redacted, flags=re.IGNORECASE)
    return redacted


class SubsystemState:
    STARTING = "STARTING"
    READY = "READY"
    HEALTHY = "HEALTHY"      # Backwards-compatible alias for READY
    DEGRADED = "DEGRADED"
    RECOVERING = "RECOVERING"
    FAILED = "FAILED"
    OFFLINE = "OFFLINE"      # Backwards-compatible alias for FAILED
    STOPPED = "STOPPED"


class SubsystemTelemetry:
    """Encapsulates runtime health and self-healing telemetry for an individual subsystem.
    
    Includes exponential backoff with jitter, circuit breakers, and bounded restart limits.
    """
    def __init__(self, name: str, default_provider: str = "", failure_threshold: int = 3, max_restart_attempts: int = 5):
        self.name = name
        self.state = SubsystemState.HEALTHY
        self.last_success: float = time.time()
        self.last_failure: Optional[float] = None
        self.recovery_attempts: int = 0
        self.current_provider: str = default_provider
        self.latency_ms: float = 0.0
        self.error_category: Optional[str] = None
        self.last_error: Optional[str] = None
        self.next_recovery_due: float = 0.0
        self.current_backoff: float = MIN_BACKOFF_SECONDS
        
        # Phase 8 Resilience & Circuit Breaker Additions
        self.consecutive_failures: int = 0
        self.failure_threshold: int = max(1, int(failure_threshold))
        self.circuit_breaker_tripped: bool = False
        self.max_restart_attempts: int = max(1, int(max_restart_attempts))
        self.restart_window_seconds: float = 300.0  # 5 minutes
        self.restart_timestamps: List[float] = []

    def mark_starting(self) -> None:
        """Transitions state to STARTING during boot."""
        self.state = SubsystemState.STARTING

    def mark_ready(self, provider: str = "", latency_ms: float = 0.0) -> None:
        """Transitions to READY/HEALTHY state upon verified operational readiness."""
        self.mark_success(provider=provider, latency_ms=latency_ms)

    def mark_success(self, provider: str = "", latency_ms: float = 0.0) -> None:
        """Transitions to HEALTHY state upon real verified operation, resetting circuit breakers."""
        self.state = SubsystemState.HEALTHY
        self.last_success = time.time()
        self.recovery_attempts = 0
        self.consecutive_failures = 0
        self.circuit_breaker_tripped = False
        self.current_backoff = MIN_BACKOFF_SECONDS
        self.error_category = None
        self.last_error = None
        self.restart_timestamps = []
        if provider:
            self.current_provider = provider
        if latency_ms >= 0:
            self.latency_ms = latency_ms

    def mark_degraded_or_offline(
        self,
        offline: bool = False,
        error_msg: str = "",
        category: str = "",
        redactor: Optional[Callable[[str], str]] = None
    ) -> None:
        """Marks DEGRADED or OFFLINE/FAILED and schedules bounded exponential recovery backoff with jitter."""
        now = time.time()
        self.consecutive_failures += 1
        self.last_failure = now
        self.error_category = category or "RUNTIME_ERROR"
        clean_err = redactor(error_msg) if redactor else error_msg
        self.last_error = clean_err[:250] if clean_err else None

        # Check circuit breaker threshold
        if self.consecutive_failures >= self.failure_threshold:
            self.circuit_breaker_tripped = True

        # Bounded restart tracking: record failure timestamp
        self.restart_timestamps.append(now)
        # Purge timestamps outside the rolling window
        self.restart_timestamps = [t for t in self.restart_timestamps if now - t <= self.restart_window_seconds]
        if len(self.restart_timestamps) > self.max_restart_attempts:
            # Reached max restart limit in window -> FAILED state; avoid infinite restart loops
            self.state = SubsystemState.FAILED
            self.next_recovery_due = now + self.restart_window_seconds
            logger.warning(
                f"[Supervisor] Subsystem '{self.name}' exceeded max restarts ({self.max_restart_attempts} "
                f"in {self.restart_window_seconds}s). State pinned to FAILED."
            )
            return

        self.state = SubsystemState.OFFLINE if offline else SubsystemState.DEGRADED

        # Exponential backoff with random jitter (0.8x to 1.2x) to prevent thundering herd
        jitter = random.uniform(0.8, 1.2)
        scheduled_backoff = min(self.current_backoff * BACKOFF_MULTIPLIER, MAX_BACKOFF_SECONDS) * jitter
        self.next_recovery_due = now + scheduled_backoff
        self.current_backoff = min(self.current_backoff * BACKOFF_MULTIPLIER, MAX_BACKOFF_SECONDS)

    def mark_recovering(self) -> None:
        """Indicates that a recovery probe is actively underway."""
        self.state = SubsystemState.RECOVERING
        self.recovery_attempts += 1

    def mark_failed(self, error_msg: str = "", category: str = "") -> None:
        """Explicitly sets state to FAILED."""
        self.state = SubsystemState.FAILED
        self.last_failure = time.time()
        self.error_category = category or "FATAL_FAILURE"
        self.last_error = error_msg[:250] if error_msg else None
        self.circuit_breaker_tripped = True

    def mark_stopped(self) -> None:
        """Transitions state to STOPPED on application or subsystem shutdown."""
        self.state = SubsystemState.STOPPED

    def trip_circuit_breaker(self) -> None:
        """Manually trips the circuit breaker."""
        self.circuit_breaker_tripped = True
        self.state = SubsystemState.DEGRADED

    def reset_circuit_breaker(self) -> None:
        """Manually resets the circuit breaker and resets consecutive failures."""
        self.circuit_breaker_tripped = False
        self.consecutive_failures = 0
        self.current_backoff = MIN_BACKOFF_SECONDS
        self.next_recovery_due = 0.0

    def to_dict(self) -> Dict[str, Any]:
        """Returns structured, user-safe observability telemetry."""
        now = time.time()
        active_restarts = len([t for t in self.restart_timestamps if now - t <= self.restart_window_seconds])
        return {
            "name": self.name,
            "state": self.state,
            "last_success": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.last_success)),
            "last_failure": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.last_failure)) if self.last_failure else None,
            "recovery_attempts": self.recovery_attempts,
            "consecutive_failures": self.consecutive_failures,
            "circuit_breaker_tripped": self.circuit_breaker_tripped,
            "restarts_in_window": active_restarts,
            "current_provider": self.current_provider,
            "latency_ms": round(self.latency_ms, 2),
            "error_category": self.error_category,
            "last_error": self.last_error,
            "next_recovery_in_sec": max(0.0, round(self.next_recovery_due - now, 1)) if self.state in (SubsystemState.DEGRADED, SubsystemState.OFFLINE, SubsystemState.FAILED) else 0.0
        }


class RuntimeSupervisor:
    """
    Singleton Runtime Supervisor:
    Monitors core subsystems, tracks recovery backoffs with jitter, circuit breakers,
    bounded restart loops, redacts secrets, and coordinates isolated self-healing probes.
    """
    # Standard Diagnostics Event Codes
    VOICE_READY = "VOICE_READY"
    MIC_RECOVERING = "MIC_RECOVERING"
    BROWSER_UNAVAILABLE = "BROWSER_UNAVAILABLE"
    PROVIDER_RATE_LIMITED = "PROVIDER_RATE_LIMITED"
    REMINDER_SCHEDULED = "REMINDER_SCHEDULED"
    REMINDER_TRIGGERED = "REMINDER_TRIGGERED"
    TOOL_OUTCOME_UNKNOWN = "TOOL_OUTCOME_UNKNOWN"

    _instance: Optional['RuntimeSupervisor'] = None
    _init_lock = threading.Lock()

    def __new__(cls):
        with cls._init_lock:
            if cls._instance is None:
                cls._instance = super(RuntimeSupervisor, cls).__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self):
        if getattr(self, "_initialized", False):
            return
        self._lock = threading.RLock()
        raw_subsystems = {
            "OLLAMA": SubsystemTelemetry("OLLAMA", "Tier 1: Local Ollama (llama3.1:8b)"),
            "CLOUD PROVIDER": SubsystemTelemetry("CLOUD PROVIDER", "Tier 2: Gemini Flash"),
            "VOICE INPUT": SubsystemTelemetry("VOICE INPUT", "Local Microphone (faster-whisper)"),
            "VOICE OUTPUT": SubsystemTelemetry("VOICE OUTPUT", "Gemini Charon (Cloud Only)"),
            "CAMERA": SubsystemTelemetry("CAMERA", "DirectShow OpenCV Presence"),
            "SCREEN ANALYSIS": SubsystemTelemetry("SCREEN ANALYSIS", "Windows Desktop Active Frame"),
            "MEMORY": SubsystemTelemetry("MEMORY", "Long-Term Persistent JSON"),
            "AUTOMATION": SubsystemTelemetry("AUTOMATION", "ToolRegistry (31 tools)"),
            "REMINDERS": SubsystemTelemetry("REMINDERS", "Persistent Background Reminder Scheduler")
        }
        self._subsystems: Dict[str, SubsystemTelemetry] = {self._norm(k): v for k, v in raw_subsystems.items()}
        self._recovery_hooks: Dict[str, Callable[[], bool]] = {}
        self._shutdown_hooks: Dict[str, Callable[[], None]] = {}
        self._monitor_running = False
        self._monitor_thread: Optional[threading.Thread] = None
        self._register_default_hooks()
        self._initialized = True

    def _norm(self, name: str) -> str:
        """Normalizes subsystem keys (e.g. 'VOICE_INPUT' -> 'VOICE INPUT')."""
        return name.replace("_", " ").strip().upper()

    def _register_default_hooks(self) -> None:
        """Registers default non-destructive, isolated health probes."""
        def _probe_ollama() -> bool:
            try:
                from core.ollama_provider import is_ollama_available
                return is_ollama_available()
            except Exception:
                return False

        def _probe_cloud() -> bool:
            try:
                from core.ai_multitier_engine import get_ai_engine
                import core.ai_policy as ai_policy
                if not ai_policy.is_cloud_ai_allowed():
                    return False
                eng = get_ai_engine()
                if not (eng and eng.gemini_api_key and not eng.gemini_api_key.startswith("YOUR_")):
                    return False
                # Do not falsely flip back to HEALTHY while a recent cloud failure/cooldown or offline DNS persists
                import socket
                socket.getaddrinfo("generativelanguage.googleapis.com", 443)
                return True
            except Exception:
                return False

        def _probe_voice_in() -> bool:
            try:
                import sounddevice as sd
                dev = sd.query_devices(kind='input')
                return bool(dev and dev.get("max_input_channels", 0) > 0)
            except Exception:
                return False

        def _probe_voice_out() -> bool:
            try:
                import sounddevice as sd
                dev = sd.query_devices(kind='output')
                return bool(dev and dev.get("max_output_channels", 0) > 0)
            except Exception:
                return False

        def _probe_camera() -> bool:
            try:
                from agent.awareness.permissions import privacy_mode_manager
                if privacy_mode_manager.is_privacy_mode_active():
                    return True
                import cv2
                cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
                ok = cap.isOpened()
                cap.release()
                return ok
            except Exception:
                return False

        def _probe_screen() -> bool:
            try:
                from PIL import ImageGrab
                img = ImageGrab.grab()
                return img is not None
            except Exception:
                return False

        def _probe_memory() -> bool:
            try:
                from memory.memory_manager import load_memory
                return isinstance(load_memory(), dict)
            except Exception:
                return False

        def _probe_automation() -> bool:
            try:
                from core.register_tools import default_tool_registry
                return len(default_tool_registry.list_tools()) >= 31
            except Exception:
                return False

        def _probe_reminders() -> bool:
            try:
                from actions.reminder import get_reminder_scheduler
                scheduler = get_reminder_scheduler()
                return scheduler is not None
            except Exception:
                return False

        raw_hooks = {
            "OLLAMA": _probe_ollama,
            "CLOUD PROVIDER": _probe_cloud,
            "VOICE INPUT": _probe_voice_in,
            "VOICE OUTPUT": _probe_voice_out,
            "CAMERA": _probe_camera,
            "SCREEN ANALYSIS": _probe_screen,
            "MEMORY": _probe_memory,
            "AUTOMATION": _probe_automation,
            "REMINDERS": _probe_reminders,
        }
        self._recovery_hooks = {self._norm(k): v for k, v in raw_hooks.items()}

    def register_recovery_hook(self, subsystem: str, hook: Callable[[], bool]) -> None:
        """Registers an isolated, safe health probe callable for a subsystem."""
        with self._lock:
            self._recovery_hooks[self._norm(subsystem)] = hook

    def register_shutdown_hook(self, name: str, hook: Callable[[], None]) -> None:
        """Registers a cleanup/shutdown callable executed on application exit."""
        with self._lock:
            self._shutdown_hooks[self._norm(name)] = hook

    def get_subsystem(self, name: str) -> Optional[SubsystemTelemetry]:
        with self._lock:
            return self._subsystems.get(self._norm(name))

    def record_starting(self, name: str) -> None:
        with self._lock:
            sub = self._subsystems.get(self._norm(name))
            if sub:
                sub.mark_starting()

    def record_ready(self, name: str, provider: str = "", latency_ms: float = 0.0) -> None:
        with self._lock:
            sub = self._subsystems.get(self._norm(name))
            if sub:
                sub.mark_ready(provider=provider, latency_ms=latency_ms)

    def record_success(self, name: str, provider: str = "", latency_ms: float = 0.0) -> None:
        with self._lock:
            sub = self._subsystems.get(self._norm(name))
            if sub:
                sub.mark_success(provider=provider, latency_ms=latency_ms)

    def record_failure(
        self,
        name: str,
        offline: bool = False,
        error_msg: str = "",
        category: str = ""
    ) -> None:
        with self._lock:
            sub = self._subsystems.get(self._norm(name))
            if sub:
                sub.mark_degraded_or_offline(
                    offline=offline,
                    error_msg=error_msg,
                    category=category,
                    redactor=redact_secrets
                )
                logger.warning(
                    f"[Supervisor] Subsystem '{name}' marked {sub.state} (Category: {category}). "
                    f"Failures: {sub.consecutive_failures}, Breaker: {sub.circuit_breaker_tripped}. "
                    f"Next recovery in {sub.current_backoff:.1f}s."
                )

    def record_rate_limit(self, name: str, error_msg: str = "") -> None:
        """Records an external API rate-limit (HTTP 429) cleanly without crashing."""
        self.record_failure(
            name=name,
            offline=False,
            error_msg=error_msg or "AI provider rate limited (HTTP 429)",
            category=self.PROVIDER_RATE_LIMITED
        )

    def is_circuit_breaker_tripped(self, name: str) -> bool:
        """Checks whether the circuit breaker for a given subsystem is currently tripped."""
        with self._lock:
            sub = self._subsystems.get(self._norm(name))
            return bool(sub and sub.circuit_breaker_tripped)

    def reset_circuit_breaker(self, name: str) -> None:
        """Resets the circuit breaker for a given subsystem."""
        with self._lock:
            sub = self._subsystems.get(self._norm(name))
            if sub:
                sub.reset_circuit_breaker()

    def trigger_self_healing_pass(self) -> Dict[str, str]:
        """
        Executes an isolated, non-destructive recovery probe for any degraded or offline subsystem
        whose bounded backoff delay has elapsed.
        Returns a mapping of subsystem -> outcome.
        """
        now = time.time()
        results = {}

        # Snapshot subsystems needing probe under lock
        with self._lock:
            candidates = [
                (name, sub, self._recovery_hooks.get(name))
                for name, sub in self._subsystems.items()
                if sub.state in (SubsystemState.DEGRADED, SubsystemState.OFFLINE, SubsystemState.FAILED)
                and now >= sub.next_recovery_due
                and self._recovery_hooks.get(name) is not None
            ]

        for name, sub, hook in candidates:
            with self._lock:
                if sub.state not in (SubsystemState.DEGRADED, SubsystemState.OFFLINE, SubsystemState.FAILED) or time.time() < sub.next_recovery_due:
                    continue
                was_offline = sub.state == SubsystemState.OFFLINE
                sub.mark_recovering()
            logger.info(f"[Supervisor] Attempting recovery probe for '{name}' (Attempt #{sub.recovery_attempts})...")
            try:
                t0 = time.time()
                recovered = hook()
                lat_ms = int((time.time() - t0) * 1000)
                with self._lock:
                    if recovered:
                        sub.mark_success(latency_ms=lat_ms)
                        logger.info(f"[Supervisor] [OK] Subsystem '{name}' recovered successfully in {lat_ms}ms! State -> HEALTHY.")
                        results[name] = "RECOVERED"
                    else:
                        sub.mark_degraded_or_offline(
                            offline=was_offline,
                            error_msg="Recovery probe returned False",
                            category="PROBE_FAILED"
                        )
                        results[name] = "STILL_DEGRADED"
            except Exception as ex:
                with self._lock:
                    sub.mark_degraded_or_offline(
                        offline=was_offline,
                        error_msg=str(ex),
                        category="PROBE_EXCEPTION"
                    )
                    results[name] = f"EXCEPTION: {ex}"

        return results

    def get_full_report(self) -> Dict[str, Any]:
        """Returns deep telemetry for all core subsystems with zero secrets exposed."""
        with self._lock:
            return {
                "timestamp": time.time(),
                "subsystems": {k: v.to_dict() for k, v in self._subsystems.items()}
            }

    def shutdown_all(self) -> None:
        """Coordinates graceful, non-destructive shutdown of all managed services and workers."""
        logger.info("[Supervisor] Initiating clean shutdown of all subsystems...")
        self.stop_background_monitor()

        with self._lock:
            hooks = list(self._shutdown_hooks.items())
            for name, sub in self._subsystems.items():
                sub.mark_stopped()

        for name, hook in hooks:
            try:
                logger.info(f"[Supervisor] Executing shutdown hook for '{name}'...")
                hook()
            except Exception as e:
                logger.warning(f"[Supervisor] Error in shutdown hook '{name}': {e}")

        logger.info("[Supervisor] All subsystems transitioned to STOPPED state.")

    def start_background_monitor(self, interval_sec: float = 15.0) -> None:
        """Starts a single, singleton background monitoring thread with lifecycle guard."""
        with self._lock:
            if self._monitor_running:
                return
            self._monitor_running = True
            self._monitor_stop = threading.Event()
            self._monitor_thread = threading.Thread(
                target=self._monitor_loop,
                args=(max(.1, interval_sec), self._monitor_stop),
                daemon=True,
                name="JARVIS_RuntimeSupervisor_Worker"
            )
            self._monitor_thread.start()
            logger.info("[Supervisor] Single background runtime monitor worker started.")

    def stop_background_monitor(self) -> None:
        """Cleanly stops background monitoring thread."""
        with self._lock:
            self._monitor_running = False
            worker = self._monitor_thread
            self._monitor_thread = None
            if worker:
                self._monitor_stop.set()
        if worker and worker is not threading.current_thread():
            worker.join(timeout=1.0)

    def _monitor_loop(self, interval_sec, stop_event):
        while not stop_event.wait(interval_sec):
            try:
                self.trigger_self_healing_pass()
            except Exception as ex:
                logger.debug(f"[Supervisor] Background self-healing pass exception (contained): {ex}")


def get_runtime_supervisor() -> RuntimeSupervisor:
    """Global accessor for the RuntimeSupervisor singleton."""
    return RuntimeSupervisor()
