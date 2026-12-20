# core/reminder_scheduler.py
"""Durable Persistent Reminder Scheduler & Background Job Engine for J.A.R.V.I.S.

Provides:
- Durable IDs (rem_<uuid>) and atomic persistent storage in memory/reminders.json
- One-time and recurring (daily, weekly) schedules
- Timezone awareness (default Asia/Kolkata)
- Windows sleep/resume recovery and missed reminder detection (no duplicate spam)
- Desktop notifications and voice callback dispatch
- Zero unauthorized external messaging/calling
"""

import hashlib
import os
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core.user_storage import profile_root
import logging
from core.storage_security import atomic_write_json, safe_read_json
from core.runtime_supervisor import get_runtime_supervisor

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

logger = logging.getLogger("JARVIS.ReminderScheduler")

BASE_DIR = Path(__file__).resolve().parent.parent
_DEFAULT_REMINDERS_FILE = profile_root() / "events" / "reminders.json"
REMINDERS_FILE = _DEFAULT_REMINDERS_FILE
DEFAULT_TIMEZONE = "Asia/Kolkata"


def _active_reminders_file() -> Path:
    if REMINDERS_FILE != _DEFAULT_REMINDERS_FILE:
        return Path(REMINDERS_FILE)
    return profile_root() / "events" / "reminders.json"


def get_current_time(tz_name: str = DEFAULT_TIMEZONE) -> datetime:
    """Returns current timezone-aware or local datetime."""
    if ZoneInfo:
        try:
            return datetime.now(ZoneInfo(tz_name))
        except Exception:
            pass
    return datetime.now()


class ReminderStatus:
    PENDING = "PENDING"
    TRIGGERED = "TRIGGERED"
    MISSED = "MISSED"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"


class ReminderItem:
    def __init__(
        self,
        reminder_id: str = "",
        message: str = "",
        scheduled_time: str = "",
        timezone: str = DEFAULT_TIMEZONE,
        recurrence: str = "none",  # none | daily | weekly
        day_of_week: Optional[int] = None,  # 0=Monday, 6=Sunday
        status: str = ReminderStatus.PENDING,
        created_at: float = 0.0,
        triggered_at: Optional[float] = None,
        missed: bool = False,
        alert_count: int = 0,
        due_time: Optional[str] = None,
        alert_time: Optional[str] = None,
        task_name: str = "",
    ):
        self.reminder_id = reminder_id or f"rem_{uuid.uuid4().hex[:8]}"
        self.message = str(message).strip()
        self.scheduled_time = str(scheduled_time).strip()
        self.timezone = timezone or DEFAULT_TIMEZONE
        self.recurrence = str(recurrence or "none").lower()
        self.day_of_week = day_of_week
        self.status = status
        self.created_at = created_at or time.time()
        self.triggered_at = triggered_at
        self.missed = missed
        self.alert_count = int(alert_count or 0)
        self.due_time = due_time
        self.alert_time = alert_time
        self.task_name = str(task_name or "")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "reminder_id": self.reminder_id,
            "message": self.message,
            "scheduled_time": self.scheduled_time,
            "timezone": self.timezone,
            "recurrence": self.recurrence,
            "day_of_week": self.day_of_week,
            "status": self.status,
            "created_at": self.created_at,
            "triggered_at": self.triggered_at,
            "missed": self.missed,
            "alert_count": self.alert_count,
            "due_time": self.due_time,
            "alert_time": self.alert_time,
            "task_name": self.task_name,
        }

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> 'ReminderItem':
        return ReminderItem(
            reminder_id=data.get("reminder_id", ""),
            message=data.get("message", ""),
            scheduled_time=data.get("scheduled_time", ""),
            timezone=data.get("timezone", DEFAULT_TIMEZONE),
            recurrence=data.get("recurrence", "none"),
            day_of_week=data.get("day_of_week"),
            status=data.get("status", ReminderStatus.PENDING),
            created_at=data.get("created_at", 0.0),
            triggered_at=data.get("triggered_at"),
            missed=data.get("missed", False),
            alert_count=data.get("alert_count", 0),
            due_time=data.get("due_time"),
            alert_time=data.get("alert_time"),
            task_name=data.get("task_name", ""),
        )


