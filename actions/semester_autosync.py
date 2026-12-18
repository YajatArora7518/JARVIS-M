# actions/semester_autosync.py
# Semester Auto-Sync Engine for JARVIS.
# Discovers authorized university timetable information (ERP session, official college
# notices, academic inbox, roster attachments), verifies it against the stored student
# identity, and manages semester records, permanent revisions, one-time exceptions,
# class reminders and gated Google Calendar sync. Reuses the existing college stack;
# it never bypasses authentication and never opens a second polling worker.
#
# Honesty rules enforced here:
# - A timetable only activates on a verified effective date; otherwise it stays DRAFT.
# - A single email is a date-scoped exception, never a permanent weekly revision.
# - Every automatic change records source, retrieval time, previous and new value.

import copy
import hashlib
import logging
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import academic_root

logger = logging.getLogger("JARVIS.SemesterAutoSync")

try:
    IST = ZoneInfo("Asia/Kolkata")
except Exception:  # pragma: no cover - zoneinfo always present on supported runtimes
    IST = None

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

# The Spring 2027 draft supplied by the boss (transcribed schedule, 2026-12-13).
# Kept as an explicit constant so installation is reproducible and auditable.
SPRING_2027_DRAFT = {
    "semester": "Spring Semester 2027",
    "status": "DRAFT",
    "group": "CSD17",
    "effective_date": None,
    "tentative_start": "2027-01-12",
    "source": {
        "kind": "USER_PROVIDED_DRAFT",
        "reference": "Boss-supplied tentative schedule transcription (timetable screenshots pending verification)",
        "retrieved_at": "2026-12-13T13:05:00+05:30",
    },
    "courses": [
        {"code": "CED 1002", "name": "Environment & Sustainability", "credits": 0},
        {"code": "MAT 1004", "name": "Engineering Mathematics-II", "credits": 0},
        {"code": "CED 1001", "name": "Forces in Action", "credits": 0},
        {"code": "MFD 1001", "name": "The Matter of Materials", "credits": 0},
        {"code": "ECE 1002", "name": "Connected Intelligence: Sensors", "credits": 0},
        {"code": "SOE 4802", "name": "Design to Reality: CAD & 3D Printing", "credits": 0},
    ],
    "timetable": {
        "Monday": [
            {"time": "08:00 - 09:00", "course": "CED 1002", "name": "Environment & Sustainability", "kind": "Lecture", "room": "B315", "room_verified": True},
            {"time": "09:00 - 10:00", "course": "MAT 1004", "name": "Engineering Mathematics-II", "kind": "Lecture", "room": "B315", "room_verified": True},
            {"time": "13:00 - 15:00", "course": "CED 1002", "name": "Environment & Sustainability", "kind": "Practical", "room": "G101", "room_verified": True},
            {"time": "17:00 - 18:00", "course": "ECE 1002", "name": "Connected Intelligence: Sensors", "kind": "Lecture", "room": "G201", "room_verified": True},
        ],
        "Tuesday": [
            {"time": "09:00 - 10:00", "course": "MFD 1001", "name": "The Matter of Materials", "kind": "Lecture", "room": "D217", "room_verified": True},
            {"time": "10:00 - 11:00", "course": "CED 1001", "name": "Forces in Action", "kind": "Lecture", "room": "G101", "room_verified": True},
            {"time": "14:00 - 15:00", "course": "MAT 1004", "name": "Engineering Mathematics-II", "kind": "Tutorial", "room": "TBA", "room_verified": False, "room_status": "Room TBA"},
            {"time": "16:00 - 18:00", "course": "CED 1001", "name": "Forces in Action", "kind": "Practical", "room": "TBA", "room_verified": False, "room_status": "Room unconfirmed"},
        ],
        "Wednesday": [
            {"time": "08:00 - 09:00", "course": "CED 1002", "name": "Environment & Sustainability", "kind": "Lecture", "room": "B315", "room_verified": True},
            {"time": "09:00 - 10:00", "course": "MAT 1004", "name": "Engineering Mathematics-II", "kind": "Lecture", "room": "B315", "room_verified": True},
            {"time": "17:00 - 18:00", "course": "ECE 1002", "name": "Connected Intelligence: Sensors", "kind": "Lecture", "room": "G201", "room_verified": True},
        ],
        "Thursday": [
            {"time": "09:00 - 10:00", "course": "MFD 1001", "name": "The Matter of Materials", "kind": "Lecture", "room": "D217", "room_verified": True},
            {"time": "10:00 - 11:00", "course": "CED 1001", "name": "Forces in Action", "kind": "Lecture", "room": "G101", "room_verified": True},
            {"time": "11:00 - 12:00", "course": "SOE 4802", "name": "Design to Reality: CAD & 3D Printing", "kind": "Lecture", "room": "B315", "room_verified": True},
            {"time": "14:00 - 16:00", "course": "ECE 1002", "name": "Connected Intelligence: Sensors", "kind": "Practical", "room": "B103", "room_verified": True},
        ],
        "Friday": [
            {"time": "08:00 - 09:00", "course": "CED 1002", "name": "Environment & Sustainability", "kind": "Lecture", "room": "B315", "room_verified": True},
            {"time": "09:00 - 10:00", "course": "MAT 1004", "name": "Engineering Mathematics-II", "kind": "Lecture", "room": "B315", "room_verified": True},
            {"time": "15:00 - 17:00", "course": "SOE 4802", "name": "Design to Reality: CAD & 3D Printing", "kind": "Practical", "room": "B322", "room_verified": True},
        ],
    },
}

DEFAULT_STUDENT_PROFILE = {
    "name": "Yajat Arora",
    "roll": "2610110658",
    "institution": "Shiv Nadar University, Delhi NCR",
    "program": "B.Tech Computer Science and Engineering",
    "year": "First Year",
    "initial_group": "CSD17",
    "timezone": "Asia/Kolkata",
}


def timetable_item_state(item: Dict[str, Any], semester_status: str = "DRAFT") -> str:
    """Return explicit verification state: Confirmed, Unconfirmed, or Draft."""
    sem = str(semester_status or "DRAFT").strip().upper()
    if sem != "ACTIVE":
        return "Draft"
    if not bool(item.get("room_verified", True)):
        return "Unconfirmed"
    room = str(item.get("room") or "").strip().upper()
    if not room or room in {"TBA", "TBD", "UNCONFIRMED", "UNKNOWN"}:
        return "Unconfirmed"
    return "Confirmed"


def format_timetable_state_badge(item: Dict[str, Any], semester_status: str = "DRAFT") -> str:
    state = timetable_item_state(item, semester_status=semester_status)
    return f"[{state.upper()}]"

SNU_TERM_CYCLE = [
    ("Monsoon", 7),   # Aug-Dec
    ("Spring", 1),    # Jan-May
]

_DAY_ALIASES = {
    "mon": "Monday", "monday": "Monday",
    "tue": "Tuesday", "tues": "Tuesday", "tuesday": "Tuesday",
    "wed": "Wednesday", "weds": "Wednesday", "wednesday": "Wednesday",
    "thu": "Thursday", "thur": "Thursday", "thurs": "Thursday", "thursday": "Thursday",
    "fri": "Friday", "friday": "Friday",
    "sat": "Saturday", "saturday": "Saturday",
    "sun": "Sunday", "sunday": "Sunday",
}


def normalize_day(day: Any) -> str:
    """Normalize weekday names or short abbreviations to canonical Monday..Sunday."""
    key = re.sub(r"[^a-z]", "", str(day or "").strip().lower())
    return _DAY_ALIASES.get(key, str(day or "").strip().capitalize())


def coerce_timetable_map(raw: Any, fallback_day: str = "") -> Dict[str, List[dict]]:
    """Ensure day -> list[row] mapping even if a single-day row list was supplied."""
    if isinstance(raw, dict):
        mapped: Dict[str, List[dict]] = {}
        for day, rows in raw.items():
            day_cap = normalize_day(day)
            if rows and isinstance(rows, list):
                mapped.setdefault(day_cap, []).extend(copy.deepcopy(rows))
        return mapped
    if isinstance(raw, list):
        day_cap = normalize_day(fallback_day)
        if day_cap in DAYS:
            return {day_cap: copy.deepcopy([r for r in raw if isinstance(r, dict)])}
    return {}


def _now_ist() -> datetime:
    return datetime.now(IST) if IST else datetime.now()


COURSE_CODE_EQUIVALENTS = {
    "MED 1001": "MFD 1001",
    "MFD 1001": "MED 1001",
    "MAT 104": "MAT 1004",
    "MAT 1004": "MAT 104",
}

def normalize_code(code: str) -> str:
    """CED1002 / CED 1002 -> CED 1002."""
    cleaned = re.sub(r"\s+", " ", str(code or "").strip().upper())
    match = re.fullmatch(r"([A-Z]{2,5})\s*(\d{3,4})", cleaned)
    return f"{match.group(1)} {match.group(2)}" if match else cleaned


def parse_slot(time_str: str) -> Optional[tuple]:
    """'08:00 - 09:00' -> ('08:00', '09:00') else None."""
    match = re.fullmatch(r"\s*(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})\s*", str(time_str or ""))
    if not match:
        return None
    start, end = match.group(1), match.group(2)
    for value in (start, end):
        hour, minute = value.split(":")
        if not (0 <= int(hour) <= 23 and 0 <= int(minute) <= 59):
            return None
    return start.zfill(5), end.zfill(5)


def slot_minutes(time_str: str) -> int:
    slot = parse_slot(time_str)
    if not slot:
        return 0
    start_h, start_m = (int(x) for x in slot[0].split(":"))
    end_h, end_m = (int(x) for x in slot[1].split(":"))
    return max(0, (end_h * 60 + end_m) - (start_h * 60 + start_m))


def validate_timetable(timetable: Dict[str, List[dict]]) -> List[str]:
    """Structural validation: known weekdays, sane times, no overlaps, no fabricated weekend rows."""
    issues: List[str] = []
    for day, rows in coerce_timetable_map(timetable).items():
        day_cap = normalize_day(day)
        if day_cap not in DAYS:
            issues.append(f"unknown_day:{day}")
            continue
        if day_cap in ("Saturday", "Sunday") and rows:
            issues.append(f"weekend_rows:{day_cap}")
        seen_starts = set()
        for row in rows:
            if not parse_slot(row.get("time", "")):
                issues.append(f"bad_time:{day_cap}:{row.get('time')}")
                continue
            start = parse_slot(row["time"])[0]
            if start in seen_starts:
                issues.append(f"overlap:{day_cap}:{start}")
            seen_starts.add(start)
            if not str(row.get("course", "")).strip():
                issues.append(f"missing_course:{day_cap}:{start}")
    return issues


