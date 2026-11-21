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

import os
import sys
import time
import uuid
import logging
import threading
from core.user_storage import profile_root
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional, Callable

from core.storage_security import atomic_write_json, safe_read_json
from core.runtime_supervisor import get_runtime_supervisor

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

logger = logging.getLogger("JARVIS.ReminderScheduler")

BASE_DIR = Path(__file__).resolve().parent.parent
REMINDERS_FILE = profile_root() / "events" / "reminders.json"
DEFAULT_TIMEZONE = "Asia/Kolkata"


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
        missed: bool = False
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
        self._voice_callback: Optional[Callable[[str], None]] = None
        self._notification_callback: Optional[Callable[[str, str], None]] = None
        self._load()
        self._initialized = True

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
                data = safe_read_json(REMINDERS_FILE, default={"reminders": []})
                self._reminders.clear()
                for item_dict in data.get("reminders", []):
                    item = ReminderItem.from_dict(item_dict)
                    self._reminders[item.reminder_id] = item
                logger.info(f"[ReminderScheduler] Loaded {len(self._reminders)} reminders.")
            except Exception as e:
                logger.warning(f"[ReminderScheduler] Load error: {e}")

    def _save(self) -> None:
        with self._lock:
            try:
                payload = {"reminders": [r.to_dict() for r in self._reminders.values()]}
                atomic_write_json(REMINDERS_FILE, payload, indent=2, create_backup=True)
            except Exception as e:
                logger.error(f"[ReminderScheduler] Save error: {e}")

    def schedule_reminder(
        self,
        message: str,
        target_dt: datetime,
        timezone: str = DEFAULT_TIMEZONE,
        recurrence: str = "none",
        day_of_week: Optional[int] = None
    ) -> ReminderItem:
        """Schedules and persists a new reminder with a durable identifier."""
        with self._lock:
            dt_iso = target_dt.strftime("%Y-%m-%dT%H:%M:%S")
            item = ReminderItem(
                message=message,
                scheduled_time=dt_iso,
                timezone=timezone,
                recurrence=recurrence,
                day_of_week=day_of_week,
                status=ReminderStatus.PENDING,
                created_at=time.time(),
            )
            self._reminders[item.reminder_id] = item
            self._save()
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

    def cancel_reminder(self, reminder_id_or_keyword: str) -> Optional[ReminderItem]:
        """Cancels a reminder by exact ID, matching message keyword, or cancels the latest pending reminder if generic."""
        query = str(reminder_id_or_keyword or "").strip().lower()
        with self._lock:
            # 1. Generic cancel request without specific keyword -> cancel most recent pending reminder
            if not query or query in ("wo", "yeh", "the", "last", "latest", "recent", "wo reminder cancel kar", "cancel reminder"):
                pending = [r for r in self._reminders.values() if r.status == ReminderStatus.PENDING]
                if pending:
                    latest = sorted(pending, key=lambda r: r.created_at)[-1]
                    latest.status = ReminderStatus.CANCELLED
                    self._save()
                    return latest
                return None

            # 2. Exact ID match
            if reminder_id_or_keyword in self._reminders:
                item = self._reminders[reminder_id_or_keyword]
                item.status = ReminderStatus.CANCELLED
                self._save()
                return item

            # 3. Fuzzy match on pending reminders
            for item in self._reminders.values():
                if item.status == ReminderStatus.PENDING and (
                    query in item.reminder_id.lower() or query in item.message.lower()
                ):
                    item.status = ReminderStatus.CANCELLED
                    self._save()
                    return item
        return None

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
        """Checks for pending reminders whose scheduled time has arrived and triggers them."""
        triggered: List[ReminderItem] = []
        now = datetime.now()

        with self._lock:
            for item in list(self._reminders.values()):
                if item.status != ReminderStatus.PENDING:
                    continue

                try:
                    sched_dt = datetime.fromisoformat(item.scheduled_time)
                except Exception:
                    continue

                if sched_dt <= now:
                    # Mark TRIGGERED immediately under lock to prevent race/duplicate
                    item.status = ReminderStatus.TRIGGERED
                    item.triggered_at = time.time()
                    triggered.append(item)

                    # If recurring, compute and persist the next occurrence
                    if item.recurrence == "daily":
                        next_dt = sched_dt + timedelta(days=1)
                        next_item = ReminderItem(
                            message=item.message,
                            scheduled_time=next_dt.strftime("%Y-%m-%dT%H:%M:%S"),
                            timezone=item.timezone,
                            recurrence="daily",
                            status=ReminderStatus.PENDING,
                        )
                        self._reminders[next_item.reminder_id] = next_item
                    elif item.recurrence == "weekly":
                        next_dt = sched_dt + timedelta(weeks=1)
                        next_item = ReminderItem(
                            message=item.message,
                            scheduled_time=next_dt.strftime("%Y-%m-%dT%H:%M:%S"),
                            timezone=item.timezone,
                            recurrence="weekly",
                            day_of_week=item.day_of_week,
                            status=ReminderStatus.PENDING,
                        )
                        self._reminders[next_item.reminder_id] = next_item

            if triggered:
                self._save()

        # Dispatch triggered reminders outside lock
        for item in triggered:
            self._dispatch_notification(item)

        return triggered

    def catchup_missed_reminders(self) -> List[ReminderItem]:
        """Scans for reminders that became due while the system was sleeping or JARVIS was closed.
        
        Marks them as MISSED/TRIGGERED and delivers them safely without spamming or duplicating.
        """
        now = datetime.now()
        missed: List[ReminderItem] = []

        with self._lock:
            for item in list(self._reminders.values()):
                if item.status != ReminderStatus.PENDING:
                    continue

                try:
                    sched_dt = datetime.fromisoformat(item.scheduled_time)
                except Exception:
                    continue

                if sched_dt < now:
                    item.status = ReminderStatus.MISSED
                    item.missed = True
                    item.triggered_at = time.time()
                    missed.append(item)

                    # If recurring, schedule the future occurrence
                    if item.recurrence == "daily":
                        next_dt = sched_dt + timedelta(days=1)
                        while next_dt <= now:
                            next_dt += timedelta(days=1)
                        next_item = ReminderItem(
                            message=item.message,
                            scheduled_time=next_dt.strftime("%Y-%m-%dT%H:%M:%S"),
                            timezone=item.timezone,
                            recurrence="daily",
                            status=ReminderStatus.PENDING,
                        )
                        self._reminders[next_item.reminder_id] = next_item
                    elif item.recurrence == "weekly":
                        next_dt = sched_dt + timedelta(weeks=1)
                        while next_dt <= now:
                            next_dt += timedelta(weeks=1)
                        next_item = ReminderItem(
                            message=item.message,
                            scheduled_time=next_dt.strftime("%Y-%m-%dT%H:%M:%S"),
                            timezone=item.timezone,
                            recurrence="weekly",
                            day_of_week=item.day_of_week,
                            status=ReminderStatus.PENDING,
                        )
                        self._reminders[next_item.reminder_id] = next_item

            if missed:
                self._save()

        # Dispatch missed notices safely
        for item in missed:
            self._dispatch_notification(item, is_missed=True)

        return missed

    def _dispatch_notification(self, item: ReminderItem, is_missed: bool = False) -> None:
        """Dispatches desktop popup and optional voice notice."""
        prefix = "Missed Reminder" if is_missed else "JARVIS Reminder"
        display_text = f"[{prefix}] {item.message}"
        logger.info(f"[ReminderScheduler] Triggering notification: {display_text}")

        # 1. Windows Shell Popup (safe non-blocking notification)
        try:
            import win32com.client
            shell = win32com.client.Dispatch("WScript.Shell")
            shell.Popup(item.message, 10, prefix, 0x40)
        except Exception:
            pass

        # 2. System Beep Alert
        try:
            import winsound
            winsound.Beep(1000, 250)
        except Exception:
            pass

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
            if self._running:
                return
            self._running = True
            self._worker_thread = threading.Thread(
                target=self._scheduler_loop,
                daemon=True,
                name="JARVIS_Reminder_Worker"
            )
            self._worker_thread.start()
            logger.info("[ReminderScheduler] Background scheduler thread started.")

    def stop(self) -> None:
        """Stops background scheduler."""
        with self._lock:
            self._running = False
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=1.0)
        self._worker_thread = None

    def _scheduler_loop(self) -> None:
        while self._running:
            try:
                self.check_and_trigger_due_reminders()
            except Exception as ex:
                logger.debug(f"[ReminderScheduler] Check error (contained): {ex}")
            time.sleep(self.check_interval_sec)


def get_reminder_scheduler() -> ReminderScheduler:
    return ReminderScheduler()
