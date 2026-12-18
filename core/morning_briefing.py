"""core/morning_briefing.py
Unified Intelligent Morning Briefing, Structured Weather/News & Cross-Source Personal Intelligence.

Reuses existing MailIntelligence, CollegeIntelligence, CalendarEngine, ReminderScheduler,
TaskManager, StockMarketEngine, FrameEngine, and ProactiveEventBus concurrently without
creating a duplicate briefing engine or fabricating unavailable sources.
"""

from __future__ import annotations

import logging
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core.rules_engine import detect_prompt_injection
from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root

logger = logging.getLogger("JARVIS.MorningBriefing")

_WEATHER_CACHE: Dict[str, Any] = {}
_NEWS_CACHE: Dict[str, Any] = {}
_CACHE_TTL_SEC = 1800.0
_LOCK = threading.RLock()
_DELIVERY_LOCK = threading.Lock()

DEFAULT_BRIEFING_CONFIG: Dict[str, Any] = {
    "enabled": False,  # User-configurable opt-in 7:00 AM automatic schedule
    "schedule_hour": 7,
    "schedule_minute": 0,
    "quiet_start_hour": 23,
    "quiet_end_hour": 6,
    "speak": True,
    "notify": True,
    "weather_city": "Greater Noida",
    "weather_lat": 28.4744,
    "weather_lon": 77.5040,
    "news_feeds": [
        "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en",
    ],
    "sections": {
        "mail": True,
        "calendar": True,
        "college": True,
        "reminders": True,
        "stocks": True,
        "weather": True,
        "news": True,
    },
    "last_run_date": "",
    "last_run_at": 0.0,
}


def _config_path(path: Optional[Path] = None) -> Path:
    if path is not None:
        return Path(path)
    return profile_root() / "briefings" / "morning_briefing_config.json"


def load_briefing_config(path: Optional[Path] = None) -> Dict[str, Any]:
    raw = safe_read_json(_config_path(path), default={}) or {}
    cfg = dict(DEFAULT_BRIEFING_CONFIG)
    if isinstance(raw, dict):
        for k, v in raw.items():
            if k == "sections" and isinstance(v, dict):
                merged_sec = dict(DEFAULT_BRIEFING_CONFIG["sections"])
                merged_sec.update(v)
                cfg["sections"] = merged_sec
            else:
                cfg[k] = v
    return cfg


def save_briefing_config(cfg: Dict[str, Any], path: Optional[Path] = None) -> Dict[str, Any]:
    merged = load_briefing_config(path)
    merged.update(cfg or {})
    atomic_write_json(_config_path(path), merged)
    return merged


def _in_quiet_hours(now_dt: datetime, start_h: int, end_h: int) -> bool:
    h = int(now_dt.hour)
    if start_h == end_h:
        return False
    if start_h < end_h:
        return start_h <= h < end_h
    return h >= start_h or h < end_h


def fetch_structured_weather(city: str = "Greater Noida", lat: float = 28.4744, lon: float = 77.5040, *, timeout: float = 4.0) -> Dict[str, Any]:
    now = time.time()
    cache_key = f"{city}:{lat:.3f}:{lon:.3f}"
    with _LOCK:
        cached = _WEATHER_CACHE.get(cache_key)
        if cached and (now - cached.get("timestamp", 0.0)) < _CACHE_TTL_SEC:
            return {**cached, "provenance": "CACHED", "freshness_sec": round(now - cached["timestamp"], 1)}
    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m"
        "&daily=temperature_2m_max,temperature_2m_min&timezone=auto&forecast_days=1"
    )
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "JARVIS-Private/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            import json
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        cur = data.get("current") or {}
        daily = data.get("daily") or {}
        wmo = int(cur.get("weather_code", 0) or 0)
        cond = {0: "Clear", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 61: "Light rain", 63: "Rain", 95: "Thunderstorm"}.get(wmo, f"Code {wmo}")
        res = {
            "status": "OK",
            "city": city,
            "condition": cond,
            "temp_c": cur.get("temperature_2m"),
            "feels_like_c": cur.get("apparent_temperature"),
            "humidity_pct": cur.get("relative_humidity_2m"),
            "high_c": (daily.get("temperature_2m_max") or [None])[0],
            "low_c": (daily.get("temperature_2m_min") or [None])[0],
            "timestamp": now,
            "freshness_sec": 0.0,
            "provenance": "OFFICIAL_VERIFIED",
        }
        with _LOCK:
            _WEATHER_CACHE[cache_key] = dict(res)
        return res
    except Exception as exc:
        return {
            "status": "UNAVAILABLE",
            "city": city,
            "error": f"{type(exc).__name__}: {exc}",
            "timestamp": now,
            "provenance": "UNAVAILABLE",
        }


