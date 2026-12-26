"""core/activity_events.py
Unified Agent Activity Event Bus for J.A.R.V.I.S.

Coordinates real-time lifecycle synchronization between:
- Voice pipeline & microphone
- TTS audio playback
- Fast Intent Router & command pipeline
- Application panels & InstantPanelManager
- Golden Orb & connected application icons
- Hermes standing agents & background workers
- Ollama local inference & research tasks
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger("JARVIS.ActivityEvents")


class ActivityEventType(str, Enum):
    INTENT_RECOGNIZED = "intent_recognized"
    LISTENING_STARTED = "listening_started"
    LISTENING_STOPPED = "listening_stopped"
    THINKING_STARTED = "thinking_started"
    APPLICATION_OPENING = "application_opening"
    APPLICATION_OPENED = "application_opened"
    AUTHENTICATION_REQUIRED = "authentication_required"
    DATA_FETCHING = "data_fetching"
    DATA_RECEIVED = "data_received"
    RESEARCH_RUNNING = "research_running"
    CODE_EXECUTING = "code_executing"
    RESPONSE_STREAMING = "response_streaming"
    VOICE_SPEAKING = "voice_speaking"
    VOICE_COMPLETED = "voice_completed"
    TASK_COMPLETED = "task_completed"
    TASK_FAILED = "task_failed"
    TASK_CANCELLED = "task_cancelled"


@dataclass
class ActivityEvent:
    event_type: ActivityEventType
    task_id: str
    app_key: Optional[str] = None
    state: Optional[str] = None
    message: Optional[str] = None
    data: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.monotonic)


class ActivityEventBus:
    """Thread-safe, lightweight publish/subscribe bus for activity synchronization."""

    def __init__(self):
        self._lock = threading.RLock()
        self._subscribers: List[Callable[[ActivityEvent], None]] = []
        self._active_tasks: Dict[str, Dict[str, Any]] = {}
        self._active_apps: set[str] = set()

    def subscribe(self, callback: Callable[[ActivityEvent], None]) -> Callable[[], None]:
        with self._lock:
            self._subscribers.append(callback)

        def unsubscribe():
            with self._lock:
                if callback in self._subscribers:
                    self._subscribers.remove(callback)

        return unsubscribe

    def emit(
        self,
        event_type: ActivityEventType,
        task_id: str,
        *,
        app_key: Optional[str] = None,
        state: Optional[str] = None,
        message: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None,
    ) -> ActivityEvent:
        evt = ActivityEvent(
            event_type=event_type,
            task_id=task_id,
            app_key=app_key,
            state=state,
            message=message,
            data=data or {},
        )

        with self._lock:
            # Track active tasks & apps
            if event_type in (
                ActivityEventType.APPLICATION_OPENING,
                ActivityEventType.DATA_FETCHING,
                ActivityEventType.RESEARCH_RUNNING,
                ActivityEventType.CODE_EXECUTING,
                ActivityEventType.THINKING_STARTED,
            ):
                self._active_tasks[task_id] = {
                    "app_key": app_key,
                    "event_type": event_type,
                    "started_at": evt.timestamp,
                }
                if app_key:
                    self._active_apps.add(app_key)
            elif event_type in (
                ActivityEventType.TASK_COMPLETED,
                ActivityEventType.TASK_FAILED,
                ActivityEventType.TASK_CANCELLED,
                ActivityEventType.APPLICATION_OPENED,
            ):
                self._active_tasks.pop(task_id, None)
                # Recompute active apps from remaining tasks
                self._active_apps = {
                    t["app_key"]
                    for t in self._active_tasks.values()
                    if t.get("app_key")
                }

            subs = list(self._subscribers)

        for sub in subs:
            try:
                sub(evt)
            except Exception as e:
                logger.warning(f"[ActivityEventBus] Subscriber error: {e}")

        try:
            from core.proactive_event_bus import proactive_event_bus
            etype_name = event_type.value.upper()
            proactive_event_bus.publish_activity(
                "APP_OPENING" if etype_name == "APPLICATION_OPENING" else (
                    "APP_OPENED" if etype_name == "APPLICATION_OPENED" else (
                        "AUTH_REQUIRED" if etype_name == "AUTHENTICATION_REQUIRED" else (
                            "VOICE_FINISHED" if etype_name == "VOICE_COMPLETED" else etype_name
                        )
                    )
                ),
                task_id=task_id,
                app_key=app_key or "",
                source="activity_bus",
                status_text=message or "",
                state=state,
                metadata=data,
            )
        except Exception:
            pass

        return evt

    def get_active_apps(self) -> List[str]:
        with self._lock:
            return sorted(list(self._active_apps))

    def has_active_tasks(self) -> bool:
        with self._lock:
            return len(self._active_tasks) > 0


_GLOBAL_EVENT_BUS: Optional[ActivityEventBus] = None
_BUS_LOCK = threading.Lock()


def get_activity_event_bus() -> ActivityEventBus:
    global _GLOBAL_EVENT_BUS
    with _BUS_LOCK:
        if _GLOBAL_EVENT_BUS is None:
            _GLOBAL_EVENT_BUS = ActivityEventBus()
        return _GLOBAL_EVENT_BUS