class ReminderScheduler:
    """
    Singleton Persistent Reminder Scheduler:
    Tracks reminders in memory/reminders.json, checks deadlines periodically,
    handles sleep/resume recovery, and avoids duplicate triggers.
    """
    _instance: Optional['ReminderScheduler'] = None
    _init_lock = threading.Lock()

    def __new__(cls):
        with cls._init_lock:
            if cls._instance is None:
                cls._instance = super(ReminderScheduler, cls).__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self, check_interval_sec: float = 5.0):
        if getattr(self, "_initialized", False):
            return
        self._lock = threading.RLock()
        self.check_interval_sec = check_interval_sec
        self._reminders: Dict[str, ReminderItem] = {}
        self._running = False
        self._worker_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._voice_callback: Optional[Callable[[str], None]] = None
        self._notification_callback: Optional[Callable[[str, str], None]] = None
        self._reminders_path = _active_reminders_file()
        self._load()
        self._initialized = True

    def _ensure_active_profile_store(self) -> None:
        target = _active_reminders_file()
        if getattr(self, "_reminders_path", None) != target:
            self._reminders_path = target
            self._load()

    def set_callbacks(
        self,
        voice_callback: Optional[Callable[[str], None]] = None,
        notification_callback: Optional[Callable[[str, str], None]] = None
    ) -> None:
        with self._lock:
            if voice_callback:
                self._voice_callback = voice_callback
            if notification_callback:
                self._notification_callback = notification_callback

    def _load(self) -> None:
        with self._lock:
            try:
                target = getattr(self, "_reminders_path", None) or _active_reminders_file()
                self._reminders_path = target
                data = safe_read_json(target, default={"reminders": []})
                self._reminders.clear()
                for item_dict in data.get("reminders", []):
                    item = ReminderItem.from_dict(item_dict)
                    self._reminders[item.reminder_id] = item
                logger.info(f"[ReminderScheduler] Loaded {len(self._reminders)} reminders.")
            except Exception as e:
                logger.warning(f"[ReminderScheduler] Load error: {e}")

    def _save(self, *, raise_on_error: bool = False) -> bool:
        with self._lock:
            try:
                target = getattr(self, "_reminders_path", None) or _active_reminders_file()
                payload = {"reminders": [r.to_dict() for r in self._reminders.values()]}
                atomic_write_json(target, payload, indent=2, create_backup=True)
                return True
            except Exception as e:
                logger.error("operation=reminder_save phase=write outcome=error exception_class=%s", type(e).__name__)
                if raise_on_error:
                    raise
                return False

    def schedule_reminder(
        self,
        message: str,
        target_dt: datetime,
        timezone: str = DEFAULT_TIMEZONE,
        recurrence: str = "none",
        day_of_week: Optional[int] = None,
        reminder_id: Optional[str] = None,
    ) -> ReminderItem:
        """Schedules and persists a new reminder with a durable identifier."""
        with self._lock:
            self._ensure_active_profile_store()
            dt_iso = target_dt.strftime("%Y-%m-%dT%H:%M:%S")
            item = ReminderItem(
                reminder_id=reminder_id or "",
                message=message,
                scheduled_time=dt_iso,
                timezone=timezone,
                recurrence=recurrence,
                day_of_week=day_of_week,
                status=ReminderStatus.PENDING,
                created_at=time.time(),
            )
            previous = self._reminders.get(item.reminder_id)
            self._reminders[item.reminder_id] = item
            try:
                self._save(raise_on_error=True)
            except Exception:
                if previous is None:
                    self._reminders.pop(item.reminder_id, None)
                else:
                    self._reminders[item.reminder_id] = previous
                raise
            logger.info(
                f"[ReminderScheduler] Scheduled reminder '{item.reminder_id}' for {dt_iso} "
                f"({recurrence}): {message}"
            )
            sup = get_runtime_supervisor()
            sup.record_success("REMINDERS")
            return item

    def list_reminders(self, status: Optional[str] = ReminderStatus.PENDING) -> List[ReminderItem]:
        """Returns all reminders matching a status filter (or all if status is None)."""
        with self._lock:
            if status is None:
                return list(self._reminders.values())
            return [r for r in self._reminders.values() if r.status == status]

    def set_task_name(self, reminder_id: str, task_name: str) -> None:
        with self._lock:
            item = self._reminders.get(reminder_id)
            if item is not None:
                item.task_name = str(task_name or "")
                self._save()

    @staticmethod
    def _cleanup_os_task(task_name: str) -> None:
        if not task_name:
            return
        try:
            from actions.reminder import remove_scheduled_task
            remove_scheduled_task(task_name)
        except Exception:
            pass

    def cancel_reminder(self, reminder_id_or_keyword: str) -> Optional[ReminderItem]:
        """Cancels a reminder by exact ID, matching message keyword, or cancels the latest pending reminder if generic."""
        query = str(reminder_id_or_keyword or "").strip().lower()
        cancelled_item = None
        with self._lock:
            # 1. Generic cancel request without specific keyword -> cancel most recent pending reminder
            if not query or query in ("wo", "yeh", "the", "last", "latest", "recent", "wo reminder cancel kar", "cancel reminder"):
                pending = [r for r in self._reminders.values() if r.status == ReminderStatus.PENDING]
                if pending:
                    latest = sorted(pending, key=lambda r: r.created_at)[-1]
                    latest.status = ReminderStatus.CANCELLED
                    self._save()
                    cancelled_item = latest

            # 2. Exact ID match
            elif reminder_id_or_keyword in self._reminders:
                item = self._reminders[reminder_id_or_keyword]
                item.status = ReminderStatus.CANCELLED
                self._save()
                cancelled_item = item

            # 3. Fuzzy match on pending reminders
            else:
                for item in self._reminders.values():
                    if item.status == ReminderStatus.PENDING and (
                        query in item.reminder_id.lower() or query in item.message.lower()
                    ):
                        item.status = ReminderStatus.CANCELLED
                        self._save()
                        cancelled_item = item
                        break
        if cancelled_item is not None and cancelled_item.task_name:
            self._cleanup_os_task(cancelled_item.task_name)
        return cancelled_item

    def edit_reminder(
        self,
        reminder_id: str,
        new_time: Optional[datetime] = None,
        new_message: Optional[str] = None
    ) -> Optional[ReminderItem]:
        """Updates scheduled time and/or message for an existing pending reminder."""
        with self._lock:
            item = self._reminders.get(reminder_id)
            if not item or item.status != ReminderStatus.PENDING:
                return None
            if new_time:
                item.scheduled_time = new_time.strftime("%Y-%m-%dT%H:%M:%S")
            if new_message:
                item.message = new_message.strip()
            self._save()
            return item

    def check_and_trigger_due_reminders(self) -> List[ReminderItem]:
        """Deliver due reminders once for each identical occurrence."""
        return self._deliver_ready()

    def catchup_missed_reminders(self) -> List[ReminderItem]:
        """Deliver missed occurrences and advance recurring reminders past now."""
        return self._deliver_ready(is_missed=True)

    @staticmethod
    def _occurrence(item):
        return (item.message.casefold(), item.scheduled_time, item.timezone,
                item.recurrence, item.day_of_week)

    def _deliver_ready(self, *, is_missed=False) -> List[ReminderItem]:
        ready = []
        now = datetime.now()
        changed = False
        with self._lock:
            self._ensure_active_profile_store()
            items = list(self._reminders.values())
            handled = {self._occurrence(item) for item in items
                       if item.status in (ReminderStatus.TRIGGERED, ReminderStatus.MISSED, ReminderStatus.COMPLETED)}
            scheduled = {self._occurrence(item) for item in items if item.status == ReminderStatus.PENDING}
            for item in items:
                if item.status != ReminderStatus.PENDING:
                    continue
                try:
                    due = datetime.fromisoformat(item.scheduled_time)
                    if due.tzinfo is not None:
                        due = due.astimezone().replace(tzinfo=None)
                except (TypeError, ValueError):
                    continue
                if due > now or (is_missed and due == now):
                    continue
                changed = True
                occurrence = self._occurrence(item)
                if occurrence in handled:
                    # Keep the duplicate record and ID for review, with no
                    # second notification or recurring successor.
                    item.status = ReminderStatus.COMPLETED
                    continue
                handled.add(occurrence)
                item.status = ReminderStatus.MISSED if is_missed else ReminderStatus.TRIGGERED
                item.missed = is_missed
                item.triggered_at = time.time()
                item.due_time = item.scheduled_time
                item.alert_time = datetime.now().astimezone().isoformat()
                item.alert_count += 1
                logger.info(
                    "[REMINDER_ALERT] id=%s count=%d due=%s alert=%s missed=%s msg=%s",
                    item.reminder_id,
                    item.alert_count,
                    item.due_time,
                    item.alert_time,
                    is_missed,
                    item.message[:120],
                )
                ready.append(item)
                if item.recurrence in ("daily", "weekly"):
                    step = timedelta(days=1 if item.recurrence == "daily" else 7)
                    next_due = due + step
                    if is_missed and next_due <= now:
                        next_due += step * ((now - next_due) // step + 1)
                    successor = ReminderItem(message=item.message,
                        scheduled_time=next_due.strftime("%Y-%m-%dT%H:%M:%S"),
                        timezone=item.timezone, recurrence=item.recurrence,
                        day_of_week=item.day_of_week)
                    key = self._occurrence(successor)
                    if key not in scheduled and key not in handled:
                        self._reminders[successor.reminder_id] = successor
                        scheduled.add(key)
            if changed:
                self._save()

        for item in ready:
            if item.task_name:
                self._cleanup_os_task(item.task_name)
            self._dispatch_notification(item, is_missed=is_missed)
        return ready

    def _dispatch_notification(self, item: ReminderItem, is_missed: bool = False) -> None:
        """Dispatches desktop popup and optional voice notice."""
        prefix = "Missed Reminder" if is_missed else "JARVIS Reminder"
        display_text = f"[{prefix}] {item.message}"
        logger.info(f"[ReminderScheduler] Triggering notification: {display_text}")

        # 1. Windows Shell Popup + System Beep (non-blocking daemon thread so _scheduler_loop never stalls 10s)
        if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
            def _async_desktop_alert(msg_text=item.message, title_text=prefix):
                co_init = False
                try:
                    import pythoncom
                    pythoncom.CoInitialize()
                    co_init = True
                except Exception:
                    pass
                try:
                    import win32com.client
                    shell = win32com.client.Dispatch("WScript.Shell")
                    shell.Popup(msg_text, 10, title_text, 0x40)
                except Exception:
                    pass
                finally:
                    if co_init:
                        try:
                            pythoncom.CoUninitialize()
                        except Exception:
                            pass
                try:
                    import winsound
                    winsound.Beep(1000, 250)
                except Exception:
                    pass

            threading.Thread(target=_async_desktop_alert, daemon=True, name="JARVIS_Reminder_Popup").start()

        # 3. Dedicated voice callback if available (Live voice session)
        if self._voice_callback:
            try:
                speech_msg = f"{prefix}: {item.message}"
                self._voice_callback(speech_msg)
            except Exception as ve:
                logger.debug(f"[ReminderScheduler] Voice callback notice: {ve}")

        # 4. Custom notification callback (HUD, UI)
        if self._notification_callback:
            try:
                self._notification_callback(prefix, item.message)
            except Exception:
                pass

    def start(self) -> None:
        """Starts background checking loop."""
        with self._lock:
            if self._worker_thread and self._worker_thread.is_alive():
                return
            self._running = True
            self._stop_event = threading.Event()
            self._worker_thread = threading.Thread(
                target=self._scheduler_loop,
                args=(self._stop_event,),
                daemon=True,
                name="JARVIS_Reminder_Worker"
            )
            self._worker_thread.start()
            logger.info("[ReminderScheduler] Background scheduler thread started.")

    def stop(self) -> None:
        """Stops background scheduler."""
        with self._lock:
            self._running = False
            self._stop_event.set()
            worker = self._worker_thread
        if worker and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=1.0)

    def _scheduler_loop(self, stop_event: threading.Event) -> None:
        while not stop_event.is_set():
            try:
                self.check_and_trigger_due_reminders()
            except Exception as ex:
                logger.debug(f"[ReminderScheduler] Check error (contained): {ex}")
            stop_event.wait(self.check_interval_sec)


def get_reminder_scheduler() -> ReminderScheduler:
    sched = ReminderScheduler()
    sched._ensure_active_profile_store()
    return sched