def fetch_structured_news(feeds: Optional[List[str]] = None, *, max_items: int = 5, timeout: float = 4.0) -> Dict[str, Any]:
    now = time.time()
    feed_list = [str(u).strip() for u in (feeds or []) if str(u).strip().startswith(("http://", "https://"))]
    if not feed_list:
        return {"status": "UNCONFIGURED", "items": [], "timestamp": now, "provenance": "UNCONFIGURED"}
    cache_key = "|".join(feed_list[:3])
    with _LOCK:
        cached = _NEWS_CACHE.get(cache_key)
        if cached and (now - cached.get("timestamp", 0.0)) < _CACHE_TTL_SEC:
            return {**cached, "provenance": "CACHED", "freshness_sec": round(now - cached["timestamp"], 1)}
    items: List[Dict[str, str]] = []
    errors: List[str] = []
    for url in feed_list[:2]:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "JARVIS-Private/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                xml_bytes = resp.read(262144)
            root = ET.fromstring(xml_bytes)
            for node in root.findall(".//item")[:max_items]:
                title = (node.findtext("title") or "").strip()
                link = (node.findtext("link") or "").strip()
                if not title:
                    continue
                if detect_prompt_injection(title).get("flagged"):
                    continue
                items.append({"title": title[:140], "link": link, "source": "RSS"})
                if len(items) >= max_items:
                    break
        except Exception as exc:
            errors.append(f"{type(exc).__name__}")
    if not items and errors:
        return {"status": "UNAVAILABLE", "items": [], "error": ", ".join(errors), "timestamp": now, "provenance": "UNAVAILABLE"}
    res = {
        "status": "OK",
        "items": items[:max_items],
        "timestamp": now,
        "freshness_sec": 0.0,
        "provenance": "OFFICIAL_VERIFIED",
    }
    with _LOCK:
        _NEWS_CACHE[cache_key] = dict(res)
    return res


def _emit_source_activity(event_type: str, task_id: str, app_key: str, status_text: str) -> None:
    try:
        from core.proactive_event_bus import proactive_event_bus
        proactive_event_bus.publish_activity(
            event_type,
            task_id=task_id,
            app_key=app_key,
            source="morning_briefing",
            status_text=status_text,
        )
    except Exception:
        pass


