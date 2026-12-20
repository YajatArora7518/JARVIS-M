"""agent/standing_agents.py
Configurable Persistent Standing Agents for J.A.R.V.I.S Productivity OS.

9 built-in Standing Agents:
  - college         : SNU timetable, attendance & portal sync monitor
  - morning_briefing: Daily agenda, deadlines & priority unread summary
  - mail            : Mail triage, unanswered alerts & Reply Studio draft proposals
  - study           : Exam/assignment preparation & revision plan proposals
  - calendar        : Upcoming schedule & conflict watchdog
  - research        : Saved research watch & source-cited briefing frames
  - developer       : Repo & local test status observer
  - system_health   : CPU / RAM / battery / voice health observer
  - stock_market    : Read-only NSE/BSE/Global watchlist & alert monitor

Safety & Reliability:
- Respects configurable quiet hours (default 22:00-07:00 IST) unless manual/bypass.
- Enforces retry ceilings (max_retries) to avoid infinite failure loops.
- Persists runtime state to JSON; interrupted RUNNING states recover cleanly on boot.
- Strictly prohibited from sending external emails or messages autonomously:
  may only notify, update Frames, or stage drafts in core.outbox.
"""

from __future__ import annotations

import datetime as dt
import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core.frame_engine import FrameEngine, FrameType, get_frame_engine
from core.outbox import OutboxQueue, get_outbox_queue
from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root

logger = logging.getLogger("JARVIS.StandingAgents")

BRIEFING_FRESH_CACHE_SECONDS = 15 * 60


