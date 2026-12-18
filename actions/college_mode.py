# actions/college_mode.py
# JARVIS — Modular College Mode Engine (Timetable, Assignments, Lecture Notes, Study Planner, Attendance, Exams)

import io
import json
import logging
import math
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.storage_security import atomic_write_json, safe_read_json

logger = logging.getLogger("JARVIS.CollegeMode")


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR = get_base_dir()
from core.user_storage import academic_root
_DEFAULT_COLLEGE_CONFIG_PATH = academic_root() / "config" / "college_schedule.json"
COLLEGE_CONFIG_PATH = _DEFAULT_COLLEGE_CONFIG_PATH


def _active_college_config_path() -> Path:
    if COLLEGE_CONFIG_PATH != _DEFAULT_COLLEGE_CONFIG_PATH:
        return Path(COLLEGE_CONFIG_PATH)
    return academic_root() / "config" / "college_schedule.json"


def get_kolkata_now() -> datetime:
    """Returns current datetime in Asia/Kolkata timezone."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Asia/Kolkata"))
    except Exception:
        from datetime import timezone, timedelta
        return datetime.now(timezone(timedelta(hours=5, minutes=30)))


def load_college_config() -> Dict[str, Any]:
    """Loads college timetable, assignments, attendance and exams config from JSON."""
    default_config = {
        "college_mode_enabled": True,
        "university_name": "University",
        "semester": "Current Semester",
        "courses": [],
        "timetable": {},
        "assignments": [],
        "exams": [],
        "attendance": {},
        "semester_progress": {
            "start_date": "2026-08-01",
            "end_date": "2026-12-15",
            "total_credits_required": 24,
            "current_credits": 16,
        },
    }
    return safe_read_json(_active_college_config_path(), default=default_config)


def teaching_day(cfg, day):
    """An active semester can remain selected after regular teaching has ended."""
    term = cfg.get("active_semester") or cfg.get("semester")
    window = (cfg.get("teaching_windows") or {}).get(term) or {}
    iso = day.isoformat()[:10]
    return (not window.get("first") or iso >= window["first"]) and (
        not window.get("last") or iso <= window["last"]) and iso not in window.get("no_classes", ())


def classes_on(cfg, day, timetable=None):
    """Explicit dated changes take precedence over regular teaching days."""
    override = (cfg.get("date_overrides") or {}).get(day.isoformat()[:10])
    if override is not None:
        rows = override
    elif teaching_day(cfg, day):
        rows = (timetable if timetable is not None else cfg.get("timetable", {})).get(day.strftime("%A"), [])
    else:
        return []
    return [r for r in rows if not r.get("cancelled")]


def break_message(lang):
    if lang == "english":
        return "Academic break. No further classes are verified for the active semester."
    if lang == "hindi":
        return "\u0905\u092d\u0940 \u0915\u0915\u094d\u0937\u093e\u0913\u0902 \u0915\u093e \u0905\u0935\u0915\u093e\u0936 \u0939\u0948\u0964"
    return "Abhi academic break hai. Active semester mein koi next class verified nahi hai."


def save_college_config(config: Dict[str, Any]) -> bool:
    """Saves updated college configuration atomically to disk."""
    try:
        atomic_write_json(_active_college_config_path(), config, create_backup=True)
        return True
    except Exception as e:
        logger.error(f"[CollegeMode] ⚠️ Error saving college config: {e}")
        return False


def extract_text_from_document(file_path: Path) -> str:
    """
    Extracts text from PDF, PPTX, or text documents for lecture notes analysis.
    Uses pypdf for PDF and python-pptx for presentations.
    """
    if not file_path.exists():
        raise FileNotFoundError(f"Document not found at {file_path}")

    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        try:
            import pypdf
            reader = pypdf.PdfReader(str(file_path))
            pages_text = []
            for i, page in enumerate(reader.pages):
                t = page.extract_text()
                if t:
                    pages_text.append(f"--- Page {i+1} ---\n{t.strip()}")
            return "\n\n".join(pages_text)
        except Exception as e:
            logger.warning(f"pypdf extraction failed, trying pdfplumber: {e}")
            try:
                import pdfplumber
                with pdfplumber.open(str(file_path)) as pdf:
                    pages_text = [p.extract_text() or "" for p in pdf.pages]
                    return "\n\n".join(pages_text)
            except Exception as e2:
                raise RuntimeError(f"PDF extraction failed: {e2}")

    elif suffix in (".pptx", ".ppt"):
        try:
            import pptx
            prs = pptx.Presentation(str(file_path))
            slides_text = []
            for i, slide in enumerate(prs.slides):
                slide_lines = []
                for shape in slide.shapes:
                    if hasattr(shape, "text") and shape.text.strip():
                        slide_lines.append(shape.text.strip())
                if slide_lines:
                    slides_text.append(f"--- Slide {i+1} ---\n" + "\n".join(slide_lines))
            return "\n\n".join(slides_text)
        except Exception as e:
            raise RuntimeError(f"Presentation extraction failed: {e}")

    elif suffix == ".docx":
        import zipfile
        import xml.etree.ElementTree as ET
        try:
            with zipfile.ZipFile(file_path) as docx:
                tree = ET.fromstring(docx.read('word/document.xml'))
                namespaces = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
                paragraphs = []
                for p in tree.iterfind('.//w:p', namespaces):
                    texts = [node.text for node in p.iterfind('.//w:t', namespaces) if node.text]
                    if texts:
                        paragraphs.append(''.join(texts))
                return '\n\n'.join(paragraphs)
        except Exception as e:
            raise RuntimeError(f"DOCX extraction failed: {e}")

    else:
        # Standard text, markdown, or json
        return file_path.read_text(encoding="utf-8", errors="replace")


def _stable_exam_reminder_id(exam_id: str, offset_days: int, date_str: str) -> str:
    import hashlib
    digest = hashlib.sha256(f"{exam_id}|{offset_days}d|{date_str}".encode("utf-8")).hexdigest()[:12]
    return f"rem_exam_{digest}"


def _kolkata_tz():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("Asia/Kolkata")
    except Exception:
        from datetime import timezone
        return timezone(timedelta(hours=5, minutes=30))


def _normalize_ist_dt(target_time: datetime) -> datetime:
    tz = _kolkata_tz()
    if target_time.tzinfo is None:
        return target_time.replace(tzinfo=tz)
    return target_time.astimezone(tz)


def _schedule_academic_reminder(
    message: str,
    target_time: datetime,
    recurrence: str = "none",
    *,
    stable_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Registers durable academic reminder via ReminderScheduler and returns an explicit receipt."""
    try:
        from core.reminder_scheduler import ReminderScheduler, ReminderStatus
        target_ist = _normalize_ist_dt(target_time)
        now_ist = get_kolkata_now()
        if target_ist <= now_ist:
            return {
                "success": False,
                "status": "PAST_DUE",
                "eligible": False,
                "reminder_id": None,
                "scheduled_time": target_ist.strftime("%Y-%m-%dT%H:%M:%S"),
                "timezone": "Asia/Kolkata",
                "receipt": None,
                "error": "Target reminder time is in the past",
            }
        scheduler = ReminderScheduler()
        scheduler._ensure_active_profile_store()
        if stable_id:
            all_rems = {r.reminder_id: r for r in scheduler.list_reminders(status=None)}
            existing = all_rems.get(stable_id)
            if existing is not None:
                if existing.status == ReminderStatus.CANCELLED:
                    return {
                        "success": False,
                        "status": "CANCELLED_BY_USER",
                        "eligible": False,
                        "reminder_id": existing.reminder_id,
                        "scheduled_time": existing.scheduled_time,
                        "timezone": existing.timezone,
                        "receipt": existing.to_dict(),
                        "error": "Reminder was previously cancelled",
                    }
                if existing.status == ReminderStatus.PENDING:
                    return {
                        "success": True,
                        "status": "ALREADY_SCHEDULED",
                        "eligible": True,
                        "reminder_id": existing.reminder_id,
                        "scheduled_time": existing.scheduled_time,
                        "timezone": existing.timezone,
                        "receipt": existing.to_dict(),
                    }
        sched_kwargs: Dict[str, Any] = dict(
            message=message,
            target_dt=target_ist,
            timezone="Asia/Kolkata",
            recurrence=recurrence,
        )
        if stable_id:
            sched_kwargs["reminder_id"] = stable_id
        try:
            item = scheduler.schedule_reminder(**sched_kwargs)
        except TypeError:
            sched_kwargs.pop("reminder_id", None)
            item = scheduler.schedule_reminder(**sched_kwargs)
        if item is None or not getattr(item, "reminder_id", None):
            raise RuntimeError("Scheduler did not return a valid receipt")
        # Independently verify the receipt exists in scheduler storage.
        persisted = [r for r in scheduler.list_reminders(status=ReminderStatus.PENDING) if r.reminder_id == item.reminder_id]
        if not persisted:
            raise RuntimeError("Scheduled reminder receipt missing from active scheduler store")
        return {
            "success": True,
            "status": "SCHEDULED",
            "eligible": True,
            "reminder_id": item.reminder_id,
            "scheduled_time": item.scheduled_time,
            "timezone": item.timezone,
            "receipt": item.to_dict(),
        }
    except Exception as exc:
        logger.warning(
            "operation=college_reminder_schedule phase=dispatch outcome=error exception_class=%s",
            type(exc).__name__,
        )
        return {
            "success": False,
            "status": "SCHEDULER_FAILED",
            "eligible": True,
            "reminder_id": None,
            "scheduled_time": target_time.strftime("%Y-%m-%dT%H:%M:%S") if isinstance(target_time, datetime) else "",
            "timezone": "Asia/Kolkata",
            "receipt": None,
            "error": type(exc).__name__,
        }