def generate_morning_briefing(*, trigger: str = "on_demand", config_path: Optional[Path] = None) -> Dict[str, Any]:
    """Concurrently aggregate all authorized personal, academic, weather, news & watchlist sources."""
    cfg = load_briefing_config(config_path)
    sec_cfg = cfg.get("sections") or {}
    now = time.time()
    task_root = f"brief_{int(now * 1000)}"
    _emit_source_activity("DATA_FETCHING", task_root, "briefing", "Aggregating Morning Briefing...")

    def _get_mail() -> Dict[str, Any]:
        if not sec_cfg.get("mail", True):
            return {"status": "DISABLED"}
        tid = f"{task_root}_mail"
        _emit_source_activity("DATA_FETCHING", tid, "mail", "Checking Gmail...")
        try:
            from core.mail_intelligence import get_mail_engine
            eng = get_mail_engine()
            important = eng.list_folder("important") or []
            unread = eng.list_folder("unread") or []
            unanswered = eng.detect_unanswered() or []
            safe_imp = [m for m in important if not detect_prompt_injection(str(m.get("subject", ""))).get("flagged")]
            return {
                "status": "OK",
                "important_count": len(safe_imp),
                "unread_count": len(unread),
                "pending_replies_count": len(unanswered),
                "important": safe_imp[:5],
                "pending_replies": unanswered[:5],
                "timestamp": time.time(),
                "provenance": "OFFICIAL_VERIFIED",
            }
        except Exception as exc:
            return {"status": "ERROR", "error": str(exc), "timestamp": time.time()}
        finally:
            _emit_source_activity("TASK_COMPLETED", tid, "mail", "Mail checked")

    def _get_calendar() -> Dict[str, Any]:
        if not sec_cfg.get("calendar", True):
            return {"status": "DISABLED"}
        tid = f"{task_root}_cal"
        _emit_source_activity("DATA_FETCHING", tid, "calendar", "Checking Calendar...")
        try:
            from core.calendar_engine import get_calendar_engine
            cal = get_calendar_engine()
            events = cal.list_agenda(view="day") or []
            day_s = datetime.now().strftime("%Y-%m-%d")
            conflicts = cal.detect_conflicts(f"{day_s}T00:00:00", f"{day_s}T23:59:59") if hasattr(cal, "detect_conflicts") else []
            return {
                "status": "OK",
                "event_count": len(events),
                "events": events[:8],
                "conflicts": conflicts[:5],
                "timestamp": time.time(),
                "provenance": "OFFICIAL_VERIFIED",
            }
        except Exception as exc:
            return {"status": "ERROR", "error": str(exc), "timestamp": time.time()}
        finally:
            _emit_source_activity("TASK_COMPLETED", tid, "calendar", "Calendar checked")

    def _get_college() -> Dict[str, Any]:
        if not sec_cfg.get("college", True):
            return {"status": "DISABLED"}
        tid = f"{task_root}_college"
        _emit_source_activity("DATA_FETCHING", tid, "college", "Checking SNU Classes & Attendance...")
        try:
            from core.proactive_intelligence import get_academic_snapshot
            snap = get_academic_snapshot() or {}
            return {
                "status": "OK",
                "today_classes": snap.get("today_classes") or [],
                "next_class": snap.get("next_class"),
                "attendance": snap.get("attendance") or {},
                "attendance_provenance": snap.get("attendance_provenance", "USER_REPORTED"),
                "attendance_warnings": snap.get("attendance_warnings") or [],
                "quizzes_exams_seating": snap.get("upcoming_exams_quizzes") or [],
                "deadlines": snap.get("upcoming_deadlines") or [],
                "timestamp": time.time(),
                "provenance": snap.get("attendance_provenance", "USER_REPORTED"),
            }
        except Exception as exc:
            return {"status": "ERROR", "error": str(exc), "timestamp": time.time()}
        finally:
            _emit_source_activity("TASK_COMPLETED", tid, "college", "College checked")

    def _get_reminders() -> Dict[str, Any]:
        if not sec_cfg.get("reminders", True):
            return {"status": "DISABLED"}
        tid = f"{task_root}_rem"
        _emit_source_activity("DATA_FETCHING", tid, "tasks", "Checking Reminders...")
        try:
            from agent.task_manager import default_task_manager
            from core.reminder_scheduler import get_reminder_scheduler
            rems = get_reminder_scheduler().list_reminders() or []
            tasks = default_task_manager.get_pending_tasks() or []
            return {
                "status": "OK",
                "reminders_count": len(rems),
                "reminders": [{"message": r.message, "time": r.scheduled_time, "missed": bool(getattr(r, "missed", False))} for r in rems[:5]],
                "pending_tasks_count": len(tasks),
                "tasks": [{"title": t.title, "due": getattr(t, "due_date", None)} for t in tasks[:5]],
                "timestamp": time.time(),
                "provenance": "USER_REPORTED",
            }
        except Exception as exc:
            return {"status": "ERROR", "error": str(exc), "timestamp": time.time()}
        finally:
            _emit_source_activity("TASK_COMPLETED", tid, "tasks", "Reminders checked")

    def _get_stocks() -> Dict[str, Any]:
        if not sec_cfg.get("stocks", True):
            return {"status": "DISABLED"}
        try:
            from actions.stock_market import stock_market_engine
            wl = stock_market_engine.get_watchlist() or []
            return {"status": "OK", "watchlist": [r.get("symbol") for r in wl if r.get("symbol")][:6], "timestamp": time.time(), "provenance": "USER_REPORTED"}
        except Exception as exc:
            return {"status": "ERROR", "error": str(exc), "timestamp": time.time()}

    def _get_weather() -> Dict[str, Any]:
        if not sec_cfg.get("weather", True):
            return {"status": "DISABLED"}
        return fetch_structured_weather(
            city=str(cfg.get("weather_city") or "Greater Noida"),
            lat=float(cfg.get("weather_lat") or 28.4744),
            lon=float(cfg.get("weather_lon") or 77.5040),
        )

    def _get_news() -> Dict[str, Any]:
        if not sec_cfg.get("news", True):
            return {"status": "DISABLED"}
        return fetch_structured_news(cfg.get("news_feeds"))

    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {
            "mail": pool.submit(_get_mail),
            "calendar": pool.submit(_get_calendar),
            "college": pool.submit(_get_college),
            "reminders": pool.submit(_get_reminders),
            "stocks": pool.submit(_get_stocks),
            "weather": pool.submit(_get_weather),
            "news": pool.submit(_get_news),
        }
        sources = {k: fut.result() for k, fut in futs.items()}

    # Cross-source correlation (Connected Personal Intelligence)
    correlations: List[Dict[str, Any]] = []
    classes = sources.get("college", {}).get("today_classes") or []
    quizzes = sources.get("college", {}).get("quizzes_exams_seating") or []
    for q in quizzes[:4]:
        q_course = str(q.get("course") or q.get("title") or "").upper()
        matched_cls = [c for c in classes if str(c.get("course_code") or "").upper() in q_course]
        if matched_cls:
            correlations.append({
                "type": "QUIZ_CLASS_MATCH",
                "title": f"{q.get('title', 'Assessment')} matches today's {matched_cls[0].get('course_code', '')} at {matched_cls[0].get('time', '')}",
                "provenance": "INFERRED",
            })
    for conf in (sources.get("calendar", {}).get("conflicts") or [])[:3]:
        correlations.append({
            "type": "CALENDAR_CONFLICT",
            "title": f"Calendar overlap: {conf}",
            "provenance": "OFFICIAL_VERIFIED",
        })

    # Concise natural Hinglish + English spoken summary
    parts: List[str] = ["Good morning Boss."]
    c_src = sources.get("college", {})
    if c_src.get("status") == "OK":
        n_cls = len(c_src.get("today_classes") or [])
        parts.append(f"Aaj aapki {n_cls} college class(es) hain.")
        if c_src.get("attendance_warnings"):
            parts.append(f"{len(c_src['attendance_warnings'])} attendance warning(s) active hain.")
        if c_src.get("quizzes_exams_seating"):
            parts.append(f"{len(c_src['quizzes_exams_seating'])} quiz/exam alert(s) hain.")
    m_src = sources.get("mail", {})
    if m_src.get("status") == "OK":
        parts.append(f"Gmail mein {m_src.get('unread_count', 0)} unread aur {m_src.get('pending_replies_count', 0)} reply-pending mails hain.")
    cal_src = sources.get("calendar", {})
    if cal_src.get("status") == "OK":
        parts.append(f"Calendar par aaj {cal_src.get('event_count', 0)} event(s) hain.")
    rem_src = sources.get("reminders", {})
    if rem_src.get("status") == "OK":
        parts.append(f"{rem_src.get('reminders_count', 0)} reminder(s) aur {rem_src.get('pending_tasks_count', 0)} pending task(s) hain.")
    w_src = sources.get("weather", {})
    if w_src.get("status") == "OK" and w_src.get("temp_c") is not None:
        parts.append(f"{w_src.get('city', 'Weather')}: {w_src['temp_c']}°C, {w_src.get('condition', '')}.")

    spoken_summary = " ".join(parts)

    frame_id = None
    try:
        from core.frame_engine import FrameType, get_frame_engine
        frm = get_frame_engine().create_frame(
            FrameType.REPORT.value,
            title="Morning Briefing & Daily Attention",
            subtitle=f"{datetime.now().strftime('%d %b %Y %I:%M %p')} · {trigger}",
            payload={
                "summary": spoken_summary,
                "sources": sources,
                "correlations": correlations,
                "generated_at": time.time(),
            },
            source_provenance="USER_REPORTED",
            frame_id="frm_morning_briefing",
        )
        frame_id = frm.frame_id
    except Exception:
        frame_id = None

    _emit_source_activity("TASK_COMPLETED", task_root, "briefing", "Morning briefing ready")
    return {
        "success": True,
        "trigger": trigger,
        "generated_at": time.time(),
        "frame_id": frame_id,
        "sources": sources,
        "correlations": correlations,
        "summary": spoken_summary,
        "spoken_summary": spoken_summary,
    }