class AgentStatus(str, Enum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    DEFERRED_QUIET = "DEFERRED_QUIET"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


DEFAULT_AGENT_SPECS: List[Dict[str, Any]] = [
    {
        "agent_id": "college",
        "name": "College Agent",
        "description": "Monitors SNU schedule, assignments, and official attendance freshness.",
        "interval_sec": 3600,
    },
    {
        "agent_id": "morning_briefing",
        "name": "Morning Briefing Agent",
        "description": "Prepares daily agenda, upcoming classes, and priority unread mail digest.",
        "interval_sec": 21600,
    },
    {
        "agent_id": "mail",
        "name": "Mail Agent",
        "description": "Detects unanswered threads, extracts deadlines, and stages Outbox drafts.",
        "interval_sec": 1800,
    },
    {
        "agent_id": "study",
        "name": "Study Agent",
        "description": "Tracks study deadlines and updates academic revision plans.",
        "interval_sec": 7200,
    },
    {
        "agent_id": "calendar",
        "name": "Calendar Agent",
        "description": "Scans upcoming events for scheduling conflicts.",
        "interval_sec": 1800,
    },
    {
        "agent_id": "research",
        "name": "Research Agent",
        "description": "Maintains saved research watch topics into cited Report frames.",
        "interval_sec": 14400,
    },
    {
        "agent_id": "developer",
        "name": "Developer Agent",
        "description": "Tracks GitHub / workspace repo status cleanly in read-only mode.",
        "interval_sec": 3600,
    },
    {
        "agent_id": "system_health",
        "name": "System Health Agent",
        "description": "Monitors voice health, disk/memory/battery metrics into System Health frame.",
        "interval_sec": 900,
    },
    {
        "agent_id": "stock_market",
        "name": "Stock Market Agent",
        "description": "Monitors configured watchlist alerts in read-only mode.",
        "interval_sec": 900,
    },
]


@dataclass
class StandingAgentConfig:
    agent_id: str
    name: str
    description: str
    enabled: bool = True
    state: str = AgentStatus.IDLE.value
    interval_sec: int = 3600
    quiet_start_hour: int = 22
    quiet_end_hour: int = 7
    max_retries: int = 3
    retry_count: int = 0
    last_run_at: Optional[float] = None
    next_run_at: Optional[float] = None
    last_outcome: str = ""
    last_error: Optional[str] = None
    run_count: int = 0
    history: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "name": self.name,
            "description": self.description,
            "enabled": self.enabled,
            "state": self.state,
            "interval_sec": self.interval_sec,
            "quiet_start_hour": self.quiet_start_hour,
            "quiet_end_hour": self.quiet_end_hour,
            "max_retries": self.max_retries,
            "retry_count": self.retry_count,
            "last_run_at": self.last_run_at,
            "next_run_at": self.next_run_at,
            "last_outcome": self.last_outcome,
            "last_error": self.last_error,
            "run_count": self.run_count,
            "history": list(self.history[-15:]),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StandingAgentConfig":
        return cls(
            agent_id=str(data.get("agent_id", "")),
            name=str(data.get("name", "")),
            description=str(data.get("description", "")),
            enabled=bool(data.get("enabled", True)),
            state=str(data.get("state", AgentStatus.IDLE.value)),
            interval_sec=max(60, int(data.get("interval_sec", 3600))),
            quiet_start_hour=int(data.get("quiet_start_hour", 22)),
            quiet_end_hour=int(data.get("quiet_end_hour", 7)),
            max_retries=max(1, int(data.get("max_retries", 3))),
            retry_count=int(data.get("retry_count", 0)),
            last_run_at=data.get("last_run_at"),
            next_run_at=data.get("next_run_at"),
            last_outcome=str(data.get("last_outcome", "")),
            last_error=data.get("last_error"),
            run_count=int(data.get("run_count", 0)),
            history=list(data.get("history") or []),
        )


def _agents_store_path(storage_path: Optional[Path] = None) -> Path:
    if storage_path is not None:
        return Path(storage_path)
    return profile_root() / "agents" / "standing_agents.json"


def _ist_now(now_dt: Optional[dt.datetime] = None) -> dt.datetime:
    if now_dt is not None:
        return now_dt
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    return dt.datetime.now(ist)


def _in_quiet_hours(hour: int, start_hour: int, end_hour: int) -> bool:
    if start_hour == end_hour:
        return False
    if start_hour > end_hour:
        return hour >= start_hour or hour < end_hour
    return start_hour <= hour < end_hour


class StandingAgentManager:
    """Manages persistent lifecycle, recovery, and safe execution of Standing Agents."""

    def __init__(
        self,
        storage_path: Optional[Path] = None,
        *,
        frame_engine: Optional[FrameEngine] = None,
        outbox: Optional[OutboxQueue] = None,
    ):
        self._explicit_path = Path(storage_path) if storage_path is not None else None
        self._frame_engine = frame_engine
        self._outbox = outbox
        self._lock = threading.RLock()
        self._handlers: Dict[str, Callable[[StandingAgentConfig], Dict[str, Any]]] = {}
        self._register_default_handlers()
        self.recover_on_startup()

    @property
    def storage_path(self) -> Path:
        return _agents_store_path(self._explicit_path)

    @property
    def frame_engine(self) -> FrameEngine:
        return self._frame_engine or get_frame_engine()

    @property
    def outbox(self) -> OutboxQueue:
        return self._outbox or get_outbox_queue()

    def _load(self) -> Dict[str, StandingAgentConfig]:
        raw = safe_read_json(self.storage_path, default={}) or {}
        entries = raw.get("agents", []) if isinstance(raw, dict) else []
        deleted_ids = set(raw.get("deleted_ids", []) if isinstance(raw, dict) else [])
        loaded: Dict[str, StandingAgentConfig] = {}
        for item in entries:
            if isinstance(item, dict) and item.get("agent_id"):
                cfg = StandingAgentConfig.from_dict(item)
                if cfg.agent_id not in deleted_ids:
                    loaded[cfg.agent_id] = cfg
        for spec in DEFAULT_AGENT_SPECS:
            aid = spec["agent_id"]
            if aid not in loaded and aid not in deleted_ids:
                loaded[aid] = StandingAgentConfig(
                    agent_id=aid,
                    name=spec["name"],
                    description=spec["description"],
                    interval_sec=spec["interval_sec"],
                )
        return loaded

    def _save(self, agents: Dict[str, StandingAgentConfig], *, deleted_ids: Optional[List[str]] = None) -> None:
        if deleted_ids is None:
            raw = safe_read_json(self.storage_path, default={}) or {}
            deleted_ids = list(raw.get("deleted_ids", []) if isinstance(raw, dict) else [])
        atomic_write_json(
            self.storage_path,
            {
                "version": 1,
                "updated_at": time.time(),
                "deleted_ids": deleted_ids,
                "agents": [a.to_dict() for a in agents.values()],
            },
        )

    def recover_on_startup(self) -> List[str]:
        """Recovers any RUNNING agents left behind by a crash into IDLE cleanly."""
        recovered: List[str] = []
        with self._lock:
            agents = self._load()
            for aid, agent in agents.items():
                if agent.state == AgentStatus.RUNNING.value:
                    agent.state = AgentStatus.IDLE.value
                    agent.last_error = "Interrupted during previous session; recovered safely."
                    recovered.append(aid)
            self._save(agents)
        return recovered

    def register_handler(self, agent_id: str, fn: Callable[[StandingAgentConfig], Dict[str, Any]]) -> None:
        with self._lock:
            self._handlers[agent_id] = fn

    def _register_default_handlers(self) -> None:
        self._handlers["college"] = self._run_college_agent
        self._handlers["morning_briefing"] = self._run_morning_briefing
        self._handlers["mail"] = self._run_mail_agent
        self._handlers["study"] = self._run_study_agent
        self._handlers["calendar"] = self._run_calendar_agent
        self._handlers["research"] = self._run_research_agent
        self._handlers["developer"] = self._run_developer_agent
        self._handlers["system_health"] = self._run_system_health_agent
        self._handlers["stock_market"] = self._run_stock_market_agent

    def list_agents(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [a.to_dict() for a in self._load().values()]

    def get_agent(self, agent_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            a = self._load().get(agent_id)
            return a.to_dict() if a else None

    def pause_agent(self, agent_id: str) -> Dict[str, Any]:
        with self._lock:
            agents = self._load()
            agent = agents.get(agent_id)
            if not agent:
                raise KeyError(f"Unknown standing agent: {agent_id}")
            agent.enabled = False
            agent.state = AgentStatus.PAUSED.value
            self._save(agents)
            return agent.to_dict()

    def resume_agent(self, agent_id: str) -> Dict[str, Any]:
        with self._lock:
            agents = self._load()
            agent = agents.get(agent_id)
            if not agent:
                raise KeyError(f"Unknown standing agent: {agent_id}")
            agent.enabled = True
            agent.state = AgentStatus.IDLE.value
            agent.retry_count = 0
            agent.last_error = None
            self._save(agents)
            return agent.to_dict()

    def cancel_agent(self, agent_id: str) -> Dict[str, Any]:
        with self._lock:
            agents = self._load()
            agent = agents.get(agent_id)
            if not agent:
                raise KeyError(f"Unknown standing agent: {agent_id}")
            agent.enabled = False
            agent.state = AgentStatus.CANCELLED.value
            self._save(agents)
            return agent.to_dict()

    def configure_agent(
        self,
        agent_id: str,
        *,
        name: Optional[str] = None,
        description: Optional[str] = None,
        interval_sec: Optional[int] = None,
        quiet_start_hour: Optional[int] = None,
        quiet_end_hour: Optional[int] = None,
        max_retries: Optional[int] = None,
        enabled: Optional[bool] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            agents = self._load()
            agent = agents.get(agent_id)
            if not agent:
                raise KeyError(f"Unknown standing agent: {agent_id}")
            if name is not None and name.strip():
                agent.name = name.strip()
            if description is not None:
                agent.description = description.strip()
            if interval_sec is not None:
                agent.interval_sec = max(60, int(interval_sec))
            if quiet_start_hour is not None:
                agent.quiet_start_hour = max(0, min(23, int(quiet_start_hour)))
            if quiet_end_hour is not None:
                agent.quiet_end_hour = max(0, min(23, int(quiet_end_hour)))
            if max_retries is not None:
                agent.max_retries = max(1, int(max_retries))
            if enabled is not None:
                agent.enabled = bool(enabled)
                if not agent.enabled:
                    agent.state = AgentStatus.PAUSED.value
                elif agent.state == AgentStatus.PAUSED.value:
                    agent.state = AgentStatus.IDLE.value
            self._save(agents)
            return agent.to_dict()

    def create_agent(
        self,
        name: str,
        description: str = "",
        *,
        interval_sec: int = 3600,
        quiet_start_hour: int = 22,
        quiet_end_hour: int = 7,
        max_retries: int = 3,
    ) -> Dict[str, Any]:
        import uuid
        with self._lock:
            agents = self._load()
            clean_name = str(name or "Custom Agent").strip()
            aid = f"custom_{uuid.uuid4().hex[:8]}"
            cfg = StandingAgentConfig(
                agent_id=aid,
                name=clean_name,
                description=str(description or f"Scheduled task for {clean_name}").strip(),
                interval_sec=max(60, int(interval_sec)),
                quiet_start_hour=max(0, min(23, int(quiet_start_hour))),
                quiet_end_hour=max(0, min(23, int(quiet_end_hour))),
                max_retries=max(1, int(max_retries)),
            )
            agents[aid] = cfg
            self._save(agents)
            return cfg.to_dict()

    def delete_agent(self, agent_id: str) -> bool:
        with self._lock:
            raw = safe_read_json(self.storage_path, default={}) or {}
            deleted = set(raw.get("deleted_ids", []) if isinstance(raw, dict) else [])
            agents = self._load()
            if agent_id not in agents:
                return False
            del agents[agent_id]
            if any(s["agent_id"] == agent_id for s in DEFAULT_AGENT_SPECS):
                deleted.add(agent_id)
            self._save(agents, deleted_ids=sorted(deleted))
            return True

    def run_due(
        self,
        *,
        now_ts: Optional[float] = None,
        now_dt: Optional[dt.datetime] = None,
        max_agents: int = 1,
    ) -> List[Dict[str, Any]]:
        """Run overdue enabled agents serially from the existing background loop."""
        current_ts = time.time() if now_ts is None else float(now_ts)
        local_now = _ist_now(now_dt)
        due_ids: List[str] = []
        changed = False
        with self._lock:
            agents = self._load()
            for agent in agents.values():
                if agent.next_run_at is None:
                    agent.next_run_at = current_ts + agent.interval_sec
                    changed = True
                    continue
                if (
                    not agent.enabled
                    or agent.state not in (AgentStatus.IDLE.value, AgentStatus.DEFERRED_QUIET.value)
                    or agent.next_run_at > current_ts
                    or agent.retry_count >= agent.max_retries
                    or _in_quiet_hours(local_now.hour, agent.quiet_start_hour, agent.quiet_end_hour)
                ):
                    continue
                due_ids.append(agent.agent_id)
            if changed:
                self._save(agents)

        results: List[Dict[str, Any]] = []
        for agent_id in due_ids[:max(1, int(max_agents))]:
            result = self.run_now(
                agent_id,
                now_dt=local_now,
                bypass_quiet=False,
                manual=False,
            )
            if result.get("executed"):
                results.append(result)
        return results

    def run_now(
        self,
        agent_id: str,
        *,
        now_dt: Optional[dt.datetime] = None,
        bypass_quiet: bool = False,
        manual: bool = True,
    ) -> Dict[str, Any]:
        """Executes one bounded standing agent pass while respecting quiet hours & retry caps."""
        from core.smoke_isolation import active
        if active():
            return {"executed":False,"status":"DISABLED"}
        with self._lock:
            agents = self._load()
            agent = agents.get(agent_id)
            if not agent:
                raise KeyError(f"Unknown standing agent: {agent_id}")
            if not manual and (not agent.enabled or agent.state in (AgentStatus.PAUSED.value, AgentStatus.CANCELLED.value)):
                return {"executed": False, "status": agent.state, "agent": agent.to_dict()}
            if agent.state == AgentStatus.RUNNING.value:
                return {"executed": False, "status": AgentStatus.RUNNING.value, "agent": agent.to_dict()}

            local_now = _ist_now(now_dt)
            if not bypass_quiet and _in_quiet_hours(local_now.hour, agent.quiet_start_hour, agent.quiet_end_hour):
                agent.state = AgentStatus.DEFERRED_QUIET.value
                agent.last_outcome = f"Deferred due to quiet hours ({agent.quiet_start_hour:02d}:00-{agent.quiet_end_hour:02d}:00)."
                agents[agent_id] = agent
                self._save(agents)
                return {"executed": False, "status": AgentStatus.DEFERRED_QUIET.value, "agent": agent.to_dict()}

            if agent.retry_count >= agent.max_retries and not manual:
                agent.state = AgentStatus.FAILED.value
                agent.last_error = f"Retry ceiling ({agent.max_retries}) reached; paused until user resumes."
                agents[agent_id] = agent
                self._save(agents)
                return {"executed": False, "status": AgentStatus.FAILED.value, "agent": agent.to_dict()}

            agent.state = AgentStatus.RUNNING.value
            agents[agent_id] = agent
            self._save(agents)
            handler = self._handlers.get(agent_id)

        try:
            outcome = handler(agent) if handler else {"success": True, "summary": "Completed no-op pass."}
            ok = bool(outcome.get("success", True))
        except Exception as exc:
            outcome = {"success": False, "error": str(exc)}
            ok = False

        with self._lock:
            agents = self._load()
            latest = agents[agent_id]
            ts = time.time()
            latest.last_run_at = ts
            latest.run_count += 1
            if ok:
                latest.retry_count = 0
                latest.last_error = None
                latest.state = AgentStatus.IDLE.value
                latest.last_outcome = str(outcome.get("summary") or "Completed cleanly.")
                latest.next_run_at = ts + latest.interval_sec
            else:
                latest.retry_count += 1
                latest.last_error = str(outcome.get("error") or "Standing agent pass failed")
                latest.last_outcome = latest.last_error
                latest.state = (
                    AgentStatus.FAILED.value if latest.retry_count >= latest.max_retries else AgentStatus.IDLE.value
                )
                retry_delay = min(latest.interval_sec, 60 * (2 ** min(latest.retry_count - 1, 6)))
                latest.next_run_at = ts + retry_delay
            latest.history.append({
                "timestamp": ts,
                "success": ok,
                "summary": latest.last_outcome[:200],
            })
            latest.history = latest.history[-15:]
            agents[agent_id] = latest
            self._save(agents)
            return {
                "executed": True,
                "success": ok,
                "auto_sent": False,
                "outcome": outcome,
                "agent": latest.to_dict(),
            }

    # --- Built-in Safe Read/Notify/Draft Handlers ---
    def _run_college_agent(self, _cfg: StandingAgentConfig) -> Dict[str, Any]:
        from actions.college_erp import snu_erp_sync
        status = snu_erp_sync.get_attendance_with_provenance()
        frame = self.frame_engine.create_frame(
            FrameType.COLLEGE_ERP.value,
            title="SNU Academic Intelligence",
            subtitle=f"Provenance: {status['provenance']}",
            payload=status,
            source_provenance=status["provenance"],
            frame_id="frm_college_erp",
        )
        return {"success": True, "summary": f"College status checked ({status['provenance']}).", "frame_id": frame.frame_id}

    def _run_morning_briefing(self, _cfg: StandingAgentConfig) -> Dict[str, Any]:
        def collect_calendar() -> Dict[str, Any]:
            from core.calendar_engine import get_calendar_engine

            engine = get_calendar_engine()
            events = engine.list_agenda(view="day")
            try:
                sync_status = engine.sync_google_calendars(account_filter="all", days_ahead=1)
            except Exception as exc:
                logger.exception("Morning briefing calendar sync failed")
                sync_status = {"status": "UNAVAILABLE", "error": str(exc)}
            return {
                "data": {"events": events, "sync_status": sync_status},
                "storage_path": engine.storage_path,
            }

        def collect_email() -> Dict[str, Any]:
            from core.mail_intelligence import get_mail_engine
            from core.proactive_intelligence import analyze_important_mails

            engine = get_mail_engine()
            try:
                sync_status = engine.sync_live_accounts()
            except Exception as exc:
                logger.exception("Morning briefing mail sync failed")
                sync_status = {"status": "UNAVAILABLE", "error": str(exc)}
            return {
                "data": {
                    "unread": engine.list_folder("unread", limit=10),
                    "important": analyze_important_mails("all", limit=10),
                    "awaiting_reply": engine.detect_unanswered()[:10],
                    "sync_status": sync_status,
                },
                "storage_path": engine.storage_path,
            }

        def collect_academic() -> Dict[str, Any]:
            from actions.college_mode import COLLEGE_CONFIG_PATH
            from actions.college_erp import snu_erp_sync
            from core.proactive_intelligence import get_academic_snapshot

            snapshot = get_academic_snapshot()
            snapshot["attendance_risks"] = snu_erp_sync.check_attendance_risk()
            return {
                "data": snapshot,
                "storage_path": COLLEGE_CONFIG_PATH,
            }

        def collect_tasks_and_reminders() -> Dict[str, Any]:
            from agent.task_manager import default_task_manager
            from core.reminder_scheduler import get_reminder_scheduler

            tasks = default_task_manager.get_pending_tasks()
            reminders = get_reminder_scheduler().list_reminders()
            return {
                "data": {
                    "tasks": [task.to_dict() for task in tasks],
                    "reminders": [reminder.to_dict() for reminder in reminders],
                }
            }

        def collect_stocks() -> Dict[str, Any]:
            from actions.stock_market import stock_market_engine

            return {
                "data": {
                    "watchlist": stock_market_engine.get_watchlist(),
                    "alerts": stock_market_engine.check_alerts(),
                }
            }

        def collect_weather() -> Dict[str, Any]:
            from core.morning_briefing import fetch_structured_weather, load_briefing_config
            bcfg = load_briefing_config()
            w = fetch_structured_weather(
                city=str(bcfg.get("weather_city") or "Greater Noida"),
                lat=float(bcfg.get("weather_lat") or 28.4744),
                lon=float(bcfg.get("weather_lon") or 77.5040),
            )
            if w.get("status") != "OK":
                raise RuntimeError(w.get("error") or "Weather unavailable")
            return {"data": w}

        def collect_news() -> Dict[str, Any]:
            from core.morning_briefing import fetch_structured_news, load_briefing_config
            bcfg = load_briefing_config()
            n = fetch_structured_news(bcfg.get("news_feeds"))
            if n.get("status") != "OK":
                raise RuntimeError(n.get("error") or f"News {n.get('status', 'unavailable')}")
            return {"data": n}

        collectors = {
            "calendar": collect_calendar,
            "email": collect_email,
            "academic": collect_academic,
            "tasks_and_reminders": collect_tasks_and_reminders,
            "stocks": collect_stocks,
            "weather": collect_weather,
            "news": collect_news,
        }
        sources: Dict[str, Dict[str, Any]] = {}
        task_id = f"morning-briefing-{uuid.uuid4().hex}"
        from core.activity_events import ActivityEventType, get_activity_event_bus

        event_bus = get_activity_event_bus()
        event_bus.emit(
            ActivityEventType.DATA_FETCHING,
            task_id,
            app_key="morning_briefing",
            message="Collecting morning briefing sources",
        )

        def collect_source(name: str, collector: Callable[[], Dict[str, Any]]) -> Dict[str, Any]:
            retrieved_at = time.time()
            try:
                result = collector()
                storage_path = result.pop("storage_path", None)
                source: Dict[str, Any] = {
                    "status": "AVAILABLE",
                    "retrieved_at": dt.datetime.fromtimestamp(
                        retrieved_at, dt.timezone.utc
                    ).astimezone().isoformat(timespec="seconds"),
                    "freshness": "upstream_timestamp_unavailable",
                    **result,
                }
                if storage_path is not None:
                    try:
                        modified_at = Path(storage_path).stat().st_mtime
                        age_seconds = max(0, int(retrieved_at - modified_at))
                        source["cache_updated_at"] = dt.datetime.fromtimestamp(
                            modified_at, dt.timezone.utc
                        ).astimezone().isoformat(timespec="seconds")
                        source["cache_age_seconds"] = age_seconds
                        source["freshness"] = (
                            "fresh_cache"
                            if age_seconds <= BRIEFING_FRESH_CACHE_SECONDS
                            else "cached"
                        )
                    except OSError:
                        source["freshness"] = "cache_timestamp_unavailable"
                return source
            except Exception as exc:
                logger.exception("Morning briefing source %s failed", name)
                return {
                    "status": "UNAVAILABLE",
                    "retrieved_at": dt.datetime.fromtimestamp(
                        retrieved_at, dt.timezone.utc
                    ).astimezone().isoformat(timespec="seconds"),
                    "freshness": "unknown",
                    "error": str(exc),
                }

        with ThreadPoolExecutor(max_workers=len(collectors), thread_name_prefix="JarvisBriefing") as pool:
            futures = {
                pool.submit(collect_source, name, collector): name
                for name, collector in collectors.items()
            }
            for future in as_completed(futures):
                name = futures[future]
                sources[name] = future.result()

        def source_data(name: str) -> Dict[str, Any]:
            source = sources.get(name, {})
            data = source.get("data")
            return data if source.get("status") == "AVAILABLE" and isinstance(data, dict) else {}

        clauses: List[str] = []
        calendar = source_data("calendar")
        if calendar:
            clauses.append(f"{len(calendar.get('events', []))} calendar event(s)")
        else:
            clauses.append("calendar unavailable")

        email = source_data("email")
        if email:
            clauses.append(
                f"{len(email.get('unread', []))} unread, "
                f"{len(email.get('important', []))} important, "
                f"{len(email.get('awaiting_reply', []))} awaiting replies"
            )
        else:
            clauses.append("email unavailable")

        academic = source_data("academic")
        if academic:
            clauses.append(
                f"{len(academic.get('today_classes', []))} class(es), "
                f"{len(academic.get('upcoming_deadlines', []))} deadline(s), "
                f"{len(academic.get('upcoming_exams_quizzes', []))} exam/quiz alert(s)"
            )
            attendance = academic.get("attendance_risks") or {}
            if attendance.get("provenance") == "UNAVAILABLE":
                clauses.append("attendance status unavailable")
            else:
                clauses.append(
                    f"{len(attendance.get('at_risk_courses', []))} attendance shortage warning(s)"
                )
        else:
            clauses.append("academic data unavailable")

        tasks = source_data("tasks_and_reminders")
        if tasks:
            clauses.append(
                f"{len(tasks.get('tasks', []))} pending task(s), "
                f"{len(tasks.get('reminders', []))} reminder(s)"
            )
        else:
            clauses.append("tasks and reminders unavailable")

        stocks = source_data("stocks")
        if stocks:
            clauses.append(f"{len(stocks.get('watchlist', []))} watched stock(s)")
        else:
            clauses.append("stock data unavailable")

        weather = source_data("weather")
        if weather and weather.get("temp_c") is not None:
            clauses.append(f"{weather.get('city', 'weather')} {weather['temp_c']}°C ({weather.get('condition', '')})")
        else:
            clauses.append("weather unavailable")

        news = source_data("news")
        if news and news.get("items"):
            clauses.append(f"{len(news['items'])} news headline(s)")
        else:
            clauses.append("news unavailable")
        summary = "Morning Briefing: " + "; ".join(clauses) + "."
        successful_sources = sum(1 for source in sources.values() if source["status"] == "AVAILABLE")

        try:
            frame = self.frame_engine.create_frame(
                FrameType.REPORT.value,
                title="Morning Briefing",
                subtitle=summary,
                payload={"sources": sources},
                source_provenance="USER_REPORTED",
                frame_id="frm_morning_briefing",
            )
        except Exception:
            event_bus.emit(
                ActivityEventType.TASK_FAILED,
                task_id,
                app_key="morning_briefing",
                message="Could not create the morning briefing panel",
            )
            raise
        event_bus.emit(
            ActivityEventType.TASK_COMPLETED if successful_sources else ActivityEventType.TASK_FAILED,
            task_id,
            app_key="morning_briefing",
            message=summary,
            data={"successful_sources": successful_sources, "source_count": len(collectors)},
        )
        return {
            "success": successful_sources > 0,
            "summary": summary,
            "frame_id": frame.frame_id,
            "sources": sources,
        }

    def _run_mail_agent(self, _cfg: StandingAgentConfig) -> Dict[str, Any]:
        from core.mail_intelligence import get_mail_engine
        engine = get_mail_engine()
        unanswered = engine.detect_unanswered()
        summary = f"Mail check: {len(unanswered)} unanswered message(s) awaiting reply draft."
        frame = self.frame_engine.create_frame(
            FrameType.MAIL_INBOX.value,
            title="Mail Triage",
            subtitle=summary,
            payload={"unanswered": unanswered[:10]},
            source_provenance="USER_REPORTED",
            frame_id="frm_mail_inbox",
        )
        return {"success": True, "summary": summary, "frame_id": frame.frame_id}

    def _run_study_agent(self, _cfg: StandingAgentConfig) -> Dict[str, Any]:
        from actions.college_mode import load_college_config
        cfg = load_college_config()
        pending = [a for a in cfg.get("assignments", []) if str(a.get("status", "")).lower() != "completed"]
        summary = f"Study watch: {len(pending)} pending assignment(s)."
        frame = self.frame_engine.create_frame(
            FrameType.TODO.value,
            title="Study & Deadlines",
            subtitle=summary,
            payload={"pending_assignments": pending},
            source_provenance="USER_REPORTED",
            frame_id="frm_study_deadlines",
        )
        return {"success": True, "summary": summary, "frame_id": frame.frame_id}

    def _run_calendar_agent(self, _cfg: StandingAgentConfig) -> Dict[str, Any]:
        from core.calendar_engine import get_calendar_engine
        agenda = get_calendar_engine().list_agenda(view="week")
        summary = f"Calendar check: {len(agenda)} event(s) this week."
        frame = self.frame_engine.create_frame(
            FrameType.CALENDAR.value,
            title="Weekly Calendar",
            subtitle=summary,
            payload={"events": agenda},
            source_provenance="USER_REPORTED",
            frame_id="frm_calendar",
        )
        return {"success": True, "summary": summary, "frame_id": frame.frame_id}

    def _run_research_agent(self, _cfg: StandingAgentConfig) -> Dict[str, Any]:
        from core.research_agent import get_research_agent
        ra = get_research_agent()
        hist = ra.list_history(limit=5)
        cached_files = len((ra._index or {}).get("files") or {})
        summary = f"Research watch: {cached_files} authorized doc(s) indexed, {len(hist)} recent research query(ies)."
        frame = self.frame_engine.create_frame(
            FrameType.REPORT.value,
            title="Deep Research Watch",
            subtitle=summary,
            payload={"cached_files": cached_files, "recent_history": hist},
            source_provenance="USER_REPORTED",
            frame_id="frm_research_watch",
        )
        return {"success": True, "summary": summary, "frame_id": frame.frame_id, "cached_files": cached_files}

    def _run_developer_agent(self, _cfg: StandingAgentConfig) -> Dict[str, Any]:
        from core.connectors import default_connector_registry
        from core.coding_workspace import get_coding_workspace
        gh = default_connector_registry.get("github")
        gh_status = gh.get_status().value if gh else "NOT_CONFIGURED"
        snap = get_coding_workspace().inspect_repo()
        changed = snap.get("changed_files") or []
        summary = f"Developer watch: branch={snap.get('branch', 'unknown')}, modified={len(changed)}, GitHub={gh_status}."
        frame = self.frame_engine.create_frame(
            FrameType.CODE_DIFF.value,
            title="Repository & Dev Watch",
            subtitle=summary,
            payload={"branch": snap.get("branch"), "changed_files": changed[:25], "github": gh_status},
            source_provenance="OFFICIAL_VERIFIED",
            frame_id="frm_dev_watch",
        )
        return {"success": True, "summary": summary, "frame_id": frame.frame_id, "modified_count": len(changed)}

    def _probe_system_metrics(self) -> Dict[str, Any]:
        import os
        import shutil
        import subprocess
        sys_metrics: Dict[str, Any] = {}
        try:
            import psutil
            sys_metrics["cpu_pct"] = psutil.cpu_percent(interval=None)
            vm = psutil.virtual_memory()
            sys_metrics["ram_pct"] = vm.percent
            sys_metrics["ram_used_mb"] = round(vm.used / (1024 * 1024))
            sys_metrics["ram_total_mb"] = round(vm.total / (1024 * 1024))
            try:
                du = psutil.disk_usage(str(Path(__file__).resolve().parent.parent))
                sys_metrics["disk_pct"] = du.percent
                sys_metrics["disk_free_gb"] = round(du.free / (1024 ** 3), 2)
            except Exception:
                pass
            try:
                bat = psutil.sensors_battery()
                if bat is not None:
                    sys_metrics["battery_pct"] = round(float(bat.percent), 1)
                    sys_metrics["battery_plugged"] = bool(bat.power_plugged)
            except Exception:
                pass
        except Exception:
            pass
        try:
            from core.ollama_provider import get_available_ollama_models, is_ollama_available
            sys_metrics["ollama_available"] = bool(is_ollama_available())
            if sys_metrics["ollama_available"]:
                sys_metrics["ollama_models"] = get_available_ollama_models()[:8]
        except Exception:
            sys_metrics["ollama_available"] = False
        if "PHASE1_GIT_LINEAGE" not in os.environ and shutil.which("nvidia-smi"):
            try:
                res = subprocess.run(
                    ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,utilization.gpu", "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=2, check=False,
                )
                if res.returncode == 0 and res.stdout.strip():
                    gpus = []
                    for line in res.stdout.strip().splitlines()[:2]:
                        parts = [p.strip() for p in line.split(",")]
                        if len(parts) >= 4:
                            gpus.append({
                                "name": parts[0],
                                "vram_used_mb": int(float(parts[1])) if parts[1].replace(".", "", 1).isdigit() else parts[1],
                                "vram_total_mb": int(float(parts[2])) if parts[2].replace(".", "", 1).isdigit() else parts[2],
                                "gpu_util_pct": int(float(parts[3])) if parts[3].replace(".", "", 1).isdigit() else parts[3],
                            })
                    if gpus:
                        sys_metrics["gpus"] = gpus
            except Exception:
                pass
        return sys_metrics

    def _run_system_health_agent(self, _cfg: StandingAgentConfig) -> Dict[str, Any]:
        health_path = Path(__file__).resolve().parent.parent / "scratch" / "voice_health.json"
        vh = safe_read_json(health_path, default={}) or {}
        sys_metrics = self._probe_system_metrics()
        gpu_tag = ""
        if sys_metrics.get("gpus"):
            g0 = sys_metrics["gpus"][0]
            gpu_tag = f" · GPU VRAM {g0.get('vram_used_mb')}/{g0.get('vram_total_mb')}MB"
        frame = self.frame_engine.create_frame(
            FrameType.SYSTEM_HEALTH.value,
            title="System & Integration Health",
            subtitle=f"CPU {sys_metrics.get('cpu_pct', '—')}% · RAM {sys_metrics.get('ram_pct', '—')}%{gpu_tag} · Ollama={'UP' if sys_metrics.get('ollama_available') else 'DOWN'}",
            payload={"voice_health": vh, "system": sys_metrics},
            source_provenance="OFFICIAL_VERIFIED",
            frame_id="frm_system_health",
        )
        return {"success": True, "summary": "System & Integration Health updated.", "frame_id": frame.frame_id, "system": sys_metrics}

    def _run_stock_market_agent(self, _cfg: StandingAgentConfig) -> Dict[str, Any]:
        from actions.stock_market import stock_market_engine
        alerts = stock_market_engine.check_alerts()
        triggered = alerts if isinstance(alerts, list) else (alerts.get("triggered", []) if isinstance(alerts, dict) else [])
        wl = stock_market_engine.get_watchlist() if hasattr(stock_market_engine, "get_watchlist") else []
        self.frame_engine.create_frame(
            FrameType.STOCK_MARKET.value,
            title="Watchlist & Alerts (Read-Only)",
            subtitle=f"{len(wl)} watched symbol(s) · {len(triggered)} triggered",
            payload={"watchlist": wl, "alerts": alerts, "read_only": True},
            source_provenance="OFFICIAL_VERIFIED",
            frame_id="frm_stock_watchlist",
        )
        return {"success": True, "summary": f"Stock Market alerts checked ({len(triggered)} triggered)."}

    def list_hermes_30_capabilities(self) -> List[Dict[str, Any]]:
        """Return all 30 Hermes automation capabilities mapped onto existing standing agents."""
        agents = {a["agent_id"]: a for a in self.list_agents()}
        out: List[Dict[str, Any]] = []
        for idx, (cid, name, cat, host_agent) in enumerate(HERMES_30_CAPABILITIES, 1):
            ag = agents.get(host_agent, {})
            out.append({
                "index": idx,
                "capability_id": cid,
                "name": name,
                "category": cat,
                "host_agent": host_agent,
                "enabled": bool(ag.get("enabled", False)),
                "schedule_sec": ag.get("interval_sec", 3600),
                "last_run_at": ag.get("last_run_at"),
                "next_run_at": ag.get("next_run_at"),
                "history_count": len(ag.get("history") or []),
                "quiet_hours": f"{ag.get('quiet_start_hour', 22)}:00-{ag.get('quiet_end_hour', 7)}:00",
            })
        return out

    def run_hermes_capability(self, capability_id: str, *, bypass_quiet: bool = True) -> Dict[str, Any]:
        """Execute any of the 30 Hermes automation capabilities via its host standing agent."""
        cap_map = {cid: (name, cat, host) for cid, name, cat, host in HERMES_30_CAPABILITIES}
        if capability_id not in cap_map:
            raise KeyError(f"Unknown Hermes capability: {capability_id}")
        name, cat, host = cap_map[capability_id]
        academic_categories = {
            "college_important_email_monitor": None,
            "quiz_announcement_monitor": "quizzes",
            "assignment_deadline_monitor": "assignments",
            "examination_announcement_monitor": "exams",
            "seating_arrangement_monitor": "seating",
            "timetable_change_monitor": "schedule_changes",
            "lecture_material_monitor": "materials",
            "academic_deadline_summary": None,
        }
        if capability_id == "authorized_document_update_monitor":
            from core.research_agent import get_research_agent
            outcome = get_research_agent().indexed_document_changes()
            return {"success": outcome["status"] == "INDEX_SNAPSHOT", "capability_id": capability_id,
                    "name": name, "category": cat, "host_agent": host, "outcome": outcome}
        if capability_id == "upcoming_class_reminder":
            from actions.college_mode import get_kolkata_now
            from actions.college_schedule import ScheduleStore
            now = get_kolkata_now()
            store = ScheduleStore()
            today_name = now.strftime("%A")
            tomorrow = (now + dt.timedelta(days=1)).strftime("%A")
            today_classes = store.get_day_classes(today_name)
            cur_hhmm = now.strftime("%H:%M")
            upcoming_today = [c for c in today_classes if str(c.get("start_time") or c.get("time") or "99:99") >= cur_hhmm]
            outcome = {
                "status": "LOCAL_TIMETABLE",
                "day": today_name,
                "today_classes": today_classes,
                "upcoming_today": upcoming_today,
                "next_class": upcoming_today[0] if upcoming_today else None,
                "tomorrow_day": tomorrow,
                "tomorrow_classes": store.get_day_classes(tomorrow),
            }
            return {"success": True, "capability_id": capability_id, "name": name, "category": cat, "host_agent": host, "outcome": outcome}
        if capability_id in academic_categories:
            from actions.college_intelligence import get_college_intelligence
            from agent.awareness.college_google import CollegeError
            service = get_college_intelligence()
            category = academic_categories[capability_id]
            try:
                service.permitted("EMAIL_READ")
                notices = service.notices()
                last_sync = service.state().get("last_sync")
                rows = {}
                for notice in notices:
                    if not notice.get("id") or notice.get("acknowledged"):
                        continue
                    kind = service.notification_category_for_notice(notice)
                    if capability_id == "academic_deadline_summary" and (
                        kind not in {"quizzes", "assignments", "exams", "seating"} or notice.get("cancelled")
                    ):
                        continue
                    if capability_id == "college_important_email_monitor":
                        prio = str(notice.get("priority") or "").lower()
                        title_low = str(notice.get("title") or "").lower()
                        if prio not in {"high", "critical", "urgent"} and not any(
                            k in title_low for k in ("important", "urgent", "exam", "quiz", "deadline", "seating", "fee")
                        ):
                            continue
                    if (category is None or kind == category) and service.is_notification_category_enabled(kind):
                        rows[notice.get("fingerprint") or notice["id"]] = {
                            "id": notice["id"], "title": notice.get("title"),
                            "category": kind, "event_date": notice.get("event_date"),
                        }
                outcome = {"status": "CACHED" if last_sync else "NO_SYNC", "last_sync": last_sync,
                           "notices": list(rows.values())}
                if capability_id == "college_important_email_monitor":
                    try:
                        from core.mail_intelligence import get_mail_engine
                        outcome["college_priority_mails"] = [
                            m for m in (get_mail_engine().list_folder("priority", limit=30) or [])
                            if m.get("account_id") == "college"
                        ]
                    except Exception:
                        outcome["college_priority_mails"] = []
                if capability_id == "lecture_material_monitor":
                    try:
                        from core.research_agent import get_research_agent
                        outcome["indexed_material_changes"] = get_research_agent().indexed_document_changes()
                    except Exception:
                        pass
                if capability_id == "academic_deadline_summary":
                    from actions.college_mode import get_kolkata_now
                    today = get_kolkata_now().date()
                    dated, undated = [], []
                    for row in rows.values():
                        try:
                            due = dt.date.fromisoformat(row.get("event_date") or "")
                        except (TypeError, ValueError):
                            undated.append(row)
                        else:
                            if due >= today:
                                dated.append((due, row))
                    outcome["upcoming"] = [row for _, row in sorted(dated, key=lambda item: item[0])]
                    outcome["undated"] = undated
            except CollegeError as exc:
                outcome = {"status": str(exc), "notices": []}
            return {"success": outcome["status"] == "CACHED", "capability_id": capability_id,
                    "name": name, "category": cat, "host_agent": host, "outcome": outcome}
        if capability_id == "morning_briefing":
            from core.morning_briefing import generate_morning_briefing
            res = generate_morning_briefing(trigger="hermes")
            return {"success": bool(res.get("success", True)), "capability_id": capability_id, "name": name, "category": cat, "host_agent": host, "outcome": res}
        if capability_id == "configurable_news_briefing":
            from core.morning_briefing import fetch_structured_news, load_briefing_config
            news = fetch_structured_news(load_briefing_config().get("news_feeds"))
            return {"success": news.get("status") in ("OK", "UNCONFIGURED", "CACHED"), "capability_id": capability_id, "name": name, "category": cat, "host_agent": host, "outcome": news}
        if capability_id in ("calendar_conflict_monitor", "upcoming_event_monitor"):
            from core.calendar_engine import get_calendar_engine
            cal = get_calendar_engine()
            res = {
                "status": "LOCAL_SNAPSHOT",
                "events": cal.list_agenda(view="week") if capability_id == "upcoming_event_monitor" else [],
                "conflicts": cal.upcoming_conflicts() if capability_id == "calendar_conflict_monitor" else [],
            }
            return {"success": True, "capability_id": capability_id, "name": name, "category": cat, "host_agent": host, "outcome": res}
        if capability_id in {"pending_reminder_monitor", "daily_task_summary", "evening_summary", "weekly_planning_summary"}:
            from core.reminder_scheduler import get_reminder_scheduler
            from zoneinfo import ZoneInfo
            now = dt.datetime.now().astimezone()
            reminders = {"overdue": [], "today": [], "upcoming": [], "unclassified": []}
            for reminder in get_reminder_scheduler().list_reminders():
                row = reminder.to_dict()
                try:
                    due = dt.datetime.fromisoformat(row["scheduled_time"])
                    if due.tzinfo is None:
                        due = due.replace(tzinfo=ZoneInfo(row["timezone"]))
                    bucket = "overdue" if due < now else "today" if due.astimezone().date() == now.date() else "upcoming"
                except (ValueError, TypeError, KeyError):
                    bucket = "unclassified"
                reminders[bucket].append(row)
            outcome = {"status": "LOCAL_SNAPSHOT", "reminders": [row for rows in reminders.values() for row in rows],
                       "reminders_by_due": reminders}
            if capability_id != "pending_reminder_monitor":
                from agent.task_manager import default_task_manager
                outcome["pending_tasks"] = [task.to_dict() for task in default_task_manager.get_pending_tasks()]
            if capability_id in {"evening_summary", "weekly_planning_summary"}:
                from core.calendar_engine import get_calendar_engine
                from actions.college_schedule import ScheduleStore
                tomorrow = now.date() + dt.timedelta(days=1)
                evening = capability_id == "evening_summary"
                outcome["calendar"] = get_calendar_engine().list_agenda(
                    view="day" if evening else "week", anchor_date=tomorrow.isoformat() if evening else now.date().isoformat())
                outcome["tomorrow_classes"] = ScheduleStore().get_day_classes(tomorrow.strftime("%A"))
                outcome["class_source"] = "LOCAL_TIMETABLE"
            return {"success": True, "capability_id": capability_id, "name": name, "category": cat,
                    "host_agent": host, "outcome": outcome}
        if capability_id in ("coding_test_monitor", "build_failure_monitor"):
            from core.coding_workspace import get_coding_workspace
            cw = get_coding_workspace()
            outcome: Dict[str, Any] = {"status": "NO_EXECUTION_EVIDENCE"}
            if capability_id == "coding_test_monitor":
                receipt = cw.last_command_result
                if not (receipt and "pytest" in receipt.get("command", "").split()[:3]):
                    receipt = next(
                        (r for r in reversed(getattr(cw, "command_history", []) or []) if "pytest" in str(r.get("command", "")).split()[:3]),
                        None,
                    )
                if receipt and "pytest" in str(receipt.get("command", "")).split()[:3]:
                    outcome = {"status": "EXECUTION_RECORDED", "tests_failed": not bool(receipt.get("success")), **receipt}
            else:
                build_rec = getattr(cw, "last_build_result", None)
                if build_rec is None:
                    build_rec = next(
                        (
                            r for r in reversed(getattr(cw, "command_history", []) or [])
                            if any(tok in str(r.get("command", "")).lower() for tok in ("py_compile", "compileall", "pyinstaller", "build"))
                        ),
                        None,
                    )
                if build_rec:
                    outcome = {"status": "EXECUTION_RECORDED", "build_failed": not bool(build_rec.get("success")), **build_rec}
            return {"success": outcome["status"] == "EXECUTION_RECORDED", "capability_id": capability_id,
                    "name": name, "category": cat, "host_agent": host, "outcome": outcome}
        if capability_id == "dependency_update_monitor":
            import importlib.metadata as importlib_metadata
            import re as _re
            from core.coding_workspace import get_coding_workspace
            root = get_coding_workspace().root
            req_files = [p for p in (root / "requirements.txt", root / "pyproject.toml") if p.is_file()]
            declared: List[Dict[str, Any]] = []
            missing: List[str] = []
            for rf in req_files:
                for raw in rf.read_text(encoding="utf-8", errors="replace").splitlines():
                    line = raw.strip()
                    if not line or line.startswith(("#", "[", "-")):
                        continue
                    m = _re.match(r"^([A-Za-z0-9_.\-]+)\s*([<>=!~].+)?$", line.strip('",'))
                    if not m:
                        continue
                    pkg = m.group(1)
                    spec = (m.group(2) or "").strip()
                    try:
                        installed_ver = importlib_metadata.version(pkg)
                    except importlib_metadata.PackageNotFoundError:
                        installed_ver = None
                        missing.append(pkg)
                    declared.append({"package": pkg, "spec": spec, "installed": installed_ver, "source": rf.name})
                    if len(declared) >= 40:
                        break
            outcome = {
                "status": "DEPENDENCIES_CHECKED",
                "manifest_files": [p.name for p in req_files],
                "declared_count": len(declared),
                "missing_packages": missing,
                "packages": declared,
            }
            return {"success": True, "capability_id": capability_id, "name": name, "category": cat, "host_agent": host, "outcome": outcome}
        if capability_id == "development_task_reminder":
            from agent.task_manager import default_task_manager
            from core.coding_workspace import get_coding_workspace
            from core.reminder_scheduler import get_reminder_scheduler
            dev_kw = ("code", "test", "bug", "fix", "build", "release", "deploy", "git", "pr", "refactor", "pytest", "exe")
            pending_tasks = [t.to_dict() for t in default_task_manager.get_pending_tasks()]
            dev_tasks = [t for t in pending_tasks if any(k in str(t).lower() for k in dev_kw)]
            dev_reminders = [
                r.to_dict() for r in get_reminder_scheduler().list_reminders()
                if any(k in str(r.message).lower() for k in dev_kw)
            ]
            todos = get_coding_workspace().find_dev_todos(max_files=30, limit=15)
            outcome = {
                "status": "DEV_TASKS_SNAPSHOT",
                "dev_tasks": dev_tasks,
                "dev_reminders": dev_reminders,
                "repo_todos": todos,
                "total_items": len(dev_tasks) + len(dev_reminders) + len(todos),
            }
            return {"success": True, "capability_id": capability_id, "name": name, "category": cat, "host_agent": host, "outcome": outcome}
        if capability_id == "system_resource_health_monitor":
            sys_metrics = self._probe_system_metrics() if hasattr(self, "_probe_system_metrics") else {}
            if not sys_metrics and hasattr(self, "_run_system_health_agent"):
                run_res = self._run_system_health_agent(StandingAgentConfig(agent_id="system_health", name="System Health"))
                sys_metrics = run_res.get("system", {})
            return {"success": True, "capability_id": capability_id, "name": name, "category": cat,
                    "host_agent": host, "outcome": {"status": "RESOURCE_SNAPSHOT", **sys_metrics}}
        if capability_id == "jarvis_integration_health_monitor":
            from core.connectors import default_connector_registry
            from core.tool_registry import default_tool_registry
            from core.ollama_provider import get_available_ollama_models, is_ollama_available
            connectors = {}
            for conn in default_connector_registry.list_connectors():
                if isinstance(conn, str):
                    cobj = default_connector_registry.get(conn)
                    connectors[conn] = cobj.get_status().value if cobj else "UNKNOWN"
                else:
                    cid = str(getattr(conn, "provider_id", type(conn).__name__))
                    connectors[cid] = conn.get_status().value if hasattr(conn, "get_status") else "UNKNOWN"
            ollama_up = False
            ollama_models: List[str] = []
            try:
                ollama_up = bool(is_ollama_available())
                if ollama_up:
                    ollama_models = get_available_ollama_models()[:8]
            except Exception:
                pass
            voice_health = safe_read_json(Path(__file__).resolve().parent.parent / "scratch" / "voice_health.json", default={}) or {}
            wa_running = False
            try:
                import win32gui
                found: List[int] = []
                def _find_wa(hwnd, _):
                    try:
                        if win32gui.IsWindowVisible(hwnd) and "whatsapp" in (win32gui.GetWindowText(hwnd) or "").lower():
                            found.append(hwnd)
                    except Exception:
                        pass
                win32gui.EnumWindows(_find_wa, None)
                wa_running = bool(found)
            except Exception:
                pass
            outcome = {
                "status": "INTEGRATION_HEALTH_SNAPSHOT",
                "connectors": connectors,
                "ollama_available": ollama_up,
                "ollama_models": ollama_models,
                "registered_tools_count": len(default_tool_registry.list_tools()),
                "voice_health": voice_health,
                "whatsapp_desktop_window_visible": wa_running,
            }
            return {"success": True, "capability_id": capability_id, "name": name, "category": cat,
                    "host_agent": host, "outcome": outcome}
        if capability_id in {"important_email_monitor", "pending_email_reply_monitor"}:
            from core.mail_intelligence import get_mail_engine
            from actions.college_intelligence import get_college_intelligence
            from agent.awareness.college_google import CollegeError
            fields = ("msg_id", "thread_id", "subject", "account_id", "provider", "received_at", "unread", "priority", "provenance")
            try:
                get_college_intelligence().permitted("EMAIL_READ")
                mail = get_mail_engine()
                if capability_id == "pending_email_reply_monitor":
                    threads = {}
                    for row in mail.detect_unanswered():
                        key = (row["account_id"], row["provider"], row["thread_id"] or row["msg_id"])
                        if key not in threads or row["received_at"] > threads[key]["received_at"]:
                            threads[key] = row
                    messages = sorted(threads.values(), key=lambda row: (not row["priority"], row["received_at"]))[:50]
                else:
                    messages = mail.list_folder("priority", limit=50)
                outcome = {"status": "CACHED", "messages": [{key: row.get(key) for key in fields} for row in messages]}
            except CollegeError as exc:
                outcome = {"status": str(exc), "messages": []}
            return {"success": outcome["status"] == "CACHED", "capability_id": capability_id,
                    "name": name, "category": cat, "host_agent": host, "outcome": outcome}
        if capability_id == "repository_change_summary":
            from core.coding_workspace import get_coding_workspace
            cw = get_coding_workspace()
            snap = cw.inspect_repo()
            return {"success": True, "capability_id": capability_id, "name": name, "category": cat, "host_agent": host, "outcome": snap}
        run_res = self.run_now(host, bypass_quiet=bypass_quiet, manual=True)
        return {"success": bool(run_res.get("success", True)), "capability_id": capability_id, "name": name, "category": cat, "host_agent": host, "outcome": run_res}


HERMES_30_CAPABILITIES = (
    ("college_important_email_monitor", "College Important Email Monitor", "Academic", "college"),
    ("quiz_announcement_monitor", "Quiz Announcement Monitor", "Academic", "college"),
    ("assignment_deadline_monitor", "Assignment Deadline Monitor", "Academic", "college"),
    ("examination_announcement_monitor", "Examination Announcement Monitor", "Academic", "college"),
    ("seating_arrangement_monitor", "Seating Arrangement Monitor", "Academic", "college"),
    ("timetable_change_monitor", "Timetable Change Monitor", "Academic", "college"),
    ("attendance_monitor", "Attendance Monitor", "Academic", "college"),
    ("upcoming_class_reminder", "Upcoming Class Reminder", "Academic", "college"),
    ("academic_deadline_summary", "Academic Deadline Summary", "Academic", "study"),
    ("lecture_material_monitor", "Lecture Material Monitor", "Academic", "study"),
    ("morning_briefing", "Morning Briefing", "Personal", "morning_briefing"),
    ("evening_summary", "Evening Summary", "Personal", "morning_briefing"),
    ("calendar_conflict_monitor", "Calendar Conflict Monitor", "Personal", "calendar"),
    ("pending_reminder_monitor", "Pending Reminder Monitor", "Personal", "calendar"),
    ("important_email_monitor", "Important Email Monitor", "Personal", "mail"),
    ("pending_email_reply_monitor", "Pending Email Reply Monitor", "Personal", "mail"),
    ("upcoming_event_monitor", "Upcoming Event Monitor", "Personal", "calendar"),
    ("daily_task_summary", "Daily Task Summary", "Personal", "study"),
    ("weekly_planning_summary", "Weekly Planning Summary", "Personal", "calendar"),
    ("authorized_document_update_monitor", "Authorized Document Update Monitor", "Personal", "research"),
    ("project_progress_monitor", "Project Progress Monitor", "Developer", "developer"),
    ("coding_test_monitor", "Coding Test Monitor", "Developer", "developer"),
    ("repository_change_summary", "Repository Change Summary", "Developer", "developer"),
    ("build_failure_monitor", "Build Failure Monitor", "Developer", "developer"),
    ("dependency_update_monitor", "Dependency Update Monitor", "Developer", "developer"),
    ("development_task_reminder", "Development Task Reminder", "Developer", "developer"),
    ("existing_stock_watchlist_monitor", "Existing Stock Watchlist Monitor", "InfoSystem", "stock_market"),
    ("configurable_news_briefing", "Configurable News Briefing", "InfoSystem", "research"),
    ("system_resource_health_monitor", "System Resource Health Monitor", "InfoSystem", "system_health"),
    ("jarvis_integration_health_monitor", "JARVIS Integration Health Monitor", "InfoSystem", "system_health"),
)


_DEFAULT_AGENT_MANAGER = StandingAgentManager()


def get_standing_agent_manager() -> StandingAgentManager:
    return _DEFAULT_AGENT_MANAGER