def college_mode(
    parameters: Optional[Dict[str, Any]] = None,
    player: Any = None,
    speak: Any = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """
    Main tool handler for College Mode capabilities in the 73-tool registry.
    Actions:
      - 'enable' / 'status': Enables or returns College Mode status.
      - 'schedule' / 'timetable': Returns today's or weekly timetable.
      - 'import_timetable': Imports structured weekly timetable.
      - 'update_class': Reschedules or updates a specific class slot.
      - 'assignments' / 'deadlines': Returns pending assignments with countdown.
      - 'add_assignment': Adds a new assignment and schedules a durable reminder.
      - 'complete_assignment': Marks assignment as completed.
      - 'exams': Returns list of upcoming exams with countdown.
      - 'add_exam': Adds an exam and schedules pre-exam review reminders.
      - 'attendance': Reports subject-wise attendance, percentage, safe/warning/critical status.
      - 'mark_attendance': Records attendance for a course (attended or missed).
      - 'semester_progress': Reports credits, syllabus progress, semester dates.
      - 'summarize_notes': Extracts and summarizes lecture notes (text or PDF/PPT).
      - 'generate_flashcards': Creates study Q&A flashcards for a topic or document.
      - 'briefing': Delivers morning college briefing in natural Hinglish voice.
      - 'mail_status': Discloses official OAuth Gmail & Outlook integration status.
    """
    params = dict(parameters) if isinstance(parameters, dict) else {}
    if kwargs:
        for k, v in kwargs.items():
            if k not in ("speak", "player", "response", "session_memory") and k not in params:
                params[k] = v

    action = (params.get("action") or "schedule").lower().strip()
    query = str(params.get("query") or "")

    lower_q = query.lower()
    if not params.get("action") or params.get("action") in ("schedule", "college_mode"):
        if any(k in lower_q for k in ["calendar", "upcoming event", "free slot", "schedule suggest"]):
            action = "calendar_events"
        elif any(k in lower_q for k in ["email", "mail", "notice", "notices"]):
            action = "college_mail_summary"
        elif any(k in lower_q for k in ["attendance", "haziri", "उपस्थिति", "हाज़िरी"]):
            action = "attendance"
        elif any(k in lower_q for k in ["kya important", "important hai", "college update", "aaj ka update", "briefing", "complete update"]):
            action = "unified_briefing"
        elif any(k in lower_q for k in ["miss karu", "miss karun", "miss karein", "miss karunga", "miss class"]):
            action = "miss_class_impact"
        elif any(k in lower_q for k in ["attendance risk", "short hone", "risk hai", "shortage"]):
            action = "attendance_risk"
        elif any(k in lower_q for k in ["next class", "first class", "pehli class", "next class kab", "kab hai", "अगली क्लास", "पहली क्लास", "कब है"]):
            action = "next_class"
        elif any(k in lower_q for k in ["upcoming exam", "exams bata", "upcoming exams", "pariksha", "exam kab", "exams", "quiz"]):
            action = "exams"
        elif any(k in lower_q for k in ["assignment", "deadlines", "assignments"]):
            action = "assignments"
        elif any(k in lower_q for k in ["open erp", "launch erp", "login erp", "portal khol"]):
            action = "open_erp"
        elif any(k in lower_q for k in ["sync erp", "erp sync", "sync attendance"]):
            action = "sync_erp"
        elif any(k in lower_q for k in ["kal", "tomorrow"]):
            action = "timetable"
        elif any(k in lower_q for k in ["start background sync", "start erp sync"]):
            action = "start_background_sync"
        elif any(k in lower_q for k in ["stop background sync", "stop erp sync"]):
            action = "stop_background_sync"
        elif any(k in lower_q for k in ["check timetable update", "check for timetable update", "check for updates", "sync timetable", "update timetable"]):
            action = "check_timetable_updates"
        elif any(k in lower_q for k in ["timetable update hua", "timetable updated", "koi timetable update"]):
            action = "timetable_update_status"
        elif any(k in lower_q for k in ["restore previous timetable", "restore timetable", "rollback timetable"]):
            action = "restore_timetable_version"
        elif any(k in lower_q for k in ["semester history", "timetable history"]):
            action = "semester_history"
        elif any(k in lower_q for k in ["spring 2027", "spring semester 2027"]):
            action = "spring_2027_timetable"
        elif any(k in lower_q for k in ["current group", "mera group", "my group", "apna group"]):
            action = "student_group"
        elif any(k in lower_q for k in ["kis room", "maths tutorial", "tutorial room", "practical room"]) or ("room" in lower_q and any(c in lower_q for c in ["math", "mat", "ced", "mfd", "med", "ece", "soe", "tutorial", "practical", "lecture"])):
            action = "course_room_lookup"
        elif any(k in lower_q for k in ["next semester", "semester kab start", "semester start", "semester status", "autosync status", "auto-sync"]):
            action = "semester_status"
        elif any(k in lower_q for k in ["aaj college hai", "aaj class hai"]):
            action = "schedule"

    intelligence_actions = {
        "intelligence_status", "notices", "pause_monitoring",
        "resume_monitoring", "check_college_mail", "college_settings",
    }
    from actions.college_controls import command_action, run_college_action
    requested = command_action(query)
    if action in intelligence_actions or (requested and requested in intelligence_actions):
        return run_college_action(requested or action)

    cfg = load_college_config()

    if action in ["enable", "status", "toggle"]:
        cfg["college_mode_enabled"] = True
        cfg["attendance_official"] = False
        cfg["attendance_source"] = "USER_REPORTED"
        save_college_config(cfg)
        msg = "College Mode is active, Boss. Timetable, assignments, attendance, exams, and lecture notes are ready."
        return {
            "success": True,
            "action": action,
            "message": msg,
            "verified": True,
            "config": {
                "university": cfg.get("university_name"),
                "semester": cfg.get("semester"),
                "courses_count": len(cfg.get("courses", [])),
                "pending_assignments": sum(1 for a in cfg.get("assignments", []) if a.get("status", "").lower() != "completed"),
                "upcoming_exams": len(cfg.get("exams", [])),
            },
        }

    elif action in ["schedule", "timetable"]:
        from actions.college_schedule import schedule_query_engine
        res = schedule_query_engine.query_schedule_natural(query or params.get("day", ""))
        return res

    elif action in ["import_timetable", "set_timetable"]:
        from actions.college_schedule import schedule_query_engine
        raw_tt = params.get("timetable")
        if isinstance(raw_tt, str):
            try:
                raw_tt = json.loads(raw_tt)
            except Exception:
                pass
        if not isinstance(raw_tt, dict):
            return {"success": False, "message": "Timetable must be a valid dictionary of day -> classes."}
        try:
            ok = schedule_query_engine.store.import_timetable(raw_tt, force=bool(params.get("force", False)))
            if ok:
                return {"success": True, "message": f"Successfully imported timetable with {len(raw_tt)} active days, Boss."}
            return {"success": False, "message": "Failed to save imported timetable."}
        except ValueError as ve:
            if "SCHEDULE_CONFLICT" in str(ve):
                return {"success": False, "status": "SCHEDULE_CONFLICT", "error": "SCHEDULE_CONFLICT", "message": str(ve)}
            return {"success": False, "message": str(ve)}

    elif action in ["update_class", "reschedule_class"]:
        from actions.college_schedule import schedule_query_engine
        day = params.get("day") or "Monday"
        time_slot = params.get("time") or params.get("time_slot") or "09:00 - 10:00"
        course = params.get("course") or "General"
        room = params.get("room") or "TBD"
        ok = schedule_query_engine.store.update_class_slot(day=day, time_slot=time_slot, course=course, room=room)
        if ok:
            return {"success": True, "message": f"Updated {course} on {day} at {time_slot} ({room}), Boss."}
        return {"success": False, "message": "Failed to update class slot."}

    elif action in ["assignments", "deadlines"]:
        asgs = cfg.get("assignments", [])
        pending = [a for a in asgs if a.get("status", "").lower() != "completed"]
        now = get_kolkata_now()
        active_pending = []
        overdue_items = []
        for a in pending:
            due_str = a.get("due_date", "")
            try:
                due_dt = datetime.strptime(due_str, "%Y-%m-%d")
                delta = (due_dt.date() - now.date()).days
                a["days_left"] = delta
                if delta < 0:
                    a["status"] = "Overdue"
                    overdue_items.append(a)
                else:
                    active_pending.append(a)
            except Exception:
                a["days_left"] = "Unknown"
                active_pending.append(a)

        all_pending = active_pending + overdue_items
        if not all_pending:
            msg = "You have no pending assignments right now, Boss. Everything is up to date!"
        else:
            items = []
            for a in active_pending:
                items.append(f"• [{a.get('course')}] {a.get('title')} (Due: {a.get('due_date')}, {a.get('days_left')} day(s) left)")
            for a in overdue_items:
                items.append(f"• [{a.get('course')}] {a.get('title')} (Due: {a.get('due_date')}, OVERDUE by {abs(a['days_left'])} day(s))")
            overdue_note = f" ({len(overdue_items)} overdue)" if overdue_items else ""
            msg = f"You have {len(all_pending)} pending assignment(s){overdue_note}, Boss:\n" + "\n".join(items)

        return {
            "success": True,
            "action": action,
            "assignments": all_pending,
            "active_assignments": active_pending,
            "overdue_assignments": overdue_items,
            "message": msg,
            "verified": True
        }

    elif action == "add_assignment":
        title = params.get("title", "New Assignment")
        course = str(params.get("course", "General")).upper()
        due_date = params.get("due_date") or (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d")

        new_asg = {
            "id": f"ASG-{len(cfg.get('assignments', [])) + 1}",
            "course": course,
            "title": title,
            "due_date": due_date,
            "status": "Pending",
        }
        cfg.setdefault("assignments", []).append(new_asg)
        cfg["attendance_official"] = False
        cfg["attendance_source"] = "USER_REPORTED"
        save_college_config(cfg)

        # Schedule durable reminder 1 day prior (Asia/Kolkata aware)
        reminder_outcome: Dict[str, Any] = {"success": False, "status": "NOT_ELIGIBLE", "eligible": False}
        try:
            due_dt = datetime.strptime(due_date, "%Y-%m-%d").replace(tzinfo=_kolkata_tz())
            reminder_dt = (due_dt - timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
            if reminder_dt > get_kolkata_now():
                reminder_outcome = _schedule_academic_reminder(
                    message=f"Academic Reminder: Assignment '{title}' ({course}) is due tomorrow!",
                    target_time=reminder_dt,
                )
        except Exception as exc:
            reminder_outcome = {"success": False, "status": "INVALID_DATE", "eligible": False, "error": type(exc).__name__}

        rem_note = (
            "Durable reminder registered, Boss."
            if reminder_outcome.get("success")
            else ("Reminder time already passed." if not reminder_outcome.get("eligible") else "Warning: reminder scheduling failed.")
        )
        msg = f"Added assignment '{title}' for {course}, due {due_date}. {rem_note}"
        return {
            "success": True if (not reminder_outcome.get("eligible") or reminder_outcome.get("success")) else False,
            "action": action,
            "assignment": new_asg,
            "reminder": reminder_outcome,
            "message": msg,
            "verified": bool(not reminder_outcome.get("eligible") or reminder_outcome.get("success")),
        }

    elif action in ["complete_assignment", "mark_completed", "finish_assignment"]:
        target = (params.get("id") or params.get("title") or query or "").lower().strip()
        asgs = cfg.get("assignments", [])
        for a in asgs:
            if target and (target in a.get("id", "").lower() or target in a.get("title", "").lower() or target in a.get("course", "").lower()):
                a["status"] = "Completed"
                save_college_config(cfg)
                return {"success": True, "action": action, "assignment": a, "message": f"Marked assignment '{a.get('title')}' as Completed, Boss.", "verified": True}

        # If not specified, mark earliest pending
        for a in asgs:
            if a.get("status", "").lower() != "completed":
                a["status"] = "Completed"
                save_college_config(cfg)
                return {"success": True, "action": action, "assignment": a, "message": f"Marked assignment '{a.get('title')}' ({a.get('course')}) as Completed, Boss.", "verified": True}

        return {"success": False, "action": action, "message": "No pending assignments found to mark complete.", "verified": False}

    elif action in ["exams", "exam_schedule"]:
        exams = cfg.get("exams", [])
        now = get_kolkata_now()
        upcoming = []
        past = []
        for e in exams:
            e_date = e.get("date", "")
            try:
                dt = datetime.strptime(e_date, "%Y-%m-%d")
                delta = (dt.date() - now.date()).days
                e_copy = dict(e)
                e_copy["days_left"] = delta
                if delta >= 0:
                    upcoming.append(e_copy)
                else:
                    e_copy["status"] = "Concluded"
                    past.append(e_copy)
            except Exception:
                e_copy = dict(e)
                e_copy["days_left"] = "Unknown"
                upcoming.append(e_copy)

        if not upcoming:
            msg = "No upcoming exams scheduled, Boss."
        else:
            items = [
                f"• [{e.get('course')}] {e.get('title')} on {e.get('date')} ({e.get('days_left')} day(s) left)"
                for e in upcoming
            ]
            msg = f"Upcoming Exams ({len(upcoming)} scheduled), Boss:\n" + "\n".join(items)
        return {
            "success": True,
            "action": action,
            "exams": upcoming,
            "upcoming_exams": upcoming,
            "past_exams": past,
            "message": msg,
            "verified": True
        }

    elif action == "add_exam":
        course = str(params.get("course", "General")).upper().strip() or "GENERAL"
        title = str(params.get("title") or f"{course} Examination").strip()
        raw_date = params.get("date")
        now_ist = get_kolkata_now()
        date_str = str(raw_date).strip() if raw_date is not None else (now_ist + timedelta(days=14)).strftime("%Y-%m-%d")
        room = str(params.get("room") or "TBD").strip()

        try:
            exam_dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=_kolkata_tz())
        except (ValueError, TypeError):
            return {
                "success": False,
                "verified": False,
                "status": "INVALID_DATE",
                "action": action,
                "exam_save": {"success": False, "status": "INVALID_DATE", "error": "Expected YYYY-MM-DD date"},
                "three_day_reminder": {"success": False, "status": "SKIPPED", "eligible": False},
                "one_day_reminder": {"success": False, "status": "SKIPPED", "eligible": False},
                "message": f"Invalid exam date '{date_str}'. Please use YYYY-MM-DD.",
            }

        exams_list = cfg.setdefault("exams", [])
        req_id = str(params.get("id") or "").strip()
        existing = None
        for item in exams_list:
            if req_id and item.get("id") == req_id:
                existing = item
                break
            if str(item.get("course", "")).upper() == course and str(item.get("title", "")).casefold() == title.casefold():
                existing = item
                break

        rescheduled_from = None
        duplicate_exam = False
        if existing is not None:
            old_date = str(existing.get("date") or "")
            if old_date == date_str and not params.get("reschedule"):
                duplicate_exam = True
                new_exam = existing
            else:
                rescheduled_from = old_date
                existing["date"] = date_str
                existing["room"] = room
                new_exam = existing
        else:
            new_exam = {
                "id": req_id or f"EXAM-{len(exams_list) + 1}",
                "course": course,
                "title": title,
                "date": date_str,
                "room": room,
            }
            exams_list.append(new_exam)

        exam_saved = True
        exam_save_status = "ALREADY_EXISTS" if duplicate_exam else ("UPDATED" if rescheduled_from else "SAVED")
        if not duplicate_exam:
            cfg["attendance_official"] = False
            cfg["attendance_source"] = "USER_REPORTED"
            exam_saved = save_college_config(cfg)
            exam_save_status = exam_save_status if exam_saved else "FAILED"

        if not exam_saved:
            return {
                "success": False,
                "verified": False,
                "status": "EXAM_SAVE_FAILED",
                "action": action,
                "exam_save": {"success": False, "status": "FAILED", "exam_id": new_exam["id"]},
                "three_day_reminder": {"success": False, "status": "SKIPPED", "eligible": False},
                "one_day_reminder": {"success": False, "status": "SKIPPED", "eligible": False},
                "message": f"Could not save exam '{title}' for {course}; no reminders were scheduled.",
            }

        # On reschedule, cancel prior pending alarms tied to the previous date.
        if rescheduled_from:
            try:
                from core.reminder_scheduler import ReminderScheduler, ReminderStatus
                sched = ReminderScheduler()
                for off in (3, 1):
                    old_rid = _stable_exam_reminder_id(new_exam["id"], off, rescheduled_from)
                    if old_rid in sched._reminders and sched._reminders[old_rid].status == ReminderStatus.PENDING:
                        sched.cancel_reminder(old_rid)
            except Exception as exc:
                logger.warning("operation=exam_reschedule phase=cancel_old outcome=error exception_class=%s", type(exc).__name__)

        exam_id = new_exam["id"]
        rem_3d_dt = (exam_dt - timedelta(days=3)).replace(hour=9, minute=0, second=0, microsecond=0)
        rem_1d_dt = (exam_dt - timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)

        three_day_outcome = _schedule_academic_reminder(
            message=f"Exam Alert: {course} {title} is in 3 days on {date_str} ({room})",
            target_time=rem_3d_dt,
            stable_id=_stable_exam_reminder_id(exam_id, 3, date_str),
        )
        one_day_outcome = _schedule_academic_reminder(
            message=f"Final Exam Prep: {course} {title} is TOMORROW! Room: {room}",
            target_time=rem_1d_dt,
            stable_id=_stable_exam_reminder_id(exam_id, 1, date_str),
        )

        eligible_outcomes = [o for o in (three_day_outcome, one_day_outcome) if o.get("eligible")]
        failed_labels = []
        if three_day_outcome.get("eligible") and not three_day_outcome.get("success"):
            failed_labels.append("3-day")
        if one_day_outcome.get("eligible") and not one_day_outcome.get("success"):
            failed_labels.append("1-day")

        partial_failure = bool(failed_labels)
        all_eligible_ok = not partial_failure
        if partial_failure:
            status_code = "PARTIAL_REMINDER_FAILURE" if len(failed_labels) < len(eligible_outcomes) else "REMINDERS_FAILED"
            msg = (
                f"Saved exam '{title}' for {course} on {date_str}, "
                f"but {', '.join(failed_labels)} reminder scheduling failed (not scheduled)."
            )
        else:
            status_code = "EXAM_AND_REMINDERS_VERIFIED" if eligible_outcomes else "EXAM_SAVED_NO_FUTURE_ALARMS"
            msg = (
                f"Added exam '{title}' for {course} on {date_str}. Review reminders scheduled, Boss."
                if eligible_outcomes
                else f"Saved exam '{title}' for {course} on {date_str}. No future reminder window remained."
            )

        return {
            "success": all_eligible_ok,
            "verified": all_eligible_ok,
            "status": status_code,
            "partial_failure": partial_failure,
            "action": action,
            "exam": new_exam,
            "exam_save": {"success": True, "status": exam_save_status, "exam_id": exam_id, "duplicate": duplicate_exam},
            "three_day_reminder": three_day_outcome,
            "one_day_reminder": one_day_outcome,
            "message": msg,
        }

    elif action in ("reconcile_exam_reminders", "reconcile_reminders"):
        now_ist = get_kolkata_now()
        exams = cfg.get("exams", []) or []
        created_count = 0
        already_count = 0
        skipped_cancelled = 0
        skipped_past = 0
        failed_count = 0
        results: List[Dict[str, Any]] = []
        for ex in exams:
            if str(ex.get("status") or "").lower() == "cancelled":
                continue
            eid = str(ex.get("id") or "")
            course = str(ex.get("course") or "GENERAL").upper()
            title = str(ex.get("title") or f"{course} Examination")
            dstr = str(ex.get("date") or "")
            room = str(ex.get("room") or "TBD")
            try:
                edt = datetime.strptime(dstr, "%Y-%m-%d").replace(tzinfo=_kolkata_tz())
            except (ValueError, TypeError):
                failed_count += 1
                results.append({"exam_id": eid, "status": "INVALID_DATE"})
                continue
            for offset, hour, tmpl in (
                (3, 9, f"Exam Alert: {course} {title} is in 3 days on {dstr} ({room})"),
                (1, 18, f"Final Exam Prep: {course} {title} is TOMORROW! Room: {room}"),
            ):
                rem_dt = (edt - timedelta(days=offset)).replace(hour=hour, minute=0, second=0, microsecond=0)
                out = _schedule_academic_reminder(
                    message=tmpl,
                    target_time=rem_dt,
                    stable_id=_stable_exam_reminder_id(eid, offset, dstr),
                )
                st = out.get("status")
                if st == "SCHEDULED":
                    created_count += 1
                elif st == "ALREADY_SCHEDULED":
                    already_count += 1
                elif st == "CANCELLED_BY_USER":
                    skipped_cancelled += 1
                elif st == "PAST_DUE":
                    skipped_past += 1
                else:
                    failed_count += 1
                results.append({"exam_id": eid, "offset_days": offset, **out})
        ok = failed_count == 0
        return {
            "success": ok,
            "verified": ok,
            "action": action,
            "created_count": created_count,
            "already_scheduled_count": already_count,
            "skipped_cancelled_count": skipped_cancelled,
            "skipped_past_count": skipped_past,
            "failed_count": failed_count,
            "results": results,
            "message": f"Reconciled exam reminders: {created_count} created, {already_count} kept, {failed_count} failed.",
        }

    elif action in ["attendance", "attendance_status"]:
        from actions.college_erp import fresh_official_attendance

        att_data = cfg.get("attendance", {})
        provenance = "OFFICIAL_VERIFIED" if cfg.get("attendance_official") else "USER_REPORTED"
        att_data = {course: stats for course, stats in att_data.items()
                    if stats.get("total", 0) > 0 and 0 <= stats.get("attended", 0) <= stats["total"]}
        if not att_data:
            return {"success": True, "verified": False, "status": "NO_ATTENDANCE_TOTALS",
                    "action": action, "details": {}, "message": "No attendance totals are available."}

        summary_lines = []
        overall_attended = 0
        overall_total = 0
        details = {}
        course_names = {c.get("code", ""): c.get("name", "") for c in cfg.get("courses", []) if c.get("code")}

        for course, stats in att_data.items():
            att = stats.get("attended", 0)
            tot = stats.get("total", 0)
            pct = round((att / tot * 100), 1) if tot > 0 else 100.0
            overall_attended += att
            overall_total += tot
            c_title = course_names.get(course, "")
            label = f"{course} ({c_title})" if c_title else course

            if pct >= 75.0:
                status = "SAFE"
                bunk_margin = max(0, (4 * att - 3 * tot) // 3) if tot > 0 else 0
                classes_needed = 0
                line = f"• {label}: {pct}% ({att}/{tot}) — SAFE (Allowable absences: {bunk_margin} class(es)) [{provenance}]"
            else:
                status = "WARNING" if pct >= 65.0 else "CRITICAL"
                bunk_margin = 0
                classes_needed = max(0, 3 * tot - 4 * att)
                line = f"• {label}: {pct}% ({att}/{tot}) — {status}! (Must attend next {classes_needed} class(es)) [{provenance}]"

            details[course] = {
                "course_name": c_title or course,
                "attended": att,
                "total": tot,
                "percentage": pct,
                "status": status,
                "bunk_margin": bunk_margin,
                "allowable_absences": bunk_margin,
                "classes_needed": classes_needed,
                "provenance": provenance
            }
            summary_lines.append(line)

        overall_pct = round((overall_attended / overall_total * 100), 1) if overall_total > 0 else 100.0
        last_verified_sync = cfg.get("last_verified_sync")
        sync_note = f"Last verified ERP sync: {last_verified_sync}" if last_verified_sync else "No official ERP snapshot verified yet"
        if cfg.get("attendance_official") and not fresh_official_attendance(cfg):
            sync_note = f"Saved attendance may be out of date. {sync_note}"
        from actions.college_schedule import schedule_query_engine
        upcoming_today = schedule_query_engine.get_today_schedule(get_kolkata_now()).get("classes", [])
        header = f"College Attendance Report (Overall: {overall_pct}% · {overall_attended}/{overall_total} classes — {provenance}; {sync_note}):\n"
        msg = header + "\n".join(summary_lines)

        target_course = (params.get("course") or "").upper().strip()
        if not target_course and query:
            for c in att_data.keys():
                if c.lower() in query.lower() or c.split()[0].lower() in query.lower():
                    target_course = c
                    break

        try:
            from core.language_policy import detect_turn_language
            lang = detect_turn_language(query or "").language
        except Exception:
            lang = "hinglish"

        if target_course and target_course in details:
            c_info = details[target_course]
            if lang == "english":
                if c_info["status"] == "SAFE":
                    tailored_msg = f"Your {target_course} attendance is {c_info['percentage']}% ({c_info['attended']}/{c_info['total']}) — SAFE. Bunk margin: {c_info['bunk_margin']} class(es) [{provenance}]."
                else:
                    tailored_msg = f"Your {target_course} attendance is {c_info['percentage']}% ({c_info['attended']}/{c_info['total']}) — {c_info['status']}. You need {c_info['classes_needed']} more class(es) [{provenance}]."
            elif lang == "hindi":
                if c_info["status"] == "SAFE":
                    tailored_msg = f"{target_course} में आपकी उपस्थिति {c_info['percentage']}% ({c_info['attended']}/{c_info['total']}) है — SAFE। अतिरिक्त मार्जिन: {c_info['bunk_margin']} क्लास [{provenance}]।"
                else:
                    tailored_msg = f"{target_course} में आपकी उपस्थिति {c_info['percentage']}% ({c_info['attended']}/{c_info['total']}) है — {c_info['status']}! अगली {c_info['classes_needed']} क्लास अटेंड करनी होंगी [{provenance}]।"
            else:
                if c_info["status"] == "SAFE":
                    tailored_msg = f"Boss, {target_course} mein aapki attendance {c_info['percentage']}% hai ({c_info['attended']}/{c_info['total']}) — SAFE status. Bunk margin: {c_info['bunk_margin']} class(es) [{provenance}]."
                else:
                    tailored_msg = f"Boss, {target_course} mein attendance {c_info['percentage']}% hai ({c_info['attended']}/{c_info['total']}) — {c_info['status']}! Agli {c_info['classes_needed']} classes attend karni padengi [{provenance}]."
            tailored_msg += f" ({sync_note})"
            return {
                "success": True,
                "action": action,
                "course": target_course,
                "percentage": c_info["percentage"],
                "course_details": c_info,
                "overall_percentage": overall_pct,
                "overall_attended": overall_attended,
                "overall_total": overall_total,
                "upcoming_classes": upcoming_today,
                "last_verified_sync": last_verified_sync,
                "details": details,
                "message": tailored_msg,
                "provenance": provenance,
                "is_official": provenance == "OFFICIAL_VERIFIED",
                "verified": True
            }

        if lang == "english":
            status_voice = f"Your overall college attendance is {overall_pct}% ({overall_attended}/{overall_total} classes) [{provenance}]."
            if not cfg.get("attendance_official"):
                status_voice += f" Note: this record is currently an offline USER_REPORTED estimate ({sync_note})."
            else:
                status_voice += f" Official ERP records verified ({sync_note})."
        elif lang == "hindi":
            status_voice = f"आपकी कुल कॉलेज उपस्थिति {overall_pct}% ({overall_attended}/{overall_total} क्लास) है [{provenance}]।"
            if not cfg.get("attendance_official"):
                status_voice += f" नोट: यह रिकॉर्ड अभी USER_REPORTED ऑफ़लाइन अनुमान है ({sync_note})।"
            else:
                status_voice += f" आधिकारिक ERP रिकॉर्ड सत्यापित हैं ({sync_note})।"
        else:
            status_voice = f"Boss, aapki overall college attendance {overall_pct}% ({overall_attended}/{overall_total} classes) hai [{provenance}]."
            if not cfg.get("attendance_official"):
                status_voice += (
                    f" Note: Yeh record currently USER_REPORTED offline estimate hai ({sync_note}). "
                    f"Overall margin ko kisi individual course mein miss karne ke liye use na karein."
                )
                status_voice += " Course margins: " + ", ".join(
                    f"{course} {row['bunk_margin']}" for course, row in sorted(details.items())) + "."
            else:
                status_voice += f" ERP official records verified hain ({sync_note})."

        return {
            "success": True,
            "action": action,
            "overall_percentage": overall_pct,
            "overall_attended": overall_attended,
            "overall_total": overall_total,
            "upcoming_classes": upcoming_today,
            "last_verified_sync": last_verified_sync,
            "details": details,
            "message": msg,
            "spoken_summary": status_voice,
            "provenance": provenance,
            "is_official": provenance == "OFFICIAL_VERIFIED",
            "verified": True
        }

    elif action == "mark_attendance":
        course = str(params.get("course") or "").upper().strip()
        attended = bool(params.get("attended", True))
        if not course:
            return {"success": False, "message": "Course code is required to mark attendance."}

        att_data = cfg.setdefault("attendance", {})
        c_stats = att_data.setdefault(course, {"attended": 0, "total": 0})
        c_stats["total"] = c_stats.get("total", 0) + 1
        if attended:
            c_stats["attended"] = c_stats.get("attended", 0) + 1

        cfg["attendance_official"] = False
        cfg["attendance_source"] = "USER_REPORTED"
        save_college_config(cfg)
        pct = round(c_stats["attended"] / c_stats["total"] * 100, 1)
        res_str = "Present" if attended else "Absent"
        return {"success": True, "action": action, "course": course, "attended": attended, "percentage": pct, "message": f"Marked {res_str} for {course}. New attendance: {pct}% ({c_stats['attended']}/{c_stats['total']}), Boss."}

    elif action == "semester_progress":
        prog = cfg.get("semester_progress", {})
        sem_name = cfg.get("semester", "Current Semester")
        start_str = prog.get("start_date", "2026-08-01")
        end_str = prog.get("end_date", "2026-12-15")

        now = datetime.now()
        try:
            start_dt = datetime.strptime(start_str, "%Y-%m-%d")
            end_dt = datetime.strptime(end_str, "%Y-%m-%d")
            total_days = max(1, (end_dt - start_dt).days)
            elapsed_days = max(0, min(total_days, (now - start_dt).days))
            progress_pct = round((elapsed_days / total_days) * 100, 1)
            weeks_left = max(0, (end_dt.date() - now.date()).days // 7)
        except Exception:
            progress_pct = 50.0
            weeks_left = 6

        req_credits = prog.get("total_credits_required", 24)
        cur_credits = prog.get("current_credits", 16)

        msg = (
            f"Semester Progress ({sem_name}):\n"
            f"• Timeline: {progress_pct}% completed ({weeks_left} weeks remaining)\n"
            f"• Credits: {cur_credits}/{req_credits} earned\n"
            f"• Enrolled Courses: {len(cfg.get('courses', []))}"
        )
        return {
            "success": True,
            "action": action,
            "progress_percentage": progress_pct,
            "weeks_left": weeks_left,
            "credits_earned": cur_credits,
            "credits_required": req_credits,
            "message": msg,
            "verified": True,
        }

    elif action in ["summarize_notes", "lecture_notes"]:
        text_content = params.get("text", "")
        file_path_str = params.get("path") or params.get("file_path")

        if file_path_str:
            try:
                p = Path(file_path_str)
                text_content = extract_text_from_document(p)
            except Exception as e:
                return {"success": False, "message": f"Could not read document: {e}"}

        if not text_content:
            text_content = query

        if not text_content:
            return {"success": False, "action": action, "message": "No note content or file path provided to summarize."}

        try:
            from core.ai_multitier_engine import get_ai_engine
            ai_brain = get_ai_engine()
            res = ai_brain.generate_response(
                prompt=f"Summarize these academic lecture notes concisely into core definitions, key formulas, concepts, and high-yield exam takeaways:\n\n{text_content[:6000]}",
                system_override="You are JARVIS's academic study assistant. Provide clean, structured revision notes.",
            )
            summary_text = res.get("text", "").strip() if isinstance(res, dict) else str(res).strip()
            return {"success": True, "action": action, "summary": summary_text, "message": summary_text, "verified": True}
        except Exception as e:
            return {"success": False, "action": action, "message": f"Summarization failed: {e}"}

    elif action == "generate_flashcards":
        topic = params.get("topic") or query or "General Engineering"
        file_path_str = params.get("path") or params.get("file_path")
        context_text = ""
        if file_path_str:
            try:
                context_text = extract_text_from_document(Path(file_path_str))[:3000]
            except Exception:
                pass

        try:
            from core.ai_multitier_engine import get_ai_engine
            ai_brain = get_ai_engine()
            prompt = f"Generate 5 key Q&A study flashcards for topic: {topic}.\n"
            if context_text:
                prompt += f"Source Context:\n{context_text}\n"
            prompt += "Format:\nQ1: ...\nA1: ...\nQ2: ..."

            res = ai_brain.generate_response(
                prompt=prompt,
                system_override="You are a study assistant. Generate clear, memorable flashcards for exam preparation.",
            )
            flashcards = res.get("text", "").strip() if isinstance(res, dict) else str(res).strip()
            return {"success": True, "action": action, "flashcards": flashcards, "message": flashcards, "verified": True}
        except Exception as e:
            return {"success": False, "action": action, "message": f"Flashcard generation failed: {e}"}

    elif action in ["briefing", "morning_briefing"]:
        from actions.college_schedule import schedule_query_engine
        today_info = schedule_query_engine.get_today_schedule()
        classes = today_info.get("classes", [])
        day_name = today_info.get("day", "")

        asgs = cfg.get("assignments", [])
        pending = [a for a in asgs if a.get("status", "").lower() != "completed"]

        exams = cfg.get("exams", [])
        upcoming_exams = []
        now = datetime.now()
        for e in exams:
            try:
                dt = datetime.strptime(e.get("date", ""), "%Y-%m-%d")
                d_left = (dt.date() - now.date()).days
                if 0 <= d_left <= 7:
                    e_copy = dict(e)
                    e_copy["days_left"] = d_left
                    upcoming_exams.append(e_copy)
            except Exception:
                pass

        # Check attendance warnings
        from actions.college_erp import fresh_official_attendance
        att_warnings = []
        if fresh_official_attendance(cfg):
            for course, stats in cfg.get("attendance", {}).items():
                tot = stats.get("total", 0)
                att = stats.get("attended", 0)
                if tot > 0 and 0 <= att <= tot and 4 * att < 3 * tot:
                    att_warnings.append(f"{course} ({round(att/tot*100, 1)}%)")

        speech_parts = [f"Good morning Boss! Aaj {day_name} hai."]
        if classes:
            first_cls = classes[0]
            speech_parts.append(
                f"Aaj aapki {len(classes)} classes scheduled hain. Pehli class {first_cls.get('course_name', first_cls.get('course_code'))} "
                f"subah {first_cls.get('time', '').split('-')[0].strip()} baje room {first_cls.get('room')} mein hai."
            )
        else:
            speech_parts.append("Aaj aapki koi classes scheduled nahi hain, din free hai.")

        if pending:
            speech_parts.append(f"Aapke paas {len(pending)} pending assignments hain.")
        if upcoming_exams:
            speech_parts.append(f"Dhyaan rahe, agle 7 dino mein {len(upcoming_exams)} exam(s) scheduled hain.")
        if att_warnings:
            speech_parts.append(f"Warning: Attendance alert for {', '.join(att_warnings)} — 75% se kam chal rahi hai.")

        spoken_briefing = " ".join(speech_parts)
        if speak:
            try:
                speak(spoken_briefing)
            except Exception:
                pass

        return {
            "success": True,
            "action": action,
            "spoken_summary": spoken_briefing,
            "today_classes": classes,
            "pending_assignments": pending,
            "upcoming_exams": upcoming_exams,
            "attendance_warnings": att_warnings,
            "message": spoken_briefing,
            "verified": True,
        }

    elif action in ["mail_status", "email_status"]:
        from agent.awareness.college_google import GoogleCollegeAccount
        from agent.awareness.college_outlook import MicrosoftCollegeAccount
        gmail_acct = GoogleCollegeAccount("gmail")
        outlook_acct = MicrosoftCollegeAccount()

        gmail_connected = gmail_acct.token_file.exists()
        outlook_connected = outlook_acct.token_file.exists()

        status_desc = {
            "gmail": "CONNECTED" if gmail_connected else "PENDING_USER_AUTHORIZATION",
            "outlook": "CONNECTED" if outlook_connected else "PENDING_USER_AUTHORIZATION",
        }
        msg = (
            f"Academic Email Integration Status:\n"
            f"• Gmail: {status_desc['gmail']}\n"
            f"• Microsoft 365 / Outlook: {status_desc['outlook']}\n"
            f"Note: User authorization via OAuth loopback is required to connect institutional mailboxes."
        )
        return {"success": True, "action": action, "providers": status_desc, "message": msg, "verified": True}

    elif action in ["sync_erp", "erp_sync"]:
        from actions.college_erp import snu_erp_sync
        res = snu_erp_sync.sync_erp_data(force_refresh=bool(params.get("force", False)))
        return res

    elif action in ["erp_status", "snu_portal_status"]:
        from actions.college_erp import snu_erp_sync
        return {"success": True, "action": action, **snu_erp_sync.get_sync_status()}

    elif action in ["open_erp", "launch_erp", "connect_erp", "login_erp"]:
        from actions.college_erp import snu_erp_sync
        return snu_erp_sync.launch_portal_in_browser()

    elif action in ["sync_notices", "poll_notices", "fetch_notices"]:
        from agent.awareness.college_google import GoogleCollegeAccount
        from actions.college_intelligence import get_college_intelligence
        intel = get_college_intelligence()
        target_email = params.get("email") or intel.config()["email"]
        res = intel.poll(target_email=target_email)
        return res

    elif action in ["unified_briefing", "daily_briefing", "academic_briefing"]:
        from actions.college_schedule import schedule_query_engine
        from actions.college_erp import snu_erp_sync
        from actions.college_intelligence import get_college_intelligence
        today_info = schedule_query_engine.get_today_schedule()
        classes = today_info.get("classes", [])
        day_name = today_info.get("day", "")

        notice_summary = "Koi naya unread college notice nahi hai."
        synced_notices = []
        cal_events = []
        try:
            intel = get_college_intelligence()
            intel_state = intel.state()
            synced_notices = list(intel_state.get("notices", {}).values())
            cal_events = intel_state.get("calendar_events", [])
            if synced_notices:
                notice_summary = f"College inbox mein {len(synced_notices)} synchronized notice(s) hain."
        except Exception:
            pass
        history_path = academic_root() / "memory" / "college_email_history.json"
        if not synced_notices and history_path.exists():
            try:
                hist = json.loads(history_path.read_text(encoding="utf-8"))
                seen_count = len(hist.get("seen_ids", []))
                if seen_count > 0:
                    notice_summary = f"{seen_count} college notices synchronized."
            except Exception:
                pass

        asgs = cfg.get("assignments", [])
        pending = [a for a in asgs if a.get("status", "").lower() != "completed"]
        now_dt = get_kolkata_now()
        exams = cfg.get("exams", [])
        upcoming_exams = []
        for e in exams:
            e_date = e.get("date", "")
            try:
                dt = datetime.strptime(e_date, "%Y-%m-%d")
                d_left = (dt.date() - now_dt.date()).days
                if d_left >= 0:
                    e_copy = dict(e)
                    e_copy["days_left"] = d_left
                    upcoming_exams.append(e_copy)
            except Exception:
                pass

        risk_res = snu_erp_sync.check_attendance_risk()

        parts = [f"Hello Boss, aaj {day_name} ka college briefing."]
        if classes:
            first_cls = classes[0]
            c_name = first_cls.get("course_name") or first_cls.get("course_code") or "Class"
            c_time = first_cls.get("time", "").split("-")[0].strip()
            c_room = first_cls.get("room", "G201")
            parts.append(f"Aaj aapki {len(classes)} classes hain; pehli {c_name} {c_time} par room {c_room} mein hai.")
        else:
            parts.append("Aaj aapki koi scheduled classes nahi hain.")

        parts.append(notice_summary)
        if cal_events:
            parts.append(f"Google Calendar par {len(cal_events)} event(s) synced hain.")
        if pending:
            parts.append(f"Aapke {len(pending)} pending assignments hain.")
        if upcoming_exams:
            parts.append(f"{len(upcoming_exams)} upcoming exam/quiz scheduled hai.")
        parts.append(risk_res.get("message", ""))

        spoken = " ".join(parts)
        if speak:
            try:
                speak(spoken)
            except Exception:
                pass

        return {
            "success": True,
            "action": action,
            "spoken_summary": spoken,
            "message": spoken,
            "today_classes": classes,
            "pending_assignments": pending,
            "upcoming_exams": upcoming_exams,
            "synced_notices": synced_notices[:10],
            "calendar_events": cal_events[:10],
            "attendance_risk": risk_res,
            "verified": True
        }

    elif action in ["miss_class_impact", "miss_class"]:
        from actions.college_erp import snu_erp_sync
        target = params.get("course") or ""
        if not target and query:
            for c in ["CSD", "SOE", "PHY", "SNS", "MAT", "ECE"]:
                if c.lower() in query.lower():
                    target = c
                    break
        if not target:
            target = "CSD"
        return snu_erp_sync.simulate_miss_class_impact(target)

    elif action in ["attendance_risk", "check_risk"]:
        from actions.college_erp import snu_erp_sync
        return snu_erp_sync.check_attendance_risk()

    elif action in ["next_class", "upcoming_class"]:
        from actions.college_schedule import schedule_query_engine
        try:
            from core.language_policy import detect_turn_language
            lang = detect_turn_language(query or "").language
        except Exception:
            lang = "hinglish"
        now_dt = get_kolkata_now()
        status_res = schedule_query_engine.get_current_or_next_class(now_dt)
        if status_res.get("status") == "current":
            cls = status_res["class"]
            c_name = cls.get("course_name") or cls.get("course_code")
            c_time = cls.get("time", "")
            c_room = cls.get("room", "")
            if lang == "english":
                msg = f"Right now you have {c_name} ({c_time}) in {c_room}."
            elif lang == "hindi":
                msg = f"अभी आपकी {c_name} क्लास {c_room} में चल रही है ({c_time})।"
            else:
                msg = f"Boss, abhi {c_name} ki class chal rahi hai ({c_time}) room {c_room} mein."
            return {
                "success": True,
                "action": action,
                "has_class": True,
                "status": "current",
                "next_class": cls,
                "current_class": cls,
                "message": msg,
                "verified": True
            }
        elif status_res.get("status") == "next":
            cls = status_res["class"]
            c_name = cls.get("course_name") or cls.get("course_code")
            c_time = cls.get("time", "")
            c_room = cls.get("room", "")
            day_str = f" ({status_res['day']})" if status_res.get("day") else ""
            if lang == "english":
                msg = f"Your next class is {c_name} at {c_time} in {c_room}{day_str}."
            elif lang == "hindi":
                msg = f"आपकी अगली क्लास {c_name} {c_room} में {c_time}{day_str} को है।"
            else:
                msg = f"Boss, next class {c_name} hai at {c_time} in room {c_room}{day_str}."
            return {
                "success": True,
                "action": action,
                "has_class": True,
                "status": "next",
                "next_class": cls,
                "message": msg,
                "verified": True
            }
        else:
            if lang == "english":
                msg = "You have no further classes scheduled today."
            elif lang == "hindi":
                msg = "आज आपकी कोई और क्लास निर्धारित नहीं है।"
            else:
                msg = "Aaj aapki koi further classes scheduled nahi hain, Boss."
            if status_res.get("academic_break"):
                msg = break_message(lang)
            return {"success": True, "action": action, "has_class": False, "status": "none", "message": msg, "verified": True}

    elif action in ["calendar_events", "upcoming_events", "google_calendar"]:
        from actions.college_intelligence import get_college_intelligence
        from agent.awareness.college_google import CollegeError
        intel = get_college_intelligence()
        try:
            cal = intel.fetch_calendar_events(days_ahead=int(params.get("days", 7)), max_results=int(params.get("limit", 15)))
            events = cal.get("all_events", [])
            slots = intel.suggest_scheduling_slots()
            if not events:
                msg = f"Boss, agle {params.get('days', 7)} dino mein Google Calendar par koi scheduled events nahi mile (timezone: {cal.get('timezone')})."
            else:
                lines = [
                    f"• {ev.get('event_date')} {ev.get('start_local', '')[11:16]} — {ev.get('summary')}"
                    for ev in events[:8]
                ]
                msg = f"Boss, Google Calendar par {len(events)} event(s) mile ({cal.get('timezone')}):\n" + "\n".join(lines)
            if slots and any(k in lower_q for k in ["free slot", "suggest", "schedule"]):
                slot_lines = [f"• {s['date']} ({s['day']}) {s['start']}-{s['end']}" for s in slots[:3]]
                msg += "\nSuggested free study slots:\n" + "\n".join(slot_lines)
            return {
                "success": True,
                "action": "calendar_events",
                "status": "CONNECTED",
                "events": events,
                "today_events": cal.get("today_events", []),
                "upcoming_events": cal.get("upcoming_events", []),
                "scheduling_suggestions": slots,
                "last_sync": cal.get("last_sync"),
                "message": msg,
                "verified": True,
            }
        except CollegeError as exc:
            err = str(exc)
            cached = intel.state().get("calendar_events", [])
            return {
                "success": False,
                "action": "calendar_events",
                "status": err,
                "error": err,
                "cached_events": cached,
                "message": f"Boss, Google Calendar read abhi available nahi hai ({err}). Connections → Google Calendar se read-only OAuth authorize karein.",
                "verified": False,
            }

    elif action in ["college_mail_summary", "check_college_mail", "college_mail"]:
        from actions.college_intelligence import get_college_intelligence
        from agent.awareness.college_google import CollegeError
        from agent.awareness.permissions import permission_manager
        intel = get_college_intelligence()
        cfg_intel = intel.config()
        email_addr = cfg_intel.get("email") or ""
        auth_state = intel.gmail.authorization_status(email_addr)

        if auth_state == "AUTHORIZATION_SAVED" and permission_manager.is_granted("EMAIL_READ"):
            try:
                summary = intel.check_mail_summary(limit=10)
                notices_list = summary.get("notices", [])
                recent_list = summary.get("recent_messages", [])
                if not notices_list and not recent_list:
                    msg = f"Boss, {email_addr} mailbox check kiya — koi naya college message ya unread notice nahi mila."
                elif notices_list:
                    recent_titles = [
                        f"• [{n.get('category', 'review')}] {n.get('title', 'Notice')} ({n.get('sender', '')})"
                        for n in notices_list[:5]
                    ]
                    msg = f"Boss, {email_addr} se {len(notices_list)} college notice(s) check kiye:\n" + "\n".join(recent_titles)
                else:
                    msg = f"Boss, {email_addr} se {len(recent_list)} recent message(s) check kiye; koi urgent college notice nahi tha."
                return {
                    "success": True,
                    "action": "college_mail_summary",
                    "status": "CONNECTED",
                    "account": email_addr,
                    "last_sync": summary.get("last_sync"),
                    "notices": notices_list,
                    "recent_messages": recent_list,
                    "message": msg,
                    "verified": True,
                }
            except CollegeError:
                pass

        state_intel = intel.state()
        notices_dict = state_intel.get("notices", {})

        if auth_state != "AUTHORIZATION_SAVED":
            msg = (
                f"Boss, university email ({email_addr or 'unconfigured'}) integration "
                f"ke liye authorization status '{auth_state}' hai. Connections -> College Gmail se client import aur sign-in complete karein."
            )
            return {
                "success": True,
                "action": "college_mail_summary",
                "status": "AUTHORIZATION_REQUIRED",
                "authorization_status": auth_state,
                "message": msg,
                "email": email_addr,
                "notices_count": len(notices_dict),
                "verified": True
            }

        if not notices_dict:
            msg = "Boss, college email se filhal koi naye unread notices nahi hain."
        else:
            recent_titles = [f"• {n.get('subject', 'Notice')} ({n.get('category', 'General')})" for n in list(notices_dict.values())[-5:]]
            msg = f"Boss, college se {len(notices_dict)} notice(s) synchronized hain:\n" + "\n".join(recent_titles)

        return {
            "success": True,
            "action": "college_mail_summary",
            "status": "CONNECTED",
            "notices": list(notices_dict.values()),
            "message": msg,
            "verified": True
        }

    elif action in ["start_background_sync", "start_erp_sync"]:
        from actions.college_erp import snu_erp_sync
        ok = snu_erp_sync.start_background_sync()
        return {
            "success": ok,
            "action": action,
            "background_sync": True,
            "message": "College ERP background synchronization started (hourly cycle, quiet hours 22:00-07:00 IST respected), Boss.",
            "verified": True
        }

    elif action in ["stop_background_sync", "stop_erp_sync"]:
        from actions.college_erp import snu_erp_sync
        ok = snu_erp_sync.stop_background_sync()
        return {
            "success": ok,
            "action": action,
            "background_sync": False,
            "message": "College ERP background synchronization stopped, Boss.",
            "verified": True
        }

    elif action in ["semester_status", "autosync_status"]:
        from actions.semester_autosync import get_semester_autosync
        eng = get_semester_autosync()
        summary = eng.status_summary()
        auto_str = "ON" if summary.get("auto_sync_enabled") else "OFF"
        rev_cnt = len(summary.get("open_review_items") or [])
        base_msg = eng.next_semester_status_message()
        if "auto" in lower_q or "status" in lower_q:
            msg = (
                f"Semester Auto-Sync {auto_str} hai, Boss. Active: {summary.get('active_semester')} "
                f"({summary.get('active_verification')}). {base_msg} Open review items: {rev_cnt}."
            )
        else:
            msg = base_msg
        return {
            "success": True,
            "action": action,
            "status_summary": summary,
            "message": msg,
            "verified": True,
        }

    elif action == "spring_2027_timetable":
        from actions.semester_autosync import get_semester_autosync, session_count, contact_hours
        eng = get_semester_autosync()
        data = eng.ensure_semester_records()
        spring = (data.get("semesters") or {}).get("Spring Semester 2027") or {}
        tt = spring.get("timetable") or {}
        reg_start = eng.status_summary().get("registrar_start") or spring.get("tentative_start") or "TBA"
        day_lines = []
        for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday"):
            rows_d = tt.get(d, [])
            if rows_d:
                slots_txt = ", ".join(f"{r.get('time')} {r.get('course')} ({r.get('room', 'TBA')})" for r in rows_d)
                day_lines.append(f"{d}: {slots_txt}")
        msg = (
            f"Spring Semester 2027 [{spring.get('status', 'DRAFT')}] — Group {spring.get('group', 'CSD17')} · "
            f"{session_count(tt)} sessions, {contact_hours(tt)} contact hours · Registrar commencement {reg_start} "
            f"(Personal ERP registration verification pending):\n" + "\n".join(day_lines)
        )
        return {"success": True, "action": action, "semester": spring, "message": msg, "verified": True}

    elif action == "student_group":
        from actions.semester_autosync import get_semester_autosync
        eng = get_semester_autosync()
        summary = eng.status_summary()
        prof = eng.ensure_student_profile()
        spring_grp = ((summary.get("semesters") or {}).get("Spring Semester 2027") or {}).get("group") or "CSD17"
        active_grp = summary.get("group") or "unverified"
        msg = (
            f"Boss, student profile: {prof.get('name')} ({prof.get('roll')}). "
            f"Active semester ({summary.get('active_semester')}) group: {active_grp}; "
            f"Spring 2027 draft group: {spring_grp} (official PeopleSoft registration verification pending)."
        )
        return {"success": True, "action": action, "profile": prof, "spring_group": spring_grp, "message": msg, "verified": True}

    elif action == "timetable_update_status":
        from actions.semester_autosync import get_semester_autosync
        eng = get_semester_autosync()
        summary = eng.status_summary()
        changes = summary.get("recent_changes") or []
        reviews = summary.get("open_review_items") or []
        last_ev = (summary.get("last_evaluation") or {}).get("at") or "never"
        if changes:
            msg = f"Haan Boss, {len(changes)} verified timetable change(s) recorded (last check {last_ev})."
        elif reviews:
            msg = (
                f"Boss, abhi koi permanent timetable update auto-apply nahi hua hai; {len(reviews)} item(s) verification/review "
                f"ke liye pending hain aur Spring 2027 DRAFT state mein hai (Registrar start {summary.get('registrar_start') or '2027-01-11'})."
            )
        else:
            msg = f"Abhi koi naya verified timetable update nahi aaya hai, Boss (last check {last_ev})."
        return {"success": True, "action": action, "status_summary": summary, "message": msg, "verified": True}

    elif action == "course_room_lookup":
        from actions.semester_autosync import get_semester_autosync
        eng = get_semester_autosync()
        data = eng.ensure_semester_records()
        is_tut = "tutorial" in lower_q or "tut" in lower_q
        is_prac = "practical" in lower_q or "lab" in lower_q
        q_norm = lower_q.replace("med 1001", "med 1001 mfd 1001").replace("med1001", "med 1001 mfd 1001").replace("mat 104", "mat 104 mat 1004").replace("mat104", "mat 1004")
        matches = []
        for sem_label in (data.get("active_semester") or data.get("semester"), "Spring Semester 2027"):
            rec = (data.get("semesters") or {}).get(sem_label) or {}
            st = rec.get("status") or "ACTIVE"
            for day, rows in (rec.get("timetable") or {}).items():
                for row in rows:
                    txt = f"{row.get('course','')} {row.get('name','')}".lower()
                    if ("math" in q_norm and ("mat" in txt or "math" in txt)) or any(w in txt for w in q_norm.split() if len(w) >= 3):
                        if is_tut and str(row.get("kind", "")).lower() != "tutorial":
                            continue
                        if is_prac and str(row.get("kind", "")).lower() != "practical":
                            continue
                        rm = row.get("room") or "TBA"
                        ver = "verified" if row.get("room_verified", True) and rm != "TBA" else "unverified / TBA"
                        matches.append(f"{sem_label} [{st}]: {day} {row.get('time')} {row.get('course')} ({row.get('kind', 'Class')}) -> Room {rm} ({ver})")
        msg = "Boss:\n" + "\n".join(matches[:4]) if matches else "Boss, matching class room abhi verified timetable mein nahi mila (TBA)."
        return {"success": True, "action": action, "matches": matches, "message": msg, "verified": True}

    elif action in ["check_timetable_updates", "evaluate_timetable_updates"]:
        from actions.semester_autosync import get_semester_autosync
        eng = get_semester_autosync()
        rep = eng.evaluate(reason="college_mode_check", manual=True)
        applied_cnt = len(rep.get("applied") or [])
        review_cnt = len(rep.get("review") or [])
        if applied_cnt:
            msg = f"Boss, {applied_cnt} verified timetable update apply kar diya hai."
        elif review_cnt:
            msg = f"Boss, {review_cnt} timetable update review ke liye ready hai — College tab se approve karein."
        else:
            msg = eng.next_semester_status_message() if not (rep.get("candidates")) else "Timetable checked; no new verified changes required."
        return {
            "success": True,
            "action": action,
            "evaluation": rep,
            "message": msg,
            "verified": True,
        }

    elif action == "semester_history":
        from actions.semester_autosync import get_semester_autosync
        hist = get_semester_autosync().semester_history()
        sems = list((hist.get("semesters") or {}).keys())
        return {
            "success": True,
            "action": action,
            "history": hist,
            "message": f"Boss, {len(sems)} semester record(s) archived/tracked: {', '.join(sems)}.",
            "verified": True,
        }

    elif action in ["restore_timetable_version", "restore_previous_timetable"]:
        from actions.semester_autosync import get_semester_autosync
        res = get_semester_autosync().restore_previous_version(params.get("semester"))
        return {
            "success": bool(res.get("success")),
            "action": action,
            **res,
            "message": (
                f"Boss, {res.get('semester')} ka timetable previous version ({res.get('restored_to')}) par restore ho gaya hai."
                if res.get("success")
                else f"No previous version available to restore ({res.get('status')})."
            ),
            "verified": bool(res.get("success")),
        }

    elif action == "set_semester_auto_sync":
        from actions.college_intelligence import get_college_intelligence
        enabled = bool(params.get("enabled", True))
        cfg_out = get_college_intelligence().configure({"semester_auto_sync": enabled})
        return {
            "success": True,
            "action": action,
            "semester_auto_sync": cfg_out.get("semester_auto_sync"),
            "message": f"Semester Auto-Sync {'enabled' if enabled else 'disabled'}, Boss.",
            "verified": True,
        }

    elif action == "set_semester_effective_date":
        from actions.semester_autosync import get_semester_autosync
        sem = params.get("semester") or "Spring Semester 2027"
        eff = params.get("effective_date") or params.get("date")
        res = get_semester_autosync().set_effective_date(sem, eff)
        return {
            "success": bool(res.get("success")),
            "action": action,
            **res,
            "message": f"{sem} effective date set to {eff}." if res.get("success") else f"Could not set effective date ({res.get('status')}).",
            "verified": bool(res.get("success")),
        }

    elif action == "sync_semester_calendar":
        from actions.semester_autosync import get_semester_autosync
        res = get_semester_autosync().sync_semester_calendar(
            approved=bool(params.get("approved", False)),
            cancel_previous=bool(params.get("cancel_previous", False)),
        )
        return {
            "success": bool(res.get("success")),
            "action": action,
            **res,
            "message": res.get("message") or (f"Synced {res.get('created', 0)} class events to Google Calendar ({res.get('semester')})." if res.get("success") else f"Calendar sync status: {res.get('status')}"),
            "verified": bool(res.get("success")),
        }

    elif action == "reconcile_class_reminders":
        from actions.semester_autosync import get_semester_autosync
        res = get_semester_autosync().reconcile_class_reminders()
        return {
            "success": True,
            "action": action,
            **res,
            "message": f"Reconciled class reminders: {res.get('scheduled', 0)} scheduled, {res.get('cancelled', 0)} cancelled.",
            "verified": True,
        }

    return {"success": False, "action": action, "message": f"Unknown College Mode action '{action}'.", "verified": False}