def timetable_fingerprint(timetable: Dict[str, List[dict]]) -> str:
    mapped = coerce_timetable_map(timetable)
    payload = []
    for day in DAYS:
        for row in mapped.get(day, []):
            payload.append(f"{day}|{row.get('time')}|{normalize_code(row.get('course'))}|{row.get('kind', '')}|{row.get('room', '')}")
    return hashlib.sha256("\n".join(payload).encode()).hexdigest()


def contact_hours(timetable: Dict[str, List[dict]]) -> int:
    return sum(slot_minutes(row.get("time", "")) for rows in (timetable or {}).values() for row in rows) // 60


def session_count(timetable: Dict[str, List[dict]]) -> int:
    return sum(len(rows) for rows in (timetable or {}).values() if rows)


def diff_timetables(old: Dict[str, List[dict]], new: Dict[str, List[dict]]) -> List[Dict[str, Any]]:
    """Session-level diff keyed on day+start with same-day/same-course time-shift pairing."""
    def keyed(timetable):
        out = {}
        for day, rows in coerce_timetable_map(timetable).items():
            day_cap = normalize_day(day)
            for row in rows or []:
                slot = parse_slot(row.get("time", ""))
                if slot:
                    out[(day_cap, slot[0])] = row
        return out

    old_map, new_map = keyed(old), keyed(new)
    changes: List[Dict[str, Any]] = []
    unmatched_removed: List[tuple] = []
    unmatched_added: List[tuple] = []

    for key in sorted(set(old_map) | set(new_map), key=lambda k: (DAYS.index(k[0]) if k[0] in DAYS else 9, k[1])):
        before, after = old_map.get(key), new_map.get(key)
        if before and after:
            fields = {}
            for field in ("time", "room", "kind", "course"):
                old_val, new_val = before.get(field), after.get(field)
                if field == "course":
                    old_val, new_val = normalize_code(old_val), normalize_code(new_val)
                if str(old_val or "") != str(new_val or ""):
                    fields[field] = {"previous": old_val, "new": new_val}
            if fields:
                changes.append({"type": "CHANGED", "day": key[0], "start": key[1],
                                "course": normalize_code(before.get("course")), "fields": fields})
        elif before:
            unmatched_removed.append((key, before))
        else:
            unmatched_added.append((key, after))

    # Pair unmatched REMOVED + ADDED on the same day and normalized course as timing shifts
    used_added = set()
    for rem_key, before in unmatched_removed:
        rem_course = normalize_code(before.get("course"))
        rem_kind = str(before.get("kind") or "").lower()
        match_idx = None
        for idx, (add_key, after) in enumerate(unmatched_added):
            if idx in used_added:
                continue
            if add_key[0] == rem_key[0] and normalize_code(after.get("course")) == rem_course:
                if rem_kind and str(after.get("kind") or "").lower() == rem_kind:
                    match_idx = idx
                    break
                if match_idx is None:
                    match_idx = idx
        if match_idx is not None:
            used_added.add(match_idx)
            add_key, after = unmatched_added[match_idx]
            fields = {}
            for field in ("time", "room", "kind"):
                old_val, new_val = before.get(field), after.get(field)
                if str(old_val or "") != str(new_val or ""):
                    fields[field] = {"previous": old_val, "new": new_val}
            if fields:
                changes.append({
                    "type": "CHANGED",
                    "day": add_key[0],
                    "start": add_key[1],
                    "previous_start": rem_key[1],
                    "course": rem_course,
                    "fields": fields,
                })
        else:
            changes.append({"type": "REMOVED", "day": rem_key[0], "start": rem_key[1],
                            "course": rem_course,
                            "previous": {f: before.get(f) for f in ("time", "room", "kind")}})

    for idx, (add_key, after) in enumerate(unmatched_added):
        if idx in used_added:
            continue
        changes.append({"type": "ADDED", "day": add_key[0], "start": add_key[1],
                        "course": normalize_code(after.get("course")),
                        "new": {f: after.get(f) for f in ("time", "room", "kind")}})

    changes.sort(key=lambda c: (DAYS.index(c.get("day", "")) if c.get("day") in DAYS else 9, c.get("start", "")))
    return changes


def next_term_label(current: str) -> str:
    """Monsoon Semester 2026 -> Spring Semester 2027; Spring -> Monsoon same year."""
    text = str(current or "")
    match = re.search(r"(Monsoon|Spring)\s+Semester\s+(\d{4})", text, re.I)
    if not match:
        return ""
    term, year = match.group(1).title(), int(match.group(2))
    if term == "Monsoon":
        return f"Spring Semester {year + 1}"
    return f"Monsoon Semester {year}"


def is_term_current(label: str, now: Optional[datetime] = None) -> bool:
    """Does the semester label cover this month? (Monsoon Jul-Dec, Spring Jan-Jun.)"""
    now = now or _now_ist()
    match = re.search(r"(Monsoon|Spring)\s+Semester\s+(\d{4})", str(label or ""), re.I)
    if not match:
        return False
    term, year = match.group(1).title(), int(match.group(2))
    if str(now.year) != str(year):
        return False
    return (7 <= now.month <= 12) if term == "Monsoon" else (1 <= now.month <= 6)


