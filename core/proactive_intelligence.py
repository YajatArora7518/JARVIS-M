"""core/proactive_intelligence.py
Proactive Academic, Mail, Quiz/Exam, Seating, Deadline & Class Schedule Intelligence.

Combines authorized College Google, Personal Google, SNU Timetable/Attendance,
Task deadlines, and Reminders cleanly without fabricating data or repeating alerts.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root

_LEDGER_LOCK = threading.RLock()
_MAIL_CACHE_LOCK = threading.RLock()
_MAIL_ANALYSIS_CACHE: Dict[tuple, List[Dict[str, Any]]] = {}


def _stat_sig(path: Path) -> tuple:
    try:
        st = path.stat()
        return (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        return (str(path), 0, -1)

SPAM_RE = re.compile(
    r"\b(?:unsubscribe|promotional|discount|coupon|sale\s+ends|limited\s+time\s+offer|marketing|newsletter|opt[- ]out|black\s+friday|cyber\s+monday|presented\s+by|recharge\s+zone|quizlet|trivia\s+contest)\b",
    re.I,
)

FEEDBACK_NOISE_RE = re.compile(
    r"\b(?:feedback\b|course\s+evaluation|trivia|survey\b|chair\s+replacement|shuttle\s+booking|dance\s+floor|ticket#\d+|bioscience\s+forum|philosophia|colloquium\s+lecture|leadership\s+series)\b",
    re.I,
)

ACADEMIC_RULES = (
    ("seating", re.compile(r"\b(?:sitting\s+arrangement|seating\s+arrangement|seating|seat\s+plan|hall\s+ticket|room\s+allocation)\b", re.I), "HIGH"),
    ("quiz_exam", re.compile(r"\b(?:quiz|mid[- ]?sem|end[- ]?sem|end[- ]?term|mid[- ]?term|assessment|examination|exam|viva|practical)\b", re.I), "HIGH"),
    ("deadline", re.compile(r"\b(?:assignment|submission|submit\s+by|deadline|due\s+date|due\s+tomorrow|project\s+work|lab\s+report)\b", re.I), "HIGH"),
    ("schedule", re.compile(r"\b(?:extra\s+class|class\s+cancel|cancelled|reschedul|timetable|room\s+change|venue\s+change|attendance)\b", re.I), "HIGH"),
    ("notes", re.compile(r"\b(?:lecture\s+notes|notes|slides|ppt|study\s+material|handout|syllabus)\b", re.I), "MEDIUM"),
)


def _norm_subject_key(acct: str, subj: str) -> str:
    clean = re.sub(r"^(?:\s*(?:\[[^\]]{1,40}\]|(?:re|fwd?)\s*:)\s*)+", "", str(subj or "").strip().lower())
    clean = re.sub(r"\s+", " ", clean)
    return hashlib.sha256(f"{acct}|{clean}".encode()).hexdigest()[:16]


def _ledger_path() -> Path:
    return profile_root() / "memory" / "proactive_alert_ledger.json"


def _load_ledger() -> Dict[str, Any]:
    data = safe_read_json(_ledger_path(), default={}) or {}
    return data if isinstance(data, dict) else {}


def is_delivered(dedup_key: str) -> bool:
    with _LEDGER_LOCK:
        delivered = _load_ledger().get("delivered") or {}
        return dedup_key in delivered


def mark_alert_delivered(dedup_key: str, *, summary: str = "") -> None:
    with _LEDGER_LOCK:
        ledger = _load_ledger()
        delivered = dict(ledger.get("delivered") or {})
        delivered[dedup_key] = {"at": time.time(), "summary": str(summary)[:160]}
        if len(delivered) > 600:
            items = sorted(delivered.items(), key=lambda kv: float((kv[1] or {}).get("at") or 0))
            delivered = dict(items[-400:])
        ledger["delivered"] = delivered
        atomic_write_json(_ledger_path(), ledger)


def undo_alert_delivered(dedup_key: str) -> None:
    with _LEDGER_LOCK:
        ledger = _load_ledger()
        delivered = dict(ledger.get("delivered") or {})
        if dedup_key in delivered:
            delivered.pop(dedup_key, None)
            ledger["delivered"] = delivered
            atomic_write_json(_ledger_path(), ledger)


def is_spam_or_promo(subject: str, sender: str = "", body: str = "") -> bool:
    s_low = str(sender or "").lower()
    if any(tok in s_low for tok in ("newsletter", "marketing", "promo", "noreply@deals")):
        return True
    blob = f"{subject}\n{body[:1200]}"
    return bool(SPAM_RE.search(blob))


def _parse_class_start(time_str: str, base_date: datetime) -> Optional[datetime]:
    raw = str(time_str or "").strip()
    m = re.search(r"(\d{1,2}):(\d{2})\s*(am|pm)?", raw, re.I)
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2))
    ampm = (m.group(3) or "").lower()
    if ampm == "pm" and hh < 12:
        hh += 12
    elif ampm == "am" and hh == 12:
        hh = 0
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None
    return base_date.replace(hour=hh, minute=mm, second=0, microsecond=0)


def analyze_important_mails(account_filter: str = "all", limit: int = 25) -> List[Dict[str, Any]]:
    """Collect, deduplicate, and priority-rank real Personal & College mails with provenance."""
    want = (account_filter or "all").lower()
    lim = max(1, int(limit))
    ci_sig = _stat_sig(profile_root() / "academic" / "memory" / "college_intelligence.user.json")
    mail_sig = _stat_sig(profile_root() / "mail" / "mail_index.json")
    try:
        from actions.college_intelligence import get_college_intelligence
        from core.mail_intelligence import get_mail_engine
        ci_ref = get_college_intelligence()
        me_ref = get_mail_engine()
        cache_key = (str(profile_root()), want, lim, ci_sig, mail_sig, id(ci_ref), id(me_ref))
    except Exception:
        cache_key = None
    if cache_key is not None:
        with _MAIL_CACHE_LOCK:
            cached = _MAIL_ANALYSIS_CACHE.get(cache_key)
            if cached is not None:
                return [dict(item) for item in cached]
    items: List[Dict[str, Any]] = []
    seen_keys = set()

    if want in ("all", "college"):
        try:
            from actions.college_intelligence import get_college_intelligence
            ci = get_college_intelligence()
            cfg = ci.config()
            c_email = str(cfg.get("email") or "ya927@snu.edu.in")
            st = ci.state()

            for n in sorted((st.get("notices") or {}).values(), key=lambda x: str(x.get("published") or ""), reverse=True):
                if not isinstance(n, dict):
                    continue
                subj = str(n.get("title") or "").strip()
                sender = str(n.get("sender") or "").strip()
                body = str(n.get("text") or "")
                if not subj or subj.lower() in {"general", "(no subject)"} or is_spam_or_promo(subj, sender, body):
                    continue
                dedup = _norm_subject_key("col", subj)
                if dedup in seen_keys:
                    continue
                seen_keys.add(dedup)
                cat = str(n.get("category") or "announcement")
                prio = "HIGH" if cat in ("exam", "seating", "assignment", "schedule") or n.get("urgent") else "MEDIUM"
                if FEEDBACK_NOISE_RE.search(subj):
                    cat, prio = "important_mail", "LOW"
                else:
                    for rule_cat, rx, r_prio in ACADEMIC_RULES:
                        if rx.search(f"{subj}\n{body[:1200]}"):
                            cat, prio = rule_cat, r_prio
                            break
                items.append({
                    "id": str(n.get("id") or dedup),
                    "dedup_key": f"mail_{dedup}",
                    "account_id": "college",
                    "account_email": c_email,
                    "subject": subj,
                    "sender": sender or "SNU Faculty",
                    "category": cat,
                    "priority": prio,
                    "published": str(n.get("published_local") or n.get("published") or ""),
                    "event_date": n.get("event_date"),
                    "start_time": n.get("start_time"),
                    "course": n.get("subject") or "General",
                    "url": str(n.get("url") or ""),
                    "extraction_status": str(n.get("extraction_status") or "REVIEW"),
                    "snippet": body.strip()[:220],
                    "provenance": "OFFICIAL_VERIFIED",
                })

            for m in reversed(st.get("recent_messages") or []):
                if not isinstance(m, dict):
                    continue
                subj = str(m.get("title") or "").strip()
                if not subj:
                    alt = str(m.get("subject") or "").strip()
                    subj = "" if alt.lower() in {"general", "(no subject)"} else alt
                sender = str(m.get("sender") or "").strip()
                if not subj or is_spam_or_promo(subj, sender, ""):
                    continue
                dedup = _norm_subject_key("col", subj)
                if dedup in seen_keys:
                    continue
                seen_keys.add(dedup)
                cat, prio = "important_mail", "MEDIUM"
                if FEEDBACK_NOISE_RE.search(subj):
                    cat, prio = "important_mail", "LOW"
                else:
                    for rule_cat, rx, r_prio in ACADEMIC_RULES:
                        if rx.search(subj):
                            cat, prio = rule_cat, r_prio
                            break
                if cat == "important_mail" and "snu.edu.in" not in sender.lower():
                    continue
                items.append({
                    "id": str(m.get("id") or dedup),
                    "dedup_key": f"mail_{dedup}",
                    "account_id": "college",
                    "account_email": c_email,
                    "subject": subj,
                    "sender": sender or "snu.edu.in",
                    "category": cat,
                    "priority": prio,
                    "published": str(m.get("published_local") or m.get("published") or ""),
                    "event_date": None,
                    "start_time": None,
                    "course": m.get("subject") or "General",
                    "url": str(m.get("url") or ""),
                    "extraction_status": "MAIL_HEADER",
                    "snippet": subj,
                    "provenance": "OFFICIAL_VERIFIED",
                })
        except Exception:
            pass

    try:
        from core.mail_intelligence import get_mail_engine
        me = get_mail_engine()
        for msg in me.list_folder("inbox", limit=60):
            acct = str(msg.get("account_id") or "general").lower()
            if want != "all" and acct != want:
                continue
            subj = str(msg.get("subject") or "").strip()
            sender = str(msg.get("sender") or "").strip()
            body = str(msg.get("snippet") or msg.get("body") or "")
            if not subj or subj.lower() in {"general", "(no subject)"} or is_spam_or_promo(subj, sender, body):
                continue
            dedup = _norm_subject_key("col" if acct == "college" else acct, subj)
            if dedup in seen_keys:
                continue
            cat, prio = "important_mail", ("HIGH" if msg.get("priority") else "MEDIUM")
            if FEEDBACK_NOISE_RE.search(subj):
                cat, prio = "important_mail", "LOW"
            else:
                for rule_cat, rx, r_prio in ACADEMIC_RULES:
                    if rx.search(f"{subj}\n{body[:800]}"):
                        cat, prio = rule_cat, r_prio
                        break
            # Keep unread, explicit priority, academic-matched, or synced messages
            if not (msg.get("unread") or msg.get("priority") or cat != "important_mail"):
                continue
            seen_keys.add(dedup)
            pub_iso = ""
            if msg.get("received_at"):
                try:
                    pub_iso = datetime.fromtimestamp(float(msg["received_at"]), ZoneInfo("Asia/Kolkata")).isoformat()
                except Exception:
                    pub_iso = ""
            items.append({
                "id": str(msg.get("msg_id") or dedup),
                "dedup_key": f"mail_{dedup}",
                "account_id": acct,
                "account_email": str(msg.get("account_email") or ("ya927@snu.edu.in" if acct == "college" else "yajatarora75@gmail.com")),
                "subject": subj,
                "sender": sender,
                "category": cat,
                "priority": prio,
                "published": pub_iso,
                "event_date": None,
                "start_time": None,
                "course": "Personal" if acct == "personal" else "General",
                "url": "",
                "extraction_status": "SYNCED_INBOX",
                "snippet": body[:200],
                "provenance": str(msg.get("provenance") or "OFFICIAL_VERIFIED"),
            })
    except Exception:
        pass

    rank = {"seating": 0, "quiz_exam": 1, "deadline": 2, "schedule": 3, "notes": 4, "important_mail": 5, "announcement": 6}
    items.sort(key=lambda x: (0 if x["priority"] == "HIGH" else 1, rank.get(x["category"], 9), x["subject"]))
    out = items[:lim]
    if cache_key is not None:
        with _MAIL_CACHE_LOCK:
            if len(_MAIL_ANALYSIS_CACHE) > 8:
                _MAIL_ANALYSIS_CACHE.clear()
            _MAIL_ANALYSIS_CACHE[cache_key] = [dict(item) for item in out]
    return out


def get_academic_snapshot(now: Optional[datetime] = None) -> Dict[str, Any]:
    """Build complete truthful College & Deadline overview (no fabricated records)."""
    tz = ZoneInfo("Asia/Kolkata")
    cur = now.astimezone(tz) if now and now.tzinfo else (now.replace(tzinfo=tz) if now else datetime.now(tz))
    today_name = cur.strftime("%A")
    tomorrow_dt = cur + timedelta(days=1)
    tomorrow_name = tomorrow_dt.strftime("%A")

    today_classes: List[Dict[str, Any]] = []
    tomorrow_classes: List[Dict[str, Any]] = []
    next_class: Optional[Dict[str, Any]] = None
    upcoming_deadlines: List[Dict[str, Any]] = []
    upcoming_exams: List[Dict[str, Any]] = []
    attendance: Dict[str, Any] = {}
    attendance_provenance = "UNAVAILABLE"

    try:
        from actions.college_mode import load_college_config
        from actions.college_erp import snu_erp_sync
        cfg = load_college_config() or {}
        tt = cfg.get("timetable") or {}
        from actions.college_mode import classes_on
        today_classes = classes_on(cfg, cur)
        tomorrow_classes = classes_on(cfg, tomorrow_dt)

        # Find next upcoming class today, else first class tomorrow
        best_dt: Optional[datetime] = None
        for row in today_classes:
            st_dt = _parse_class_start(row.get("time", ""), cur)
            if st_dt and st_dt >= cur - timedelta(minutes=10):
                if best_dt is None or st_dt < best_dt:
                    best_dt = st_dt
                    next_class = {**row, "day": "Today", "start_dt": st_dt.isoformat()}
        if next_class is None and tomorrow_classes:
            row0 = tomorrow_classes[0]
            st_dt = _parse_class_start(row0.get("time", ""), tomorrow_dt)
            next_class = {**row0, "day": "Tomorrow", "start_dt": st_dt.isoformat() if st_dt else ""}

        for a in cfg.get("assignments", []):
            if isinstance(a, dict) and str(a.get("status", "")).lower() != "completed":
                upcoming_deadlines.append({
                    "title": str(a.get("title") or "Assignment"),
                    "course": str(a.get("course") or ""),
                    "due": str(a.get("due_date") or a.get("due") or ""),
                    "source": "College Assignment",
                })

        for ex in cfg.get("exams", []):
            if isinstance(ex, dict) and str(ex.get("date", ""))[:10] >= cur.date().isoformat():
                upcoming_exams.append({
                    "title": str(ex.get("title") or ex.get("course") or "Exam"),
                    "course": str(ex.get("course") or ""),
                    "date": str(ex.get("date") or ""),
                    "room": str(ex.get("room") or "TBD"),
                    "source": "Exam Schedule",
                })

        att_info = snu_erp_sync.get_attendance_with_provenance()
        attendance = att_info.get("attendance") or {}
        attendance_provenance = str(att_info.get("provenance") or "UNAVAILABLE")
    except Exception:
        pass

    try:
        from agent.task_manager import default_task_manager
        for t in default_task_manager.get_pending_tasks():
            if t.due_at or t.category == "assignment":
                upcoming_deadlines.append({
                    "title": str(t.title),
                    "course": str(t.category or "Task"),
                    "due": str(t.due_at or "Pending"),
                    "source": "Tasks",
                })
    except Exception:
        pass

    mails = analyze_important_mails("all", limit=25)
    for m in mails:
        if m["category"] in ("quiz_exam", "seating") and len(upcoming_exams) < 12:
            upcoming_exams.append({
                "title": m["subject"],
                "course": m["course"],
                "date": str(m.get("event_date") or m.get("published", "")[:10]),
                "room": m["category"].upper(),
                "source": f"Mail ({m['account_email']})",
            })
        elif m["category"] == "deadline" and len(upcoming_deadlines) < 15:
            upcoming_deadlines.append({
                "title": m["subject"],
                "course": m["course"],
                "due": str(m.get("event_date") or "Check Mail"),
                "source": f"Mail ({m['account_email']})",
            })

    return {
        "now": cur.isoformat(),
        "today_day": today_name,
        "today_classes": today_classes,
        "tomorrow_classes": tomorrow_classes,
        "next_class": next_class,
        "upcoming_deadlines": upcoming_deadlines,
        "upcoming_exams_quizzes": upcoming_exams,
        "important_mails": mails,
        "attendance": attendance,
        "attendance_provenance": attendance_provenance,
    }


def evaluate_proactive_alerts(
    *,
    now: Optional[datetime] = None,
    mark_delivered: bool = False,
    max_mail_age_hours: Optional[float] = 36.0,
) -> Optional[Dict[str, Any]]:
    """Return the highest-priority undelivered proactive alert grounded in real user data."""
    tz = ZoneInfo("Asia/Kolkata")
    cur = now.astimezone(tz) if now and now.tzinfo else (now.replace(tzinfo=tz) if now else datetime.now(tz))
    snap = get_academic_snapshot(now=cur)

    # 1. Imminent class starting within 25 minutes
    for row in snap["today_classes"]:
        st_dt = _parse_class_start(row.get("time", ""), cur)
        if not st_dt:
            continue
        mins = (st_dt - cur).total_seconds() / 60.0
        if 0 <= mins <= 25:
            cname = str(row.get("course_code") or row.get("course") or "Class")
            tstr = st_dt.strftime("%I:%M %p").lstrip("0")
            key = f"cls_{cur.date().isoformat()}_{cname}_{tstr}"
            if not is_delivered(key):
                msg = f"Hello sir, aapki class {cname} {tstr} par start hone wali hai."
                if mark_delivered:
                    mark_alert_delivered(key, summary=msg)
                return {"type": "CLASS_STARTING_SOON", "priority": "HIGH", "dedup_key": key, "message": msg, "urgent": True}

    # 2. Evening alert for early morning (<= 9:30 AM) class tomorrow
    if 19 <= cur.hour <= 22 and snap["tomorrow_classes"]:
        first_tm = snap["tomorrow_classes"][0]
        tm_dt = _parse_class_start(first_tm.get("time", ""), cur + timedelta(days=1))
        if tm_dt and (tm_dt.hour < 9 or (tm_dt.hour == 9 and tm_dt.minute <= 30)):
            cname = str(first_tm.get("course_code") or first_tm.get("course") or "Class")
            tstr = tm_dt.strftime("%I:%M %p").lstrip("0")
            key = f"tmrw_{tm_dt.date().isoformat()}_{cname}"
            if not is_delivered(key):
                msg = f"Boss, kal subah {tstr} par {cname} ki class hai."
                if mark_delivered:
                    mark_alert_delivered(key, summary=msg)
                return {"type": "UPCOMING_CLASS", "priority": "MEDIUM", "dedup_key": key, "message": msg, "urgent": False}

    # 3. Important College / Personal Mails (Quiz, Exam, Sitting Arrangement, Deadlines, Extra Class)
    phrases = {
        "quiz_exam": lambda m: f"Boss, aaj ek quiz ya exam announcement aayi hai: {m['subject']}.",
        "seating": lambda m: f"Boss, sitting arrangement ka mail aaya hai: {m['subject']}.",
        "deadline": lambda m: f"Boss, assignment submission deadline check kar lijiye: {m['subject']}.",
        "schedule": lambda m: f"Boss, schedule aur extra class update aaya hai: {m['subject']}.",
        "notes": lambda m: f"Boss, naye lecture notes share hue hain: {m['subject']}.",
    }
    for m in snap["important_mails"]:
        cat = m["category"]
        if cat not in phrases:
            continue
        if max_mail_age_hours is not None and m.get("published"):
            try:
                pub_dt = datetime.fromisoformat(str(m["published"]).replace("Z", "+00:00"))
                if pub_dt.tzinfo is None:
                    pub_dt = pub_dt.replace(tzinfo=tz)
                if (cur - pub_dt).total_seconds() > float(max_mail_age_hours) * 3600.0:
                    continue
            except Exception:
                pass
        key = m["dedup_key"]
        if not is_delivered(key):
            msg = phrases[cat](m)
            if mark_delivered:
                mark_alert_delivered(key, summary=msg)
            return {
                "type": "IMPORTANT_EMAIL",
                "priority": m["priority"],
                "dedup_key": key,
                "message": msg,
                "urgent": False,
                "evidence": {"account": m["account_email"], "sender": m["sender"], "url": m["url"]},
            }

    return None
