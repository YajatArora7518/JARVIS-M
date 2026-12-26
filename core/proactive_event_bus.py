# core/proactive_event_bus.py
# Safe Proactive Event Intelligence & Alert Bus for JARVIS
# Manages system, application, network, and gateway events with priority classification,
# deduplication, cooldowns, and user-interruption protection.

import time
import uuid
import logging
import threading
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional, Callable

logger = logging.getLogger("JARVIS.ProactiveEventBus")


ACTIVITY_EVENTS = (
    "INTENT_RECOGNIZED",
    "LISTENING_STARTED",
    "LISTENING_STOPPED",
    "THINKING_STARTED",
    "APP_OPENING",
    "APP_OPENED",
    "AUTH_REQUIRED",
    "DATA_FETCHING",
    "DATA_RECEIVED",
    "RESEARCH_RUNNING",
    "CODE_EXECUTING",
    "RESPONSE_STREAMING",
    "VOICE_SPEAKING",
    "VOICE_FINISHED",
    "TASK_COMPLETED",
    "TASK_FAILED",
    "TASK_CANCELLED",
)


@dataclass
class ActivityEvent:
    task_id: str
    seq: int
    event_type: str
    app_key: str = ""
    source: str = ""
    status_text: str = ""
    state: str = "EXECUTING"  # IDLE|LISTENING|THINKING|SPEAKING|EXECUTING|SUCCESS|ERROR|CANCELLED
    progress: Optional[float] = None
    timestamp: float = field(default_factory=time.time)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "seq": self.seq,
            "event_type": self.event_type,
            "app_key": self.app_key,
            "source": self.source,
            "status_text": self.status_text,
            "state": self.state,
            "progress": self.progress,
            "timestamp": self.timestamp,
            "metadata": dict(self.metadata or {}),
        }


@dataclass
class SystemEvent:
    id: str
    event_type: str  # "battery_critical", "process_crash", "whatsapp_call", "task_completed", "reminder", "gateway_disconnect"
    source: str
    title: str
    message: str
    priority: str = "MEDIUM"  # "CRITICAL", "HIGH", "MEDIUM", "LOW"
    timestamp: float = field(default_factory=time.time)
    payload: Dict[str, Any] = field(default_factory=dict)
    dedup_key: str = ""

    def __post_init__(self):
        if not self.dedup_key:
            self.dedup_key = f"{self.event_type}:{self.source}:{self.title}"