class SemesterAutoSync:
    """Singleton engine. State: academic_root()/memory/semester_autosync.user.json."""

    _instance = None
    _init_lock = threading.Lock()

    def __new__(cls, *args, **kwargs):
        with cls._init_lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    # ------------------------------------------------------------------ state
    def __init__(self, root: Optional[Path] = None):
        target_root = Path(root) if root is not None else academic_root()
        if getattr(self, "_initialized", False) and getattr(self, "root", None) == target_root:
            return
        self.lock = threading.RLock()
        self.busy = threading.Lock()
        self.root = target_root
        self.state_file = self.root / "memory" / "semester_autosync.user.json"
        self._initialized = True

    def state(self) -> Dict[str, Any]:
        return {
            "versions": [],
            "changes": [],
            "review_items": [],
            "erp_last_check": 0.0,
            "last_evaluation": None,
            "calendar_approval": None,
            "reminder_prefs": {"minutes_before": [15], "remind_practicals": True},
            **(safe_read_json(self.state_file, default={}) or {}),
        }

    def _save(self, state: Dict[str, Any]) -> None:
        atomic_write_json(self.state_file, state, create_backup=True)

    def ensure_student_profile(self) -> Dict[str, Any]:
        """Persist permanent student profile without locking a permanent group across future terms."""
        try:
            from agent.awareness.college_google import load_secret, save_secret
            id_path = academic_root() / "identity.dpapi.json"
            existing = load_secret(id_path) or {}
            updated = dict(existing)
            changed = False
            for key, val in DEFAULT_STUDENT_PROFILE.items():
                if not updated.get(key):
                    updated[key] = val
                    changed = True
            if changed:
                id_path.parent.mkdir(parents=True, exist_ok=True)
                save_secret(id_path, updated)
            return updated
        except Exception:
            return dict(DEFAULT_STUDENT_PROFILE)

    # ------------------------------------------------------- semester records
    def ensure_semester_records(self, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Idempotently build the multi-semester store: archive-record the active term
        and install the Spring 2027 draft. Existing flat fields stay authoritative."""
        from actions.college_mode import load_college_config, save_college_config
        profile = self.ensure_student_profile()
        cfg = cfg if cfg is not None else load_college_config()
        changed = False
        if not cfg.get("student_profile"):
            cfg["student_profile"] = {k: profile.get(k, v) for k, v in DEFAULT_STUDENT_PROFILE.items() if k != "initial_group"}
            changed = True
        semesters = cfg.setdefault("semesters", {})
        active_label = cfg.get("semester", "")
        if active_label and active_label not in semesters:
            semesters[active_label] = {
                "semester": active_label,
                "status": "ACTIVE",
                "group": cfg.get("group", ""),
                "effective_date": (cfg.get("semester_progress") or {}).get("start_date") or None,
                "courses": copy.deepcopy(cfg.get("courses", [])),
                "timetable": copy.deepcopy(cfg.get("timetable", {})),
                "source": {"kind": "USER_REPORTED", "reference": "existing verified weekly timetable"},
                "activated_at": _now_ist().isoformat(),
                "sessions": session_count(cfg.get("timetable", {})),
                "contact_hours": contact_hours(cfg.get("timetable", {})),
            }
            changed = True
        if "Spring Semester 2027" not in semesters:
            draft = copy.deepcopy(SPRING_2027_DRAFT)
            draft["sessions"] = session_count(draft["timetable"])
            draft["contact_hours"] = contact_hours(draft["timetable"])
            draft["installed_at"] = _now_ist().isoformat()
            semesters[draft["semester"]] = draft
            changed = True
            self._record_version(draft["semester"], draft["timetable"], draft["source"], draft.get("effective_date"), "INSTALL_DRAFT")
        if changed:
            cfg["active_semester"] = cfg.get("active_semester") or active_label
            save_college_config(cfg)
        return cfg

    def _record_version(self, semester: str, timetable: Dict[str, List[dict]], source: Dict[str, Any],
                        effective_date: Optional[str], action: str) -> None:
        state = self.state()
        state["versions"].append({
            "version_id": f"v{int(time.time()*1000)}",
            "semester": semester,
            "action": action,
            "fingerprint": timetable_fingerprint(timetable),
            "timetable": copy.deepcopy(timetable),
            "source": copy.deepcopy(source),
            "effective_date": effective_date,
            "recorded_at": _now_ist().isoformat(),
        })
        state["versions"] = state["versions"][-200:]
        self._save(state)

    def _record_change(self, change: Dict[str, Any]) -> None:
        state = self.state()
        state["changes"].append({**change, "recorded_at": _now_ist().isoformat()})
        state["changes"] = state["changes"][-300:]
        self._save(state)

    def active_semester_record(self, cfg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        label = cfg.get("active_semester") or cfg.get("semester", "")
        return (cfg.get("semesters") or {}).get(label)

    def status_summary(self) -> Dict[str, Any]:
        """Truthful snapshot for the dashboard and tool layer."""
        from actions.college_mode import load_college_config
        cfg = self.ensure_semester_records()
        state = self.state()
        active_label = cfg.get("active_semester") or cfg.get("semester", "")
        active = (cfg.get("semesters") or {}).get(active_label) or {}
        drafts = {label: rec for label, rec in (cfg.get("semesters") or {}).items() if rec.get("status") == "DRAFT"}
        next_label = next_term_label(active_label)
        draft = drafts.get(next_label) or (next(iter(drafts.values())) if len(drafts) == 1 else None)
        if not next_label and draft:
            next_label = draft.get("semester") or ""
        reg_start = state.get("registrar_dates", {}).get(next_label, {}).get("date")
        eff_date = (draft or {}).get("effective_date")
        act_state = (draft or {}).get("status", "NOT_INSTALLED")
        last_ver = (draft or {}).get("verified_at") or active.get("verified_at")
        return {
            "active_semester": active_label,
            "active_status": active.get("status") or "ACTIVE",
            "group": active.get("group") or cfg.get("group") or self._identity().get("group", ""),
            "sessions": active.get("sessions") or session_count(cfg.get("timetable", {})),
            "contact_hours": active.get("contact_hours") or contact_hours(cfg.get("timetable", {})),
            "active_verification": (active.get("source") or {}).get("kind", "UNKNOWN"),
            "next_semester": next_label,
            "next_semester_status": act_state,
            "activation_state": act_state,
            "next_semester_effective_date": eff_date,
            "timetable_effective_date": eff_date,
            "next_semester_tentative_start": (draft or {}).get("tentative_start"),
            "registrar_start": reg_start,
            "registrar_commencement": reg_start,
            "last_official_verification": last_ver,
            "next_semester_sessions": (draft or {}).get("sessions"),
            "next_semester_contact_hours": (draft or {}).get("contact_hours"),
            "auto_sync_enabled": self.auto_sync_enabled(cfg),
            "last_evaluation": state.get("last_evaluation"),
            "erp_last_check": state.get("erp_last_check"),
            "calendar_approval": state.get("calendar_approval"),
            "open_review_items": [x for x in state.get("review_items", []) if x.get("status") == "OPEN"],
            "recent_changes": state.get("changes", [])[-10:],
            "version_count": len(state.get("versions", [])),
            "semesters": {label: {"status": rec.get("status"), "sessions": rec.get("sessions"),
                                  "contact_hours": rec.get("contact_hours"), "group": rec.get("group")}
                          for label, rec in (cfg.get("semesters") or {}).items()},
        }

    # ------------------------------------------------------------- evaluation
    def evaluate(self, reason: str = "manual", *, manual: bool = False) -> Dict[str, Any]:
        """Single entry point. Discover -> verify -> auto-apply or park for review."""
        with self.lock:
            if not self.busy.acquire(False):
                return {"status": "BUSY"}
            try:
                cfg = self.ensure_semester_records()
                enabled = self.auto_sync_enabled(cfg)
                report: Dict[str, Any] = {"status": "OK", "reason": reason, "auto_sync": enabled,
                                          "candidates": [], "applied": [], "review": [], "transition": None}
                candidates = self._collect_candidates(cfg, report, manual=manual)
                enabled = enabled and self.auto_sync_enabled(cfg)
                for candidate in candidates:
                    verdict = self._verify_candidate(cfg, candidate)
                    candidate["verdict"] = verdict
                    if verdict["decision"] == "APPLY" and enabled and self.auto_sync_enabled(cfg):
                        applied = self._apply_candidate(cfg, candidate)
                        report["applied"].append(applied)
                    elif verdict["decision"] == "REVIEW" or (verdict["decision"] == "APPLY" and not enabled):
                        item = self._park_review(candidate, verdict, reason)
                        report["review"].append(item)
                    else:
                        report["candidates"].append({"term": candidate.get("term"), "decision": verdict["decision"],
                                                     "issues": verdict["issues"]})
                from actions.college_mode import load_college_config
                if enabled and not any(c.get("conflict") for c in candidates):
                    self.auto_transition_check(load_college_config(), report)
                state = self.state()
                if report["status"] == "OK":
                    state["last_sources"] = {**state.get("last_sources", {}), **report.get("sources", {})}
                    state["last_evaluation"] = {"at": _now_ist().isoformat(), "reason": reason,
                                                "candidates": len(candidates), "applied": len(report["applied"]),
                                                "review": len(report["review"])}
                    self._save(state)
                return report
            finally:
                self.busy.release()

    def auto_sync_enabled(self, cfg: Dict[str, Any]) -> bool:
        try:
            from actions.college_intelligence import get_college_intelligence
            return bool(get_college_intelligence().config().get("semester_auto_sync", False))
        except Exception:
            return False

    def _collect_candidates(self, cfg: Dict[str, Any], report: Dict[str, Any], *, manual: bool) -> List[Dict[str, Any]]:
        candidates: List[Dict[str, Any]] = []
        erp = self._candidate_from_erp(cfg, report, manual=manual)
        if erp:
            candidates.append(erp)
        docs = self._candidates_from_local_documents(cfg)
        for doc in docs:
            doc.setdefault("issues", []).append("local_provenance_unverified")
        candidates.extend(docs)
        candidates.extend(self._academic_discovery(cfg, report))
        candidates.extend(self._candidates_from_notices(cfg))
        candidates.extend(self._candidates_from_drive(cfg, report, manual=manual))
        candidates.extend(self._candidates_from_calendar_notices(cfg))
        # Conflict resolution: two authoritative candidates for the same term with
        # different fingerprints -> downgrade both to REVIEW.
        by_term: Dict[str, List[Dict[str, Any]]] = {}
        for candidate in candidates:
            by_term.setdefault(candidate.get("term", ""), []).append(candidate)
        for term, group in by_term.items():
            if len(group) > 1:
                prints = {c.get("fingerprint") for c in group if c.get("fingerprint")}
                if len(prints) > 1:
                    for c in group:
                        c.setdefault("issues", []).append("conflicting_authoritative_sources")
                        c["conflict"] = True
        return candidates

    def _academic_discovery(self, cfg, report):
        """Reuse the encrypted, per-account Gmail index, including attachment-only revisions."""
        from core.academic_inbox import visible
        from actions.college_intelligence import get_college_intelligence
        result = []
        sources = report.setdefault("sources", {})
        try:
            ci = get_college_intelligence()
            ci.permitted()
            domains = ci.config()["trusted_domains"]
            for key, email, box in visible():
                if not key.startswith("college:") or email.casefold()!=ci.config()["email"].casefold():
                    continue
                sources["gmail"] = {"status":box.get("status","UNCHECKED"),"at":box.get("synced")}
                for row in box.get("items", []):
                    if row.get("superseded") or row.get("sender","").split("@")[-1] not in domains:
                        continue
                    title = row.get("subject","")
                    hint = " ".join([title,*row.get("docs",[])])
                    if not re.search(r"(?i)time[ _-]?table|class.schedule|group allocation|class.*(?:cancel|reschedul)|semester commencement",hint):
                        continue
                    term = detect_term_label(hint)
                    if not term and not row.get("correction") and not re.search(r"(?i)time[ _-]?table|class.schedule",hint):
                        continue
                    flags = ["verify_personal_registration_and_schedule"]
                    if row.get("match")=="roll":
                        flags.append("roster_match")
                    if re.search(r"(?i)revis|amend|correct|updated",hint):
                        flags.append("revision_requires_crosscheck")
                    if re.search(r"(?i)\b(draft|tentative|provisional)\b",hint):
                        flags.append("draft_not_final")
                    if row.get("issues"):
                        flags.append("attachment_incomplete")
                    result.append(dict(term=term or "", timetable={}, courses=[],
                        source={"kind":"ACADEMIC_GMAIL","reference":"Gmail "+row["mid"],
                                "retrieved_at":row["received"],"attachments":len(row.get("docs",[]))},
                        issues=flags, fingerprint="",roll_matched=row.get("match")=="roll"))
            sources["mail_candidates"] = len(result)
        except Exception as exc:
            sources["gmail"] = {"status":type(exc).__name__}
        return result

    # ------------------------------------------------------------------- ERP
    def _candidate_from_erp(self, cfg: Dict[str, Any], report: Dict[str, Any], *, manual: bool) -> Optional[Dict[str, Any]]:
        state = self.state()
        min_interval = 300 if manual else 6 * 3600
        if time.time() - float(state.get("erp_last_check") or 0) < min_interval and not manual:
            return None
        try:
            from actions.college_erp import snu_erp_sync
            session = snu_erp_sync.check_erp_session()
            if not session.get("authenticated"):
                report.setdefault("sources", {})["erp"] = session.get("reason", "AUTHORIZATION_REQUIRED")
                self._stamp_erp_check()
                return None
            content = self._extract_erp_content()
            if not content:
                report.setdefault("sources", {})["erp"] = "CONTENT_UNAVAILABLE"
                self._stamp_erp_check()
                return None
            self._stamp_erp_check()
            candidate = self._candidate_from_portal_text(content, source_kind="SNU_ERP_OFFICIAL",
                                                    reference="Authenticated SNU PeopleSoft")
            sources = report.setdefault("sources", {})
            sources["erp"] = "NO_PERSONAL_SCHEDULE"
            if not candidate:
                return None
            visible = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>", " ", content)
            visible = re.sub(r"<[^>]*>", " ", visible)
            if (not candidate.get("roll_matched") or not re.search(r"(?i)\b(my class schedule|my weekly schedule|enrolled classes)\b", visible)
                    or not candidate["timetable"] or not candidate["courses"] or not candidate["term"]
                    or re.search(r"(?i)\b(draft|tentative|provisional|waitlisted|dropped)\b",visible)):
                candidate["issues"].append("personal_registration_unverified")
            else:
                calendar = self.state().get("registrar_dates", {}).get(candidate["term"], {})
                if calendar.get("date") and calendar.get("url","").startswith("https://snu.edu.in/"):
                    if candidate["effective_date"] and candidate["effective_date"] != calendar["date"]:
                        candidate["issues"].append("registrar_date_conflict")
                    else:
                        candidate["effective_date"] = calendar["date"]
                        candidate["source"]["commencement_reference"] = calendar["url"]
                sources["erp"] = "PERSONAL_SCHEDULE_FOUND"
            return candidate
        except Exception as exc:
            report.setdefault("sources", {})["erp"] = type(exc).__name__
            return None

    def _stamp_erp_check(self) -> None:
        state = self.state()
        state["erp_last_check"] = time.time()
        self._save(state)

    def _extract_erp_content(self) -> str:
        """Read-only extraction from the already-authenticated ERP tab (CDP or Playwright)."""
        from actions.college_erp import snu_erp_sync
        try:
            from actions.browser_automation import browser_automation_engine
            import asyncio

            async def _get():
                page = await snu_erp_sync._existing_erp_page()
                if page is None:
                    return None
                parts_txt = []
                for frame in page.frames:
                    try:
                        from urllib.parse import urlsplit
                        if urlsplit(frame.url).hostname == "prodweb.snu.in":
                            parts_txt.append(await frame.locator("body").inner_text(timeout=2500))
                    except Exception:
                        continue
                combined = "\n".join(parts_txt)
                # Safely open My Class Schedule / Spring 2027 if on Student Center without schedule rows
                if combined and not re.search(r"(?i)\bmy class schedule\b", combined):
                    for label in ("My Class Schedule", "Weekly Schedule", "Spring 2027"):
                        for frame in list(page.frames):
                            try:
                                from urllib.parse import urlsplit
                                if urlsplit(frame.url).hostname != "prodweb.snu.in":
                                    continue
                                loc = frame.locator(f"a:has-text('{label}'), button:has-text('{label}')").first
                                if await loc.count() >= 1 and await loc.is_visible():
                                    await loc.click(timeout=2500)
                                    await asyncio.sleep(1.5)
                                    refreshed = []
                                    for rf in page.frames:
                                        if urlsplit(rf.url).hostname == "prodweb.snu.in":
                                            refreshed.append(await rf.locator("body").inner_text(timeout=2500))
                                    return "\n".join(refreshed)
                            except Exception:
                                continue
                return combined

            content = browser_automation_engine.run(_get(), timeout=12)
            if content:
                return content
        except Exception:
            pass
        try:
            from actions.browser_automation import CDP_PORT
            targets = snu_erp_sync._cdp_erp_targets(CDP_PORT)
            if len(targets) == 1 and targets[0].get("webSocketDebuggerUrl"):
                return snu_erp_sync._cdp_page_eval(
                    str(targets[0]["webSocketDebuggerUrl"]),
                    "(function(){var h=document.body?document.body.innerText:'';"
                    "try{var f=document.querySelector('iframe[name=ptifrmtgtframe]');"
                    "if(f&&f.contentDocument&&f.contentDocument.body){h+='\\n'+f.contentDocument.body.innerText;}}catch(e){}"
                    "return h;})()", timeout=6.0)
        except Exception:
            return ""
        return ""

    def _candidate_from_portal_text(self, content: str, *, source_kind: str, reference: str) -> Optional[Dict[str, Any]]:
        from actions.college_erp import snu_erp_sync
        label = snu_erp_sync.parse_semester(content) or detect_term_label(content)
        courses = snu_erp_sync.parse_enrolled_courses(content)
        timetable, group = parse_timetable_grid(content)
        eff_date = extract_effective_date(content)
        if not label and not timetable and not courses:
            return None
        identity = self._identity()
        roll_no = str(identity.get("roll") or "")
        roll_matched = bool(roll_no and re.search(r"(?<!\w)"+re.escape(roll_no)+r"(?!\w)", str(content or "")))
        return {
            "term": label or "",
            "group": group or "",
            "timetable": timetable,
            "effective_date": eff_date,
            "roll_matched": roll_matched,
            "courses": [{"code": normalize_code(c.get("code")), "name": c.get("name", ""), "credits": c.get("credits", 0)} for c in courses],
            "source": {"kind": source_kind, "reference": reference, "retrieved_at": _now_ist().isoformat()},
            "fingerprint": timetable_fingerprint(timetable) if timetable else "",
            "issues": validate_timetable(timetable) if timetable else [],
        }

    def _candidates_from_local_documents(self, cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Read-only scan of downloaded college documents (PDF/DOCX/XLSX/CSV/TXT) for official timetables."""
        candidates: List[Dict[str, Any]] = []
        docs_dir = academic_root() / "data" / "college_documents"
        if not docs_dir.exists():
            return candidates
        try:
            from actions.college_mode import extract_text_from_document
            files = sorted(
                (p for p in docs_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".pdf", ".docx", ".xlsx", ".csv", ".txt"}),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )[:12]
            for path in files:
                if not any(k in path.name.lower() for k in ("timetable", "schedule", "semester", "spring", "monsoon", "time_table")):
                    continue
                content = extract_text_from_document(path)
                cand = self._candidate_from_portal_text(
                    content,
                    source_kind="OFFICIAL_TIMETABLE_DOC",
                    reference=f"Downloaded document: {path.name}",
                )
                if cand and (cand.get("timetable") or cand.get("courses")):
                    candidates.append(cand)
        except Exception:
            pass
        return candidates

    def _candidates_from_drive(self, cfg: Dict[str, Any], report: Dict[str, Any], *, manual: bool) -> List[Dict[str, Any]]:
        """Read-only check of authorized College Google Drive metadata for new timetable files."""
        candidates: List[Dict[str, Any]] = []
        if not manual and time.time()-self.state().get("drive_check",0)<21600:
            return candidates
        try:
            from core.connectors import default_connector_registry
            if default_connector_registry.get("google").is_paused("college"):
                return candidates
            from actions.college_intelligence import get_college_intelligence
            ci = get_college_intelligence()
            email = ci.config().get("email") or ""
            if not email:
                return candidates
            ci.permitted("DRIVE_READ")
            res = ci.drive.api("GET", "files", email, params={
                "q": "trashed = false and (name contains 'timetable' or name contains 'Timetable' or name contains 'Schedule')",
                "pageSize": 5,
                "fields": "files(id,name,mimeType,modifiedTime,webViewLink)",
            })
            files = (res or {}).get("files") or []
            state = self.state()
            state["drive_check"] = time.time()
            self._save(state)
            report.setdefault("sources", {})["drive"] = f"FOUND_{len(files)}_FILES"
            if files:
                report.setdefault("sources", {})["drive"] = f"FOUND_{len(files)}_FILES"
                for f in files[:3]:
                    fname = str(f.get("name") or "")
                    term = detect_term_label(fname)
                    if term:
                        candidates.append({
                            "term": term,
                            "group": "",
                            "timetable": {},
                            "courses": [],
                            "effective_date": None,
                            "source": {
                                "kind": "COLLEGE_GOOGLE_DRIVE",
                                "reference": f.get("webViewLink") or fname,
                                "retrieved_at": f.get("modifiedTime") or _now_ist().isoformat(),
                            },
                            "fingerprint": "",
                            "issues": ["drive_file_requires_content_review"],
                        })
        except Exception as exc:
            report.setdefault("sources", {})["drive"] = type(exc).__name__
        return candidates

    def _candidates_from_calendar_notices(self, cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Inspect synced academic calendar events for semester commencement or schedule notices."""
        candidates: List[Dict[str, Any]] = []
        try:
            from actions.college_intelligence import get_college_intelligence
            events = get_college_intelligence().state().get("calendar_events", [])
            for ev in events:
                if str(ev.get("id") or "").startswith("JARVIS-CLASS-"):
                    continue
                summary = str(ev.get("summary") or "")
                desc = str(ev.get("description") or "")
                combined = f"{summary} {desc}"
                if not re.search(r"(?i)\b(commencement|semester\s+starts|classes\s+begin|timetable)\b", combined):
                    continue
                term = detect_term_label(combined)
                ev_date = ev.get("event_date") or (str(ev.get("start_local") or "")[:10] or None)
                if term and ev_date:
                    candidates.append({
                        "term": term,
                        "group": "",
                        "timetable": {},
                        "courses": [],
                        "effective_date": ev_date,
                        "source": {"kind": "CALENDAR_NOTICE", "reference": summary, "retrieved_at": _now_ist().isoformat()},
                        "fingerprint": "",
                        "issues": [],
                    })
        except Exception:
            pass
        return candidates

    # ---------------------------------------------------------------- notices
    def _candidates_from_notices(self, cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Official college-email schedule notices and timetable attachments (already synced)."""
        candidates: List[Dict[str, Any]] = []
        try:
            from actions.college_intelligence import get_college_intelligence
            ci = get_college_intelligence()
            active_label = cfg.get("active_semester") or cfg.get("semester", "")
            expected_next = next_term_label(active_label)
            for notice in ci.state().get("notices", {}).values():
                if notice.get("category") != "schedule" or notice.get("acknowledged"):
                    continue
                text = f"{notice.get('title', '')} {notice.get('text', '')}"
                named = detect_term_label(text)
                if named:
                    term = named
                elif expected_next and mentions_term(text, expected_next):
                    term = expected_next
                else:
                    term = active_label
                tt_map, issues = rows_from_notice(notice)
                grid_tt, detected_group = parse_timetable_grid(text)
                if grid_tt:
                    tt_map = grid_tt
                    issues = [i for i in issues if i not in ("no_session_time_in_notice", "missing_event_date")]
                eff_date = extract_effective_date(text)
                is_perm = bool(re.search(r"(?i)\b(henceforth|with\s+effect\s+from|w\.e\.f|rest\s+of\s+the\s+semester|weekly|revised\s+timetable|new\s+timetable|permanently)\b", text))
                candidates.append({
                    "term": term, "group": detected_group or "", "timetable": tt_map, "courses": [],
                    "source": {"kind": "COLLEGE_EMAIL_NOTICE", "reference": notice.get("url") or notice.get("id", ""),
                               "retrieved_at": notice.get("published_local") or _now_ist().isoformat(),
                               "message_id": notice.get("id")},
                    "notice_id": notice.get("id"),
                    "target_course": normalize_code(notice.get("subject")) if notice.get("subject") else "",
                    "event_date": notice.get("event_date"),
                    "effective_date": eff_date,
                    "permanent_hint": is_perm,
                    "fingerprint": timetable_fingerprint(tt_map) if tt_map else "",
                    "issues": issues,
                })
        except Exception:
            return candidates
        return [c for c in candidates if c["timetable"] or c.get("event_date") or c.get("effective_date")]

    # ------------------------------------------------------------- verification
    def _verify_candidate(self, cfg: Dict[str, Any], candidate: Dict[str, Any]) -> Dict[str, Any]:
        issues = list(candidate.get("issues") or [])
        identity = self._identity()
        active_label = cfg.get("active_semester") or cfg.get("semester", "")
        expected_next = next_term_label(active_label)
        term = candidate.get("term") or ""

        if candidate.get("conflict"):
            issues.append("conflicting_authoritative_sources")
        source_kind = str((candidate.get("source") or {}).get("kind") or "")
        is_official_future = bool(term and (source_kind == "SNU_ERP_OFFICIAL" or candidate.get("roll_matched")) and detect_term_label(term))
        if term and term != expected_next and not is_term_current(term) and not is_official_future:
            issues.append(f"term_mismatch:{term}")

        # Group applicability: for future-semester transitions from official ERP or
        # student-roll-verified documents, accept the university's newly assigned group.
        # Otherwise an explicit mismatched group makes the document NOT mine.
        doc_group = str(candidate.get("group") or "").strip().upper()
        my_group = str((cfg.get("group") or identity.get("group") or "")).strip().upper()
        is_future_term = bool(term and term != active_label)
        verified_reassignment = is_future_term and (source_kind == "SNU_ERP_OFFICIAL" or candidate.get("roll_matched"))
        if doc_group and my_group and doc_group != my_group and not verified_reassignment:
            issues.append(f"group_mismatch:{doc_group}")

        # Enrolled-course cross-check when the document lists courses.
        known = {normalize_code(c.get("code")) for c in cfg.get("courses", [])}
        draft_rec = (cfg.get("semesters") or {}).get(term) or {}
        draft_codes = {normalize_code(c.get("code")) for c in draft_rec.get("courses", []) if c.get("code")}
        doc_courses = {normalize_code(c.get("code")) for c in candidate.get("courses", []) if c.get("code")}
        timetable_codes = {normalize_code(row.get("course")) for rows in coerce_timetable_map(candidate.get("timetable")).values() for row in rows}
        all_cand_codes = doc_courses | timetable_codes
        for cand_code in all_cand_codes:
            alt_code = COURSE_CODE_EQUIVALENTS.get(cand_code)
            if alt_code and alt_code in draft_codes and cand_code not in draft_codes:
                if not (source_kind == "SNU_ERP_OFFICIAL" and candidate.get("roll_matched")):
                    issues.append(f"REVIEW_REQUIRED:course_code_discrepancy:{cand_code}_vs_{alt_code}")
        if doc_courses and timetable_codes and not timetable_codes.issubset(doc_courses):
            issues.append("courses_not_listed_as_enrolled")

        permanent = bool(candidate.get("timetable"))
        if candidate.get("source", {}).get("kind") == "COLLEGE_EMAIL_NOTICE" and not candidate.get("permanent_hint"):
            permanent = False
        if source_kind == "CALENDAR_NOTICE":
            issues.append("calendar_event_not_registration_proof")
        if source_kind == "COLLEGE_EMAIL_NOTICE" and (permanent or not candidate.get("event_date")):
            issues.append("requires_personal_schedule_confirmation")
        if source_kind == "SNU_ERP_OFFICIAL":
            if (cfg.get("semesters",{}).get(term) or {}).get("status") == "ARCHIVED":
                issues.append("archived_term")
            if not timetable_codes or not term or timetable_codes != doc_courses:
                issues.append("incomplete_personal_schedule")
            if is_future_term:
                if not doc_group or (term != expected_next and not candidate.get("roll_matched")):
                    issues.append("unverified_future_group_or_term")
                if not candidate.get("effective_date"):
                    issues.append("missing_official_commencement")
                elif not is_term_current(term,datetime.fromisoformat(str(candidate["effective_date"])[:10])):
                    issues.append("commencement_term_mismatch")
            elif known and not known.issubset(timetable_codes):
                issues.append("missing_current_courses")
            if candidate.get("timetable"):
                issues.extend(validate_timetable(candidate["timetable"]))
                for rows in candidate["timetable"].values():
                    slots = sorted(slot for r in rows if (slot := parse_slot(r.get("time",""))))
                    if any(a[1] > b[0] for a,b in zip(slots,slots[1:])):
                        issues.append("overlapping_sessions")
        if source_kind == "COLLEGE_EMAIL_NOTICE" and candidate.get("event_date"):
            if not candidate.get("notice_id") or candidate.get("target_course") not in known:
                issues.append("ambiguous_date_exception")
        if not permanent and candidate.get("event_date") and term != active_label:
            issues.append("exception_outside_active_semester")

        if issues:
            return {"decision": "REVIEW", "issues": issues, "permanent": permanent}
        if not permanent:
            return {"decision": "APPLY", "issues": [], "permanent": False}
        if candidate["source"]["kind"] != "SNU_ERP_OFFICIAL":
            return {"decision": "APPLY", "issues": [], "permanent": True, "requires_effective_date": True}
        return {"decision": "APPLY", "issues": [], "permanent": True}

    def _identity(self) -> Dict[str, str]:
        try:
            from agent.awareness.college_google import load_secret
            return load_secret(academic_root() / "identity.dpapi.json") or {}
        except Exception:
            return {}

    def _park_review(self, candidate: Dict[str, Any], verdict: Dict[str, Any], reason: str) -> Dict[str, Any]:
        state = self.state()
        item = {
            "id": "REV-" + hashlib.sha256((str(candidate.get("term")) + candidate["source"].get("reference", "") + str(candidate.get("fingerprint"))).encode()).hexdigest()[:10],
            "term": candidate.get("term"),
            "reason": verdict["issues"],
            "decision_was": verdict["decision"],
            "source": candidate.get("source", {}),
            "event_date": candidate.get("event_date"),
            "permanent_hint": candidate.get("permanent_hint", False),
            "created_at": _now_ist().isoformat(),
            "status": "OPEN",
            "trigger": reason,
        }
        existing = next((x for x in state["review_items"] if x["id"] == item["id"] or (
            not x.get("term") and item["source"].get("kind")=="ACADEMIC_GMAIL"
            and x.get("source",{}).get("reference")==item["source"].get("reference"))), None)
        if existing:
            existing.update(id=item["id"],term=item["term"],reason=item["reason"], trigger=reason)
        else:
            state["review_items"].append(item)
            state["review_items"] = state["review_items"][-100:]
        self._save(state)
        return item

    # ------------------------------------------------------------------ apply
    def _reload_schedule_store(self) -> bool:
        try:
            from actions.college_schedule import schedule_query_engine
            schedule_query_engine.store.reload()
            self._schedule_reload_stale = False
            return True
        except Exception as exc:
            self._schedule_reload_stale = True
            logger.warning(
                "operation=semester_schedule_reload phase=reload outcome=stale exception_class=%s",
                type(exc).__name__,
            )
            return False

    def _apply_candidate(self, cfg: Dict[str, Any], candidate: Dict[str, Any]) -> Dict[str, Any]:
        from actions.college_mode import load_college_config, save_college_config
        cfg = load_college_config()
        if candidate.get("effective_date") and not candidate.get("timetable") and not candidate.get("event_date"):
            term = candidate.get("term") or ""
            semesters = cfg.setdefault("semesters", {})
            if term and term in semesters:
                res = self.set_effective_date(term, candidate["effective_date"], source_kind=candidate.get("source", {}).get("kind"))
                if res.get("success"):
                    self.auto_transition_check(load_college_config())
                return {"applied": bool(res.get("success")), "type": "EFFECTIVE_DATE", **res}
            return {"applied": False, "status": "NO_TIMETABLE_YET", "term": term}
        if candidate.get("event_date") and not candidate.get("timetable"):
            return self._apply_date_exception(cfg, candidate)
        if candidate.get("event_date") and candidate.get("timetable") and not candidate.get("permanent_hint"):
            return self._apply_date_exception(cfg, candidate)
        return self._apply_timetable(cfg, candidate)

    def _apply_date_exception(self, cfg: Dict[str, Any], candidate: Dict[str, Any]) -> Dict[str, Any]:
        """One-day cancellation / rescheduling: writes a date_override, never the weekly table."""
        from actions.college_mode import save_college_config
        date_iso = candidate.get("event_date")
        if not date_iso:
            return {"applied": False, "status": "MISSING_EVENT_DATE"}
        overrides = cfg.setdefault("date_overrides", {})
        previous = copy.deepcopy(overrides.get(date_iso))
        base_key = datetime.fromisoformat(date_iso).strftime("%A")
        active_rec = self.active_semester_record(cfg) or {}
        weekly_tt = cfg.get("timetable") or active_rec.get("timetable") or {}
        rows = copy.deepcopy(previous if previous is not None else weekly_tt.get(base_key, []))
        notice = None
        if candidate.get("notice_id"):
            try:
                from actions.college_intelligence import get_college_intelligence
                notice = get_college_intelligence().state()["notices"].get(candidate["notice_id"])
            except Exception:
                notice = None
        cancelled = bool(notice and notice.get("cancelled")) or bool(re.search(r"(?i)\bcancel", candidate["source"].get("reference", "")))
        new_start = str(notice.get("start_time") or "") if notice else ""
        new_end = str(notice.get("end_time") or "") if notice else ""
        subject_code = normalize_code(notice.get("subject") or "") if notice else ""
        new_rows = []
        for row in rows:
            entry = {**row, "date": date_iso, "source": "COLLEGE_EMAIL_NOTICE", "source_message_id": candidate.get("notice_id")}
            if cancelled and (not subject_code or normalize_code(row.get("course")) == subject_code):
                entry["cancelled"] = True
            elif new_start and subject_code and normalize_code(row.get("course")) == subject_code:
                entry["time"] = f"{new_start} - {new_end or new_start}"
                entry["previous_time"] = row.get("time")
            new_rows.append(entry)
        if (not cancelled) and new_start and subject_code and not any(normalize_code(r.get("course")) == subject_code for r in new_rows):
            new_rows.append({"time": f"{new_start} - {new_end or new_start}", "course": subject_code,
                             "name": notice.get("title") or "", "kind": "Lecture",
                             "room": notice.get("location") or "TBA", "room_verified": bool(notice.get("location")),
                             "date": date_iso, "source": "COLLEGE_EMAIL_NOTICE", "source_message_id": candidate.get("notice_id")})
        if previous == new_rows:
            return {"applied": False, "status": "IDENTICAL_EXCEPTION"}
        overrides[date_iso] = new_rows
        if not save_college_config(cfg):
            return {"applied": False, "status": "SAVE_FAILED"}
        self._reload_schedule_store()
        self._record_change({
            "type": "DATE_EXCEPTION", "semester": cfg.get("active_semester") or cfg.get("semester", ""),
            "date": date_iso, "cancelled": cancelled, "previous": previous,
            "new": new_rows, "source": candidate.get("source", {}),
        })
        self.reconcile_class_reminders(cfg)
        if cancelled:
            message = f"Boss, {date_iso} ki class official email ke according cancel ho gayi hai. Us din ka reminder cancel kar diya hai; weekly timetable unchanged hai."
        else:
            message = f"Boss, {date_iso} ke liye official schedule update apply kar diya hai. Weekly timetable unchanged hai; sirf us din ka exception record kiya hai."
        self._notify(message)
        return {"applied": True, "type": "DATE_EXCEPTION", "date": date_iso, "cancelled": cancelled}

    def _apply_timetable(self, cfg: Dict[str, Any], candidate: Dict[str, Any]) -> Dict[str, Any]:
        """Permanent verified revision or new-semester timetable install."""
        from actions.college_mode import save_college_config
        term = candidate.get("term") or ""
        semesters = cfg.setdefault("semesters", {})
        target_label = term if (term and (term in semesters or is_term_current(term) or term == next_term_label(cfg.get("semester", "")) or detect_term_label(term))) else (cfg.get("active_semester") or cfg.get("semester", ""))
        record = semesters.setdefault(target_label, {
            "semester": target_label, "status": "DRAFT",
            "timetable": {}, "courses": [], "source": {}, "effective_date": None,
        })
        new_tt = coerce_timetable_map(candidate.get("timetable"))
        active_row = cfg.get("active_semester") == target_label or record.get("status") == "ACTIVE"
        old_timetable = copy.deepcopy(record.get("timetable", {}))
        changes = diff_timetables(old_timetable, new_tt) if old_timetable else []
        prev_src_kind = (record.get("source") or {}).get("kind", "")
        new_src_kind = (candidate.get("source") or {}).get("kind", "")
        if (old_timetable and not changes and prev_src_kind == new_src_kind
                and (not candidate.get("effective_date") or candidate["effective_date"] == record.get("effective_date"))
                and (not candidate.get("group") or candidate["group"] == record.get("group"))):
            return {"applied": False, "status": "IDENTICAL_TIMETABLE", "semester": target_label}
        previous_record = copy.deepcopy(record)
        if new_tt:
            record["timetable"] = copy.deepcopy(new_tt)
        if candidate.get("effective_date") and (not record.get("effective_date") or new_src_kind == "SNU_ERP_OFFICIAL"):
            record["effective_date"] = candidate["effective_date"]
            record["effective_date_source"] = new_src_kind or "VERIFIED_SOURCE"
        if candidate.get("courses"):
            merged = {} if new_src_kind == "SNU_ERP_OFFICIAL" else {normalize_code(c.get("code")): c for c in record.get("courses", [])}
            for c in candidate["courses"]:
                merged.setdefault(normalize_code(c.get("code")), c)
            record["courses"] = list(merged.values())
        if candidate.get("group"):
            record["group"] = candidate["group"]
        record["source"] = candidate.get("source", {})
        record["sessions"] = session_count(record["timetable"])
        record["contact_hours"] = contact_hours(record["timetable"])
        record["verified_at"] = _now_ist().isoformat()
        if active_row:
            if new_tt:
                cfg["timetable"] = copy.deepcopy(record["timetable"])
            if candidate.get("group"):
                cfg["group"] = candidate["group"]
            self._sync_subjects(cfg, record)
            if not save_college_config(cfg):
                return {"applied": False, "status": "SAVE_FAILED"}
            self._reload_schedule_store()
            self._record_version(target_label, record["timetable"], record["source"], record.get("effective_date"), "REVISION")
            self._record_change({"type": "REVISION", "semester": target_label, "changes": changes,
                                 "source": candidate.get("source", {}),
                                 "previous_fingerprint": timetable_fingerprint(old_timetable or {}),
                                 "new_fingerprint": timetable_fingerprint(record["timetable"])})
            self.reconcile_class_reminders(cfg)
            self._notify_revision(target_label, changes)
            return {"applied": True, "type": "REVISION", "semester": target_label, "changes": changes}
        record["status"] = record.get("status") or "DRAFT"
        if not save_college_config(cfg):
            return {"applied": False, "status": "SAVE_FAILED"}
        self._reload_schedule_store()
        self._record_version(target_label, record["timetable"], record["source"], record.get("effective_date"), "UPDATE_DRAFT")
        self._record_change({"type": "DRAFT_UPDATE", "semester": target_label,
                             "changes": changes,
                             "source": candidate.get("source", {})})
        self.auto_transition_check(cfg)
        if record.get("status") == "DRAFT":
            self._notify(f"Boss, {target_label} ka verified timetable data mil gaya hai. Semester abhi DRAFT hai; effective date verify hote hi activate kar dunga.")
        return {"applied": True, "type": "DRAFT_UPDATE" if record.get("status") == "DRAFT" else "ACTIVATED", "semester": target_label, "changes": changes}

    def _notify_revision(self, semester: str, changes: List[Dict[str, Any]]) -> None:
        if not changes:
            return
        parts = []
        for change in changes[:4]:
            course = change.get("course", "class")
            if change["type"] == "CHANGED" and "time" in change["fields"]:
                prev = change["fields"]["time"]["previous"]
                new = change["fields"]["time"]["new"]
                parts.append(f"{course} {change['day']} {prev} se {new}")
            elif change["type"] == "CHANGED" and "room" in change["fields"]:
                parts.append(f"{course} {change['day']} room {change['fields']['room']['previous']} -> {change['fields']['room']['new']}")
            elif change["type"] == "ADDED":
                parts.append(f"{course} {change['day']} {change['new'].get('time', '')} added")
            elif change["type"] == "REMOVED":
                parts.append(f"{course} {change['day']} {change['previous'].get('time', '')} removed")
        message = "Boss, verified timetable update apply ho gaya hai: " + "; ".join(parts) + ". Reminders update kar diye hain."
        self._notify(message[:800])

    def _notify(self, text: str) -> None:
        try:
            from actions.college_intelligence import get_college_intelligence
            get_college_intelligence().notify(text)
        except Exception:
            pass

    # ------------------------------------------------------------- transitions
    def auto_transition_check(self, cfg: Dict[str, Any], report: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """Activate a verified draft on its effective date; archive the previous semester."""
        from actions.college_mode import load_college_config, save_college_config
        cfg = cfg if cfg is not None else load_college_config()
        semesters = cfg.get("semesters") or {}
        today = _now_ist().date()
        state = self.state()
        activated = None
        for label, record in semesters.items():
            if record.get("status") == "DRAFT" and record.get("effective_date"):
                try:
                    effective = datetime.fromisoformat(str(record["effective_date"])[:10]).date()
                except ValueError:
                    continue
                reg_iso = (state.get("registrar_dates") or {}).get(label, {}).get("date")
                if reg_iso:
                    try:
                        reg_date = datetime.fromisoformat(str(reg_iso)[:10]).date()
                        if today < reg_date or effective < reg_date:
                            continue
                    except ValueError:
                        pass
                explicit = record.get("effective_date_source") == "USER_CONFIRMED"
                verified = ((record.get("source") or {}).get("kind") == "SNU_ERP_OFFICIAL"
                            and record.get("effective_date_source") == "SNU_ERP_OFFICIAL"
                            and record.get("verified_at") and record.get("group") and record.get("courses"))
                if effective <= today and (explicit or verified) and record.get("timetable") and self.auto_sync_enabled(cfg):
                    activated = self._activate(cfg, label, report)
                    break
        return activated

    def _activate(self, cfg: Dict[str, Any], label: str, report: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        from actions.college_mode import load_college_config, save_college_config
        cfg = cfg if cfg is not None else load_college_config()
        semesters = cfg.setdefault("semesters", {})
        record = semesters.get(label)
        if not record:
            return {"activated": False, "status": "UNKNOWN_SEMESTER"}
        previous_label = cfg.get("active_semester") or cfg.get("semester", "")
        if previous_label and previous_label != label and previous_label in semesters:
            semesters[previous_label]["status"] = "ARCHIVED"
            semesters[previous_label]["archived_at"] = _now_ist().isoformat()
        record["status"] = "ACTIVE"
        record["activated_at"] = _now_ist().isoformat()
        cfg["active_semester"] = label
        cfg["semester"] = label
        cfg["timetable"] = copy.deepcopy(record.get("timetable", {}))
        cfg["courses"] = copy.deepcopy(record.get("courses", []))
        if record.get("group"):
            cfg["group"] = record["group"]
        self._sync_subjects(cfg, record)
        if not save_college_config(cfg):
            return {"activated": False, "status": "SAVE_FAILED"}
        self._reload_schedule_store()
        self._record_version(label, record["timetable"], record.get("source", {}), record.get("effective_date"), "ACTIVATION")
        self._record_change({"type": "ACTIVATION", "semester": label, "previous": previous_label,
                             "effective_date": record.get("effective_date")})
        self.reconcile_class_reminders(cfg)
        summary = f"{session_count(record['timetable'])} sessions, {contact_hours(record['timetable'])} contact hours"
        self._notify(f"Boss, {label} officially activate ho gaya hai ({summary}). Naye semester ke class reminders start ho gaye hain; purane band kar diye hain.")
        if report is not None:
            report["transition"] = {"activated": label, "previous": previous_label}
        return {"activated": True, "semester": label, "previous": previous_label}

    def _sync_subjects(self, cfg: Dict[str, Any], record: Dict[str, Any]) -> None:
        """Dynamically refresh the email-course correlation from verified enrollment."""
        subjects: Dict[str, List[str]] = {}
        for course in record.get("courses", []):
            code = normalize_code(course.get("code"))
            if not code:
                continue
            terms = {code, code.replace(" ", "").lower(), code.lower()}
            name = str(course.get("name") or "")
            for word in re.findall(r"[A-Za-z]{4,}", name.lower()):
                terms.add(word)
            subjects[code] = sorted(t for t in terms if t)[:30]
        if subjects:
            cfg["subjects"] = subjects

    def set_effective_date(self, semester: str, date_iso: Optional[str], *, source_kind: Optional[str] = None) -> Dict[str, Any]:
        from actions.college_mode import load_college_config, save_college_config
        cfg = self.ensure_semester_records()
        record = (cfg.get("semesters") or {}).get(semester)
        if not record:
            return {"success": False, "status": "UNKNOWN_SEMESTER"}
        previous = record.get("effective_date")
        if date_iso:
            try:
                datetime.fromisoformat(str(date_iso)[:10])
            except ValueError:
                return {"success": False, "status": "INVALID_DATE"}
        record["effective_date"] = date_iso
        record["effective_date_source"] = source_kind or ("USER_CONFIRMED" if date_iso else None)
        if not save_college_config(cfg):
            return {"success": False, "status": "SAVE_FAILED"}
        self._record_change({"type": "EFFECTIVE_DATE", "semester": semester, "previous": previous, "new": date_iso})
        return {"success": True, "semester": semester, "effective_date": date_iso}

    def semester_history(self) -> Dict[str, Any]:
        cfg = self.ensure_semester_records()
        state = self.state()
        return {
            "student_profile": cfg.get("student_profile") or self.ensure_student_profile(),
            "active_semester": cfg.get("active_semester") or cfg.get("semester"),
            "semesters": {
                label: {
                    "status": rec.get("status"),
                    "group": rec.get("group"),
                    "effective_date": rec.get("effective_date"),
                    "tentative_start": rec.get("tentative_start"),
                    "sessions": rec.get("sessions") or session_count(rec.get("timetable", {})),
                    "contact_hours": rec.get("contact_hours") or contact_hours(rec.get("timetable", {})),
                    "courses_count": len(rec.get("courses") or []),
                    "source": rec.get("source", {}),
                }
                for label, rec in (cfg.get("semesters") or {}).items()
            },
            "versions": [
                {k: v for k, v in ver.items() if k != "timetable"}
                for ver in state.get("versions", [])[-25:]
            ],
            "changes": state.get("changes", [])[-25:],
        }

    def set_reminder_preferences(self, *, minutes_before: Optional[List[int]] = None,
                                 remind_practicals: Optional[bool] = None,
                                 first_class_only: Optional[bool] = None) -> Dict[str, Any]:
        state = self.state()
        prefs = dict(state.get("reminder_prefs") or {"minutes_before": [15], "remind_practicals": True, "first_class_only": False})
        if minutes_before is not None:
            cleaned = sorted({int(m) for m in minutes_before if 0 <= int(m) <= 180}, reverse=True)[:3]
            prefs["minutes_before"] = cleaned or [15]
        if remind_practicals is not None:
            prefs["remind_practicals"] = bool(remind_practicals)
        if first_class_only is not None:
            prefs["first_class_only"] = bool(first_class_only)
        state["reminder_prefs"] = prefs
        self._save(state)
        reconciled = self.reconcile_class_reminders()
        return {"success": True, "reminder_prefs": prefs, "reconciled": reconciled}

    def next_semester_status_message(self) -> str:
        summary = self.status_summary()
        next_label = summary.get("next_semester") or "next semester"
        next_status = summary.get("next_semester_status")
        if next_status == "NOT_INSTALLED":
            return "Boss, next semester ka verified timetable abhi available nahi hai. Main authorized sources monitor kar raha hoon."
        if next_status == "DRAFT":
            tentative = summary.get("next_semester_tentative_start") or "TBA"
            if summary.get("registrar_start") and not summary.get("next_semester_effective_date"):
                return f"{next_label} DRAFT. Registrar start {summary['registrar_start']}. Personal timetable verification pending."
            eff = summary.get("next_semester_effective_date")
            sess = summary.get("next_semester_sessions") or 0
            hrs = summary.get("next_semester_contact_hours") or 0
            if eff:
                return f"Boss, {next_label} ({sess} sessions, {hrs} hours) DRAFT/PENDING_ACTIVATION mein ready hai; official effective date {eff} ko activate hoga."
            return f"Boss, {next_label} ({sess} sessions, {hrs} hours, tentative {tentative}) abhi DRAFT mein hai. Official university verification aur effective date milte hi activate kar dunga."
        return f"Boss, {next_label} status: {next_status}."

    def restore_previous_version(self, semester: Optional[str] = None) -> Dict[str, Any]:
        from actions.college_mode import load_college_config, save_college_config
        cfg = load_college_config()
        semester = semester or cfg.get("active_semester") or cfg.get("semester", "")
        state = self.state()
        versions = [v for v in state["versions"] if v["semester"] == semester and v["action"] in ("REVISION", "ACTIVATION", "RESTORE", "INSTALL_DRAFT", "UPDATE_DRAFT")]
        if len(versions) < 2:
            return {"success": False, "status": "NO_PREVIOUS_VERSION"}
        current, previous = versions[-1], versions[-2]
        record = (cfg.get("semesters") or {}).get(semester)
        if not record:
            return {"success": False, "status": "UNKNOWN_SEMESTER"}
        record["timetable"] = copy.deepcopy(previous["timetable"])
        record["sessions"] = session_count(record["timetable"])
        record["contact_hours"] = contact_hours(record["timetable"])
        if cfg.get("active_semester") == semester:
            cfg["timetable"] = copy.deepcopy(previous["timetable"])
        if not save_college_config(cfg):
            return {"success": False, "status": "SAVE_FAILED"}
        self._reload_schedule_store()
        self._record_version(semester, record["timetable"], {"kind": "RESTORE", "reference": previous["version_id"]},
                             record.get("effective_date"), "RESTORE")
        self._record_change({"type": "RESTORE", "semester": semester,
                             "restored_to": previous["version_id"], "from": current["version_id"]})
        self.reconcile_class_reminders(cfg)
        self._notify(f"Boss, {semester} ka timetable previous version par restore kar diya hai.")
        return {"success": True, "semester": semester, "restored_to": previous["version_id"]}

    # -------------------------------------------------------------- reminders
    def reconcile_class_reminders(self, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Keep a rolling window of one-shot class reminders aligned to the verified timetable."""
        from actions.college_mode import load_college_config
        from actions.college_mode import classes_on
        from core.reminder_scheduler import get_reminder_scheduler, ReminderStatus
        cfg = cfg if cfg is not None else load_college_config()
        record = self.active_semester_record(cfg) or {}
        sched = get_reminder_scheduler()
        pending = sched.list_reminders(status=ReminderStatus.PENDING)
        if record and record.get("status") != "ACTIVE":
            # A DRAFT/ARCHIVED semester never generates class reminders; cancel stale class reminders too.
            cancelled = []
            for item in pending:
                if (item.message or "").startswith("[CLASS:"):
                    sched.cancel_reminder(item.reminder_id)
                    cancelled.append(item.reminder_id)
            return {"scheduled": 0, "cancelled": len(cancelled), "cancelled_ids": cancelled, "status": f"SEMESTER_{record.get('status')}"}
        semester = record.get("semester") or cfg.get("semester", "")
        timetable = coerce_timetable_map((record.get("timetable") if record else cfg.get("timetable", {})) or {})
        prefs = self.state().get("reminder_prefs") or {}
        leads = [int(m) for m in (prefs.get("minutes_before") or [15]) if int(m) >= 0][:3]
        first_only = bool(prefs.get("first_class_only", False))
        now = _now_ist()
        occurrences: Dict[str, Dict[str, Any]] = {}
        horizon_end = now + timedelta(days=8)
        for offset in range(9):
            day = (now + timedelta(days=offset)).date()
            if day > horizon_end.date():
                break
            day_iso = day.isoformat()
            rows = classes_on(cfg, day, timetable)
            day_rows_added = 0
            for row in rows or []:
                if row.get("cancelled") or row.get("date") and row.get("date") != day_iso:
                    continue
                slot = parse_slot(row.get("time", ""))
                if not slot:
                    continue
                code = normalize_code(row.get("course"))
                start_h, start_m = (int(x) for x in slot[0].split(":"))
                start_dt = datetime(day.year, day.month, day.day, start_h, start_m, tzinfo=IST)
                if start_dt < now:
                    continue
                kind = str(row.get("kind") or "").lower()
                if kind == "practical" and prefs.get("remind_practicals") is False:
                    continue
                if first_only and day_rows_added >= 1:
                    break
                marker = f"[CLASS:{semester}|{day_iso}|{code}|{slot[0]}]"
                for lead in leads:
                    fire = start_dt - timedelta(minutes=lead)
                    if fire < now:
                        continue
                    room = row.get("room") or "TBA"
                    room_verified = row.get("room_verified", True)
                    room_txt = room if room_verified else f"{room} (room to be confirmed)"
                    kind_word = "practical" if kind == "practical" else ("tutorial" if kind == "tutorial" else "lecture")
                    lead_txt = f"{lead} minutes mein" if lead else "abhi"
                    expected_msg = f"{marker}|lead{lead}] Boss, {lead_txt} {row.get('name') or code} ka {kind_word} hai. Room {room_txt}."
                    occurrences[f"{marker}|lead{lead}"] = {
                        "marker": marker, "lead": lead, "fire": fire,
                        "course": code, "name": row.get("name") or "", "room": room,
                        "room_verified": room_verified, "kind": row.get("kind") or "Class",
                        "message": expected_msg,
                    }
                day_rows_added += 1
        existing: Dict[str, Any] = {}
        for item in pending:
            match = re.search(r"(\[CLASS:[^\]]+\])(?:\|lead(\d+)\])?", item.message or "")
            if match:
                lead_val = match.group(2) or str(leads[0] if leads else 15)
                existing[f"{match.group(1)}|lead{lead_val}"] = item
        scheduled, cancelled = [], []
        for key, occ in occurrences.items():
            item = existing.get(key)
            if item is not None and item.message != occ["message"]:
                sched.cancel_reminder(item.reminder_id)
                cancelled.append(item.reminder_id)
                item = None
            if item is None:
                new_item = sched.schedule_reminder(
                    message=occ["message"],
                    target_dt=occ["fire"].replace(tzinfo=None),
                    timezone="Asia/Kolkata",
                )
                scheduled.append(new_item.reminder_id)
        for key, item in existing.items():
            if key not in occurrences and (item.message or "").startswith("[CLASS:"):
                sched.cancel_reminder(item.reminder_id)
                cancelled.append(item.reminder_id)
        return {"scheduled": len(scheduled), "cancelled": len(cancelled), "scheduled_ids": scheduled, "cancelled_ids": cancelled}

    # ---------------------------------------------------------------- calendar
    def sync_semester_calendar(self, *, approved: bool = False, cancel_previous: bool = False) -> Dict[str, Any]:
        """Create/refresh weekly recurring events for the ACTIVE semester.
        Requires explicit approval; only touches events with the JARVIS-CLASS- id prefix."""
        from actions.college_mode import load_college_config
        cfg = load_college_config()
        if not approved:
            return {"success": False, "status": "APPROVAL_REQUIRED",
                    "message": "Google Calendar sync needs explicit approval from the Semester Auto-Sync panel."}
        state = self.state()
        state["calendar_approval"] = {"approved_at": _now_ist().isoformat()}
        self._save(state)
        record = self.active_semester_record(cfg) or {}
        semester = record.get("semester") or cfg.get("semester", "")
        start_date = record.get("effective_date") or (cfg.get("semester_progress") or {}).get("start_date")
        end_date = record.get("end_date") or (cfg.get("semester_progress") or {}).get("end_date")
        try:
            from actions.college_intelligence import get_college_intelligence
            ci = get_college_intelligence()
            email = ci.config()["email"]
            ci.permitted("CALENDAR_WRITE")
            with ci.operation_lock:
                created = cancelled = 0
                tzname = ci.config().get("timezone", "Asia/Kolkata")
                prefix = f"JARVIS-CLASS-{hashlib.sha256(semester.encode()).hexdigest()[:8]}"
                start_day = start_date or _now_ist().date().isoformat()
                for day, rows in (record.get("timetable") or {}).items():
                    if day not in DAYS:
                        continue
                    for row in rows:
                        slot = parse_slot(row.get("time", ""))
                        if not slot:
                            continue
                        code = normalize_code(row.get("course"))
                        event_id = f"{prefix}-{day[:3].lower()}-{slot[0].replace(':', '')}"
                        title = f"{row.get('name') or code} ({row.get('kind') or 'Class'})"
                        location = row.get("room") or "TBA"
                        rrule = f"RRULE:FREQ=WEEKLY;BYDAY={day[:2].upper()}"
                        if end_date:
                            rrule += f";UNTIL={end_date.replace('-', '')}T235959Z"
                        body = {"id": event_id, "summary": title, "location": location,
                                "description": f"JARVIS-managed class event. Semester: {semester}. Source: {record.get('source', {}).get('kind', 'UNKNOWN')}.",
                                "start": {"dateTime": f"{start_day}T{slot[0]}:00", "timeZone": tzname},
                                "end": {"dateTime": f"{start_day}T{slot[1]}:00", "timeZone": tzname},
                                "recurrence": [rrule],
                                "reminders": {"useDefault": True}}
                        try:
                            ci.calendar.api("PUT", f"calendars/primary/events/{event_id}", email, json=body)
                            created += 1
                        except Exception:
                            try:
                                ci.calendar.api("POST", "calendars/primary/events", email, json=body)
                                created += 1
                            except Exception:
                                continue
                if cancel_previous:
                    cancelled = self._cancel_prev_semester_events(ci, email, current_prefix=prefix)
                return {"success": True, "created": created, "cancelled": cancelled, "prefix": prefix, "semester": semester}
        except Exception as exc:
            code = str(exc) if re.fullmatch(r"[A-Z_]{3,45}", str(exc)) else type(exc).__name__
            return {"success": False, "status": code, "message": str(exc)[:200]}

    def _cancel_prev_semester_events(self, ci, email: str, current_prefix: str = "") -> int:
        count = 0
        failed_deletes = 0
        listing_failed = False
        page_token: Optional[str] = None
        seen_tokens = set()
        try:
            for _ in range(20):
                params = {"maxResults": 50, "q": "JARVIS-managed class event", "showDeleted": "false"}
                if page_token:
                    params["pageToken"] = page_token
                data = ci.calendar_read.api("GET", "calendars/primary/events", email, params=params)
                for item in data.get("items", []) or []:
                    eid = str(item.get("id", ""))
                    desc = str(item.get("description") or "")
                    if "JARVIS-managed class event" in desc and eid.startswith("JARVIS-CLASS-") and (not current_prefix or not eid.startswith(current_prefix)):
                        try:
                            ci.calendar.api("DELETE", f"calendars/primary/events/{eid}", email)
                            count += 1
                        except Exception as del_exc:
                            failed_deletes += 1
                            logger.warning(
                                "operation=cancel_prev_semester_events phase=delete outcome=error exception_class=%s",
                                type(del_exc).__name__,
                            )
                next_tok = data.get("nextPageToken")
                if not next_tok or not isinstance(next_tok, str) or next_tok in seen_tokens:
                    break
                seen_tokens.add(next_tok)
                page_token = next_tok
        except Exception as exc:
            listing_failed = True
            logger.warning(
                "operation=cancel_prev_semester_events phase=list outcome=error exception_class=%s",
                type(exc).__name__,
            )
        self._last_cancel_report = {
            "cancelled": count,
            "failed_deletes": failed_deletes,
            "listing_failed": listing_failed,
            "partial": bool(listing_failed or failed_deletes > 0),
        }
        return count


# ------------------------------------------------------------------ grid parser
def _to_24h(clock: str, ampm: str = "") -> str:
    h_s, m_s = clock.strip().split(":")
    h, m = int(h_s), int(m_s)
    suf = (ampm or "").upper()
    if suf == "PM" and h != 12:
        h += 12
    elif suf == "AM" and h == 12:
        h = 0
    return f"{h:02d}:{m:02d}"


def _expand_ps_days(token: str) -> List[str]:
    pairs = {"Mo": "Monday", "Tu": "Tuesday", "We": "Wednesday", "Th": "Thursday", "Fr": "Friday"}
    out: List[str] = []
    for i in range(0, len(token), 2):
        d = pairs.get(token[i:i + 2].title())
        if d and d not in out:
            out.append(d)
    return out


def parse_timetable_grid(content: str) -> tuple:
    """Extract a weekly timetable and optional group/section from portal HTML/text.
    Supports both weekday sections and PeopleSoft 'MoWeFr 8:00AM - 9:00AM' rows; unknown rooms stay TBA."""
    if not content:
        return {}, ""
    text = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>", " ", content)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"&nbsp;?", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    group = ""
    group_match = re.search(r"(?i)\b(?:group|section|batch)\s*[:\-]?\s*([A-Z]{2,4}\d{1,3}[A-Z0-9]*)\b", text)
    if group_match:
        group = group_match.group(1).upper()
    timetable: Dict[str, List[dict]] = {}
    day_spans = []
    for day in DAYS:
        for match in re.finditer(r"(?i)\b" + day + r"\b", text):
            day_spans.append((match.start(), day))
    day_spans.sort()
    code_pattern = re.compile(r"\b([A-Z]{2,5}\s?\d{3,4})\b")
    time_pattern = re.compile(r"\b(\d{1,2}:\d{2})\s*(AM|PM)?\s*-\s*(\d{1,2}:\d{2})\s*(AM|PM)?\b", re.I)
    for index, (pos, day) in enumerate(day_spans):
        window = text[pos:day_spans[index + 1][0] if index + 1 < len(day_spans) else pos + 600]
        rows = timetable.setdefault(day, [])
        for code_match in code_pattern.finditer(window):
            start_pos, end_pos = code_match.span()
            tail = window[end_pos:end_pos + 160]
            slot = time_pattern.search(tail[:120])
            if not slot:
                continue
            room_match = re.search(r"(?i)\b(?:room|rm|lab|hall)\s*[:\-]?\s*([A-Z]\d{3}[A-Z]?)\b", tail)
            kind = "Lecture"
            if re.search(r"(?i)\bpractical|lab\b", tail):
                kind = "Practical"
            elif re.search(r"(?i)\btutorial|tut\b", tail):
                kind = "Tutorial"
            t_start = _to_24h(slot.group(1), slot.group(2) or slot.group(4) or "")
            t_end = _to_24h(slot.group(3), slot.group(4) or slot.group(2) or "")
            rows.append({
                "time": f"{t_start} - {t_end}",
                "course": normalize_code(code_match.group(1)),
                "kind": kind,
                "room": room_match.group(1).upper() if room_match else "TBA",
                "room_verified": bool(room_match),
            })
        if not rows:
            timetable.pop(day, None)

    # Also parse PeopleSoft My Class Schedule blocks (e.g. "MED 1001 ... MoWeFr 8:00AM - 9:00AM Room B315")
    ps_pat = re.compile(
        r"\b([A-Z]{2,5}\s?\d{3,4})\b([^\n]{0,220}?)\b((?:Mo|Tu|We|Th|Fr)+)\s+(\d{1,2}:\d{2})\s*(AM|PM)?\s*-\s*(\d{1,2}:\d{2})\s*(AM|PM)?([^\n]{0,120})",
        re.I,
    )
    if not timetable:
        for m in ps_pat.finditer(text):
            code = normalize_code(m.group(1))
            meta = f"{m.group(2)} {m.group(8)}"
            days = _expand_ps_days(m.group(3).title())
            t_start = _to_24h(m.group(4), m.group(5) or m.group(7) or "")
            t_end = _to_24h(m.group(6), m.group(7) or m.group(5) or "")
            room_match = re.search(r"(?i)\b(?:room|rm|lab|hall)\s*[:\-]?\s*([A-Z]\d{3}[A-Z]?)\b", meta)
            kind = "Practical" if re.search(r"(?i)\bpractical|lab\b", meta) else ("Tutorial" if re.search(r"(?i)\btutorial|tut\b", meta) else "Lecture")
            for day in days:
                row = {
                    "time": f"{t_start} - {t_end}",
                    "course": code,
                    "kind": kind,
                    "room": room_match.group(1).upper() if room_match else "TBA",
                    "room_verified": bool(room_match),
                }
                existing = timetable.setdefault(day, [])
                if not any(r["time"] == row["time"] and r["course"] == row["course"] for r in existing):
                    existing.append(row)
    return timetable, group


def detect_term_label(text: str) -> str:
    match = re.search(r"(?<![A-Za-z])(Monsoon|Spring|Autumn|Winter)[\s_-]+(?:Semester[\s_-]+)?(\d{4})(?!\d)", str(text or ""), re.I)
    return f"{match[1].title()} Semester {match[2]}" if match else ""


def mentions_term(text: str, label: str) -> bool:
    lowered = str(text or "").lower()
    parts = str(label or "").lower().split()
    if len(parts) < 3:
        return False
    return parts[0] in lowered and parts[-1] in lowered


def extract_effective_date(text: str) -> Optional[str]:
    """Extract YYYY-MM-DD effective/commencement date from text if unambiguously present."""
    src = str(text or "")
    m = re.search(r"(?i)(?:w\.e\.f\.?|with\s+effect\s+from|effective(?:\s+from|\s+date)?|commenc(?:es|ing|ement)|starts\s+on)[:\s\-]*(\d{4}-\d{2}-\d{2}|[A-Za-z]+\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+[A-Za-z]+\s+\d{4})", src)
    if not m:
        return None
    raw = m.group(1).strip().replace(",", "")
    for fmt in ("%Y-%m-%d", "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def rows_from_notice(notice: Dict[str, Any]) -> tuple:
    """Derive day -> rows timetable mapping from an approved/extracted notice's fields."""
    issues: List[str] = []
    timetable: Dict[str, List[dict]] = {}
    text = f"{notice.get('title', '')} {notice.get('text', '')}"
    start = notice.get("start_time")
    end = notice.get("end_time")
    subject = notice.get("subject") or ""
    event_date = notice.get("event_date")
    day_name = ""
    if event_date:
        try:
            day_name = datetime.fromisoformat(str(event_date)[:10]).strftime("%A")
        except ValueError:
            day_name = ""
    if not day_name:
        for d in DAYS:
            if re.search(rf"(?i)\b{d}\b", text):
                day_name = d
                break
    if start:
        slot = parse_slot(f"{start} - {end or start}")
        time_str = f"{slot[0]} - {slot[1]}" if slot else f"{start} - {end or start}"
        course_code = normalize_code(subject) if re.fullmatch(r"[A-Z]{2,5}\s?\d{3,4}", str(subject).strip().upper()) else str(subject).strip()
        row = {
            "time": time_str,
            "course": course_code,
            "kind": "Tutorial" if re.search(r"(?i)\btutorial\b", text) else ("Practical" if re.search(r"(?i)\bpractical|lab\b", text) else "Lecture"),
            "room": notice.get("location") or "TBA",
            "room_verified": bool(notice.get("location")),
        }
        if day_name:
            timetable[day_name] = [row]
        else:
            issues.append("missing_weekday_in_notice")
    else:
        issues.append("no_session_time_in_notice")
    if not event_date:
        issues.append("missing_event_date")
    return timetable, issues


_engine = None
_engine_lock = threading.Lock()


def get_semester_autosync() -> SemesterAutoSync:
    global _engine
    root = academic_root()
    with _engine_lock:
        if _engine is not None and getattr(_engine, "root", None) != root:
            _engine.root = root
            _engine.state_file = root / "memory" / "semester_autosync.user.json"
        if _engine is None:
            _engine = SemesterAutoSync(root=root)
        return _engine