def check_and_run_scheduled_briefing(
    now_dt: Optional[datetime] = None,
    *,
    speak_cb: Optional[Callable[[str], Any]] = None,
    config_path: Optional[Path] = None,
    force: bool = False,
) -> Dict[str, Any]:
    if not _DELIVERY_LOCK.acquire(blocking=False):
        return {"ran": False, "reason": "delivery_in_progress"}
    try:
        return _deliver_briefing(now_dt, speak_cb=speak_cb, config_path=config_path, force=force)
    finally:
        _DELIVERY_LOCK.release()


def _deliver_briefing(now_dt, *, speak_cb, config_path, force):
    """Run scheduled 7:00 AM morning briefing with quiet hours, dedup & missed-task catchup."""
    dt = now_dt or datetime.now()
    cfg = load_briefing_config(config_path)
    today = dt.strftime("%Y-%m-%d")

    if not force:
        if not cfg.get("enabled", False):
            return {"ran": False, "reason": "disabled"}
        if cfg.get("last_run_date") == today:
            return {"ran": False, "reason": "already_delivered_today"}
        if _in_quiet_hours(dt, int(cfg.get("quiet_start_hour", 23)), int(cfg.get("quiet_end_hour", 6))):
            return {"ran": False, "reason": "quiet_hours"}
        sched_min = int(cfg.get("schedule_hour", 7)) * 60 + int(cfg.get("schedule_minute", 0))
        cur_min = dt.hour * 60 + dt.minute
        if cur_min < sched_min:
            return {"ran": False, "reason": "before_schedule"}

    if cfg.get("speak", True) and speak_cb is None:
        return {"ran": False, "reason": "speech_unavailable"}

    brief = generate_morning_briefing(trigger="scheduled" if not force else "manual", config_path=config_path)
    if cfg.get("speak", True) and brief.get("spoken_summary"):
        try:
            if speak_cb is None:
                return {"ran": False, "reason": "speech_unavailable", "briefing": brief}
            if speak_cb(brief["spoken_summary"]) is False:
                return {"ran": False, "reason": "speech_deferred", "briefing": brief}
        except Exception as exc:
            logger.warning(f"[MorningBriefing] Speak callback failed: {exc}")
            return {"ran": False, "reason": "speech_failed", "briefing": brief}
    save_briefing_config({"last_run_date": today, "last_run_at": time.time()}, path=config_path)
    return {"ran": True, "briefing": brief}