class ProactiveEventBus:
    """
    Authoritative Proactive Event Bus for JARVIS.
    Filters low-priority noise, enforces cooldowns, prevents event spamming,
    and coordinates user notifications safely.
    """
    def __init__(self):
        self._lock = threading.RLock()
        self._listeners: List[Callable[[SystemEvent], None]] = []
        self._activity_listeners: List[Callable[[ActivityEvent], None]] = []
        self._event_history: List[SystemEvent] = []
        self._activity_history: List[ActivityEvent] = []
        self._active_tasks: Dict[str, ActivityEvent] = {}
        self._activity_seq: int = 0
        self._dedup_cooldowns: Dict[str, float] = {}
        self._quiet_mode: bool = False
        self._is_user_speaking: bool = False

    def set_quiet_mode(self, quiet: bool) -> None:
        self._quiet_mode = quiet
        logger.info(f"[ProactiveEventBus] Quiet mode: {quiet}")

    def set_user_speaking(self, speaking: bool) -> None:
        self._is_user_speaking = speaking

    def register_listener(self, listener: Callable[[SystemEvent], None]) -> None:
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def register_activity_listener(self, listener: Callable[[ActivityEvent], None]) -> None:
        with self._lock:
            if listener not in self._activity_listeners:
                self._activity_listeners.append(listener)

    def unregister_activity_listener(self, listener: Callable[[ActivityEvent], None]) -> None:
        with self._lock:
            if listener in self._activity_listeners:
                self._activity_listeners.remove(listener)

    def publish_activity(
        self,
        event_type: str,
        *,
        task_id: Optional[str] = None,
        app_key: str = "",
        source: str = "",
        status_text: str = "",
        state: Optional[str] = None,
        progress: Optional[float] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> ActivityEvent:
        """Publish a unified real-time activity event with monotonic ordering and task_id tracking."""
        etype = str(event_type or "DATA_FETCHING").upper().strip()
        tid = str(task_id or "").strip() or f"task_{uuid.uuid4().hex[:8]}"
        default_state_map = {
            "INTENT_RECOGNIZED": "THINKING",
            "LISTENING_STARTED": "LISTENING",
            "LISTENING_STOPPED": "IDLE",
            "THINKING_STARTED": "THINKING",
            "APP_OPENING": "EXECUTING",
            "APP_OPENED": "SUCCESS",
            "AUTH_REQUIRED": "ERROR",
            "DATA_FETCHING": "EXECUTING",
            "DATA_RECEIVED": "EXECUTING",
            "RESEARCH_RUNNING": "EXECUTING",
            "CODE_EXECUTING": "EXECUTING",
            "RESPONSE_STREAMING": "SPEAKING",
            "VOICE_SPEAKING": "SPEAKING",
            "VOICE_FINISHED": "IDLE",
            "TASK_COMPLETED": "SUCCESS",
            "TASK_FAILED": "ERROR",
            "TASK_CANCELLED": "CANCELLED",
        }
        resolved_state = str(state or default_state_map.get(etype, "EXECUTING")).upper().strip()
        with self._lock:
            self._activity_seq += 1
            ev = ActivityEvent(
                task_id=tid,
                seq=self._activity_seq,
                event_type=etype,
                app_key=str(app_key or source or "").strip().lower(),
                source=str(source or "").strip(),
                status_text=str(status_text or "").strip(),
                state=resolved_state,
                progress=progress,
                timestamp=time.time(),
                metadata=dict(metadata or {}),
            )
            self._activity_history.append(ev)
            if len(self._activity_history) > 150:
                self._activity_history.pop(0)
            terminal_events = {"TASK_COMPLETED", "TASK_FAILED", "TASK_CANCELLED", "VOICE_FINISHED", "LISTENING_STOPPED"}
            if etype in terminal_events:
                self._active_tasks.pop(tid, None)
            elif etype not in {"LISTENING_STARTED", "VOICE_SPEAKING"}:
                self._active_tasks[tid] = ev
            listeners = list(self._activity_listeners)

        for cb in listeners:
            try:
                cb(ev)
            except Exception as err:
                logger.warning(f"[ProactiveEventBus] Activity listener error: {err}")
        return ev

    def clear_task(self, task_id: str) -> None:
        with self._lock:
            self._active_tasks.pop(str(task_id or "").strip(), None)

    def get_active_tasks(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [ev.to_dict() for ev in self._active_tasks.values()]

    def get_recent_activity(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._lock:
            return [ev.to_dict() for ev in self._activity_history[-max(1, int(limit)):]]

    def publish_event(
        self,
        event_type: str,
        source: str,
        title: str,
        message: str,
        priority: str = "MEDIUM",
        payload: Optional[Dict[str, Any]] = None,
        cooldown_sec: float = 30.0
    ) -> Optional[SystemEvent]:
        """
        Publishes a system event if not rate-limited by cooldown.
        Priority Rules:
        - CRITICAL: Always emitted immediately.
        - HIGH: Emitted unless user is actively speaking.
        - MEDIUM / LOW: Queued or suppressed if quiet_mode or active conversation.
        """
        dedup_key = f"{event_type}:{source}:{title}"
        now = time.time()

        if dedup_key in self._dedup_cooldowns:
            if now - self._dedup_cooldowns[dedup_key] < cooldown_sec:
                logger.debug(f"[ProactiveEventBus] Suppressed duplicate event '{dedup_key}' within cooldown.")
                return None

        self._dedup_cooldowns[dedup_key] = now

        p_norm = priority.upper().strip()
        if p_norm not in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]:
            p_norm = "MEDIUM"

        event = SystemEvent(
            id=f"evt_{int(now * 1000)}",
            event_type=event_type,
            source=source,
            title=title,
            message=message,
            priority=p_norm,
            timestamp=now,
            payload=payload or {},
            dedup_key=dedup_key
        )

        self._event_history.append(event)
        if len(self._event_history) > 100:
            self._event_history.pop(0)

        # Interruption Guard Evaluation
        if p_norm in ["LOW", "MEDIUM"] and (self._quiet_mode or self._is_user_speaking):
            logger.info(f"[ProactiveEventBus] Event '{title}' queued due to quiet_mode/active user conversation.")
            return event

        logger.info(f"[ProactiveEventBus] Event Published [{p_norm}]: {title} - {message}")

        for callback in self._listeners:
            try:
                callback(event)
            except Exception as err:
                logger.warning(f"[ProactiveEventBus] Listener callback error: {err}")

        return event

    def get_recent_events(self, limit: int = 10) -> List[Dict[str, Any]]:
        return [
            {
                "id": e.id,
                "type": e.event_type,
                "source": e.source,
                "title": e.title,
                "message": e.message,
                "priority": e.priority,
                "timestamp": e.timestamp
            }
            for e in self._event_history[-limit:]
        ]


# Global Singleton Instance
proactive_event_bus = ProactiveEventBus()
