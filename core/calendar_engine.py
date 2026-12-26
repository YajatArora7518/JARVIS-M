"""core/calendar_engine.py
Unified Calendar, Recurrence, ICS Import, Conflict Detection & Outbox Proposal Engine.
"""

from __future__ import annotations

import datetime as dt
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.outbox import OutboxKind, OutboxQueue, get_outbox_queue
from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root


def _calendar_store_path(storage_path: Optional[Path] = None) -> Path:
    if storage_path is not None:
        return Path(storage_path)
    return profile_root() / "calendar" / "events.json"


def _parse_iso_dt(value: str) -> dt.datetime:
    s = str(value or "").strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    parsed = dt.datetime.fromisoformat(s)
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return parsed


def _parse_ics_dt(raw: str) -> Optional[dt.datetime]:
    val = str(raw or "").strip().split(":")[-1]
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y%m%dT%H%M%S", "%Y%m%d"):
        try:
            return dt.datetime.strptime(val, fmt)
        except ValueError:
            continue
    return None


@dataclass
class CalendarEvent:
    event_id: str
    title: str
    start_iso: str
    end_iso: str
    location: str = ""
    description: str = ""
    recurrence: str = "none"  # none | daily | weekly | monthly
    attendees: List[str] = field(default_factory=list)
    source: str = "local"
    provenance: str = "USER_REPORTED"
    account_id: str = "local"  # local | personal | college | imported
    account_email: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event_id": self.event_id,
            "title": self.title,
            "start_iso": self.start_iso,
            "end_iso": self.end_iso,
            "location": self.location,
            "description": self.description,
            "recurrence": self.recurrence,
            "attendees": list(self.attendees),
            "source": self.source,
            "provenance": self.provenance,
            "account_id": self.account_id,
            "account_email": self.account_email,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CalendarEvent":
        return cls(
            event_id=str(data.get("event_id") or f"evt_{uuid.uuid4().hex[:10]}"),
            title=str(data.get("title") or "Untitled Event"),
            start_iso=str(data.get("start_iso") or ""),
            end_iso=str(data.get("end_iso") or ""),
            location=str(data.get("location") or ""),
            description=str(data.get("description") or ""),
            recurrence=str(data.get("recurrence") or "none"),
            attendees=list(data.get("attendees") or []),
            source=str(data.get("source") or "local"),
            provenance=str(data.get("provenance") or "USER_REPORTED"),
            account_id=str(data.get("account_id") or "local"),
            account_email=str(data.get("account_email") or ""),
        )


class CalendarEngine:
    """Manages local + ICS + external calendar agenda views and Outbox-gated invites."""

    def __init__(self, storage_path: Optional[Path] = None, outbox: Optional[OutboxQueue] = None):
        self._explicit_path = Path(storage_path) if storage_path is not None else None
        self._outbox = outbox

    @property
    def storage_path(self) -> Path:
        return _calendar_store_path(self._explicit_path)

    @property
    def outbox(self) -> OutboxQueue:
        return self._outbox or get_outbox_queue()

    def _load(self) -> Dict[str, CalendarEvent]:
        raw = safe_read_json(self.storage_path, default={}) or {}
        events = {}
        for item in (raw.get("events", []) if isinstance(raw, dict) else []):
            if isinstance(item, dict) and item.get("event_id"):
                ev = CalendarEvent.from_dict(item)
                events[ev.event_id] = ev
        return events

    def _save(self, events: Dict[str, CalendarEvent]) -> None:
        now = time.time()
        all_rows = [e.to_dict() for e in events.values()]
        atomic_write_json(
            self.storage_path,
            {
                "version": 1,
                "updated_at": now,
                "events": all_rows,
            },
        )
        if self._explicit_path is None:
            acct_dir = self.storage_path.parent / "accounts"
            for acct_key in ("personal", "college", "local"):
                sub_rows = [r for r in all_rows if str(r.get("account_id") or "local").lower() == acct_key]
                atomic_write_json(
                    acct_dir / f"{acct_key}_calendar.json",
                    {"version": 1, "account_id": acct_key, "updated_at": now, "events": sub_rows},
                )

    def add_local_event(
        self,
        *,
        title: str,
        start_iso: str,
        end_iso: str,
        location: str = "",
        description: str = "",
        recurrence: str = "none",
        provenance: str = "USER_REPORTED",
    ) -> CalendarEvent:
        events = self._load()
        ev = CalendarEvent(
            event_id=f"cal_{uuid.uuid4().hex[:10]}",
            title=title,
            start_iso=start_iso,
            end_iso=end_iso,
            location=location,
            description=description,
            recurrence=recurrence,
            provenance=provenance,
        )
        events[ev.event_id] = ev
        self._save(events)
        return ev

    def detect_conflicts(self, start_iso: str, end_iso: str) -> List[Dict[str, Any]]:
        s1, e1 = _parse_iso_dt(start_iso), _parse_iso_dt(end_iso)
        conflicts = []
        for ev in self._load().values():
            try:
                s2, e2 = _parse_iso_dt(ev.start_iso), _parse_iso_dt(ev.end_iso)
            except Exception:
                continue
            if s1 < e2 and s2 < e1:
                conflicts.append(ev.to_dict())
        return conflicts

    def upcoming_conflicts(self, *, anchor_date: Optional[str] = None) -> List[Dict[str, Any]]:
        """Compare real occurrences. Adjacent events do not overlap."""
        timed = []
        for event in self.list_agenda(view="week", anchor_date=anchor_date):
            try:
                start = _parse_iso_dt(event["start_iso"])
                end = _parse_iso_dt(event["end_iso"])
            except (KeyError, TypeError, ValueError):
                continue
            if start < end:
                timed.append((start, end, event))
        timed.sort(key=lambda item: item[0])
        active = []
        conflicts = []
        for start, end, event in timed:
            active = [(prior_end, prior) for prior_end, prior in active if prior_end > start]
            for prior_end, prior in active:
                conflicts.append({"events": [prior, event], "overlap_seconds": (min(prior_end, end) - start).total_seconds()})
            active.append((end, event))
        return conflicts

    def list_agenda(
        self,
        *,
        view: str = "week",
        anchor_date: Optional[str] = None,
        account_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        anchor = dt.date.fromisoformat(anchor_date) if anchor_date else dt.date.today()
        v = view.lower()
        if v == "day":
            start_d, end_d = anchor, anchor + dt.timedelta(days=1)
        elif v == "month":
            start_d = anchor.replace(day=1)
            next_month = (start_d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
            end_d = next_month
        else:  # week
            start_d = anchor - dt.timedelta(days=anchor.weekday())
            end_d = start_d + dt.timedelta(days=7)

        win_start = dt.datetime.combine(start_d, dt.time.min)
        win_end = dt.datetime.combine(end_d, dt.time.min)
        acc = (account_id or "").lower()

        out = []
        for ev in self._load().values():
            if acc and acc != "all" and ev.account_id.lower() != acc:
                continue
            try:
                s = _parse_iso_dt(ev.start_iso)
                e = _parse_iso_dt(ev.end_iso)
            except Exception:
                continue
            # Expand simple recurrence within window
            if ev.recurrence in ("daily", "weekly"):
                step = dt.timedelta(days=1 if ev.recurrence == "daily" else 7)
                dur = e - s
                cur = s
                while cur < win_start:
                    cur += step
                while cur < win_end:
                    d_copy = ev.to_dict()
                    d_copy["start_iso"] = cur.isoformat(timespec="minutes")
                    d_copy["end_iso"] = (cur + dur).isoformat(timespec="minutes")
                    out.append(d_copy)
                    cur += step
            elif ev.recurrence == "monthly":
                import calendar as _cal
                dur = e - s
                y, m, dom = s.year, s.month, s.day
                for _ in range(120):
                    cur_day = min(dom, _cal.monthrange(y, m)[1])
                    cur = s.replace(year=y, month=m, day=cur_day)
                    if cur >= win_end:
                        break
                    if cur >= win_start:
                        d_copy = ev.to_dict()
                        d_copy["start_iso"] = cur.isoformat(timespec="minutes")
                        d_copy["end_iso"] = (cur + dur).isoformat(timespec="minutes")
                        out.append(d_copy)
                    m += 1
                    if m > 12:
                        m = 1
                        y += 1
            elif s < win_end and e > win_start:
                out.append(ev.to_dict())

        out.sort(key=lambda item: item["start_iso"])
        return out

    def import_ics(self, ics_text: str) -> Dict[str, Any]:
        """Imports VEVENT blocks from an .ics string as IMPORTED_UNVERIFIED."""
        blocks = re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", ics_text or "", flags=re.DOTALL)
        imported = []
        for blk in blocks:
            unfolded = re.sub(r"\r?\n[ \t]", "", blk)
            fields: Dict[str, str] = {}
            for line in unfolded.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    fields[k.split(";")[0].upper().strip()] = v.strip()
            dt_start = _parse_ics_dt(fields.get("DTSTART", ""))
            dt_end = _parse_ics_dt(fields.get("DTEND", "")) or (
                (dt_start + dt.timedelta(hours=1)) if dt_start else None
            )
            if not dt_start or not dt_end:
                continue
            ev = self.add_local_event(
                title=fields.get("SUMMARY", "Imported Event"),
                start_iso=dt_start.isoformat(timespec="minutes"),
                end_iso=dt_end.isoformat(timespec="minutes"),
                location=fields.get("LOCATION", ""),
                description=fields.get("DESCRIPTION", ""),
                provenance="IMPORTED_UNVERIFIED",
            )
            imported.append(ev.to_dict())
        return {"imported_count": len(imported), "events": imported, "provenance": "IMPORTED_UNVERIFIED"}

    def propose_external_invite(
        self,
        *,
        title: str,
        start_iso: str,
        end_iso: str,
        attendees: List[str],
        action: str = "create",
        notes: str = "",
    ) -> Dict[str, Any]:
        """Queues invite creation/reschedule/cancel into Outbox (never sends autonomously)."""
        conflicts = self.detect_conflicts(start_iso, end_iso)
        kind = OutboxKind.CALENDAR_INVITE.value if action == "create" else OutboxKind.CALENDAR_UPDATE.value
        item = self.outbox.create_draft(
            kind=kind,
            recipient=", ".join(attendees),
            subject=f"[{action.upper()}] {title}",
            body=f"When: {start_iso} to {end_iso}\nNotes: {notes}",
            source="calendar_engine",
            metadata={
                "action": action,
                "title": title,
                "start_iso": start_iso,
                "end_iso": end_iso,
                "attendees": list(attendees),
                "conflicts": [c["title"] for c in conflicts],
            },
        )
        return {
            "success": True,
            "auto_sent": False,
            "conflicts": conflicts,
            "outbox_item": item.to_public_dict(),
        }

    def sync_google_calendars(self, account_filter: str = "all", days_ahead: int = 14) -> Dict[str, Any]:
        """Pulls authenticated Personal and College Google Calendar events without fabricating records."""
        want = (account_filter or "all").lower()
        report: Dict[str, Any] = {"personal": "NOT_REQUESTED", "college": "NOT_REQUESTED", "synced": 0}
        events = self._load()
        now_utc = dt.datetime.now(dt.timezone.utc)
        end_utc = now_utc + dt.timedelta(days=max(1, min(30, int(days_ahead))))

        if want in ("all", "personal"):
            try:
                from core.connectors import default_connector_registry
                g = default_connector_registry.get("google")
                if g and hasattr(g, "is_paused") and g.is_paused("personal"):
                    report["personal"] = "PAUSED"
                elif g:
                    email, cal_acc = g._personal_account("calendar_read")
                    st = cal_acc.authorization_status(email)
                    if st == "AUTHORIZATION_SAVED":
                        data = cal_acc.api(
                            "GET",
                            "calendars/primary/events",
                            email,
                            params={
                                "timeMin": now_utc.isoformat(),
                                "timeMax": end_utc.isoformat(),
                                "singleEvents": "true",
                                "orderBy": "startTime",
                                "maxResults": 25,
                            },
                        )
                        report["personal"] = "OFFICIAL_VERIFIED"
                        for row in data.get("items") or []:
                            eid = str(row.get("id") or "")
                            if not eid:
                                continue
                            s_obj = row.get("start") or {}
                            e_obj = row.get("end") or {}
                            s_iso = str(s_obj.get("dateTime") or s_obj.get("date") or "")
                            e_iso = str(e_obj.get("dateTime") or e_obj.get("date") or s_iso)
                            events[f"gcal_pers_{eid}"] = CalendarEvent(
                                event_id=f"gcal_pers_{eid}",
                                title=str(row.get("summary") or "Google Event"),
                                start_iso=s_iso,
                                end_iso=e_iso,
                                location=str(row.get("location") or ""),
                                description=str(row.get("description") or "")[:300],
                                source="google_calendar",
                                provenance="OFFICIAL_VERIFIED",
                                account_id="personal",
                                account_email=email,
                            )
                            report["synced"] += 1
                    else:
                        report["personal"] = st
            except Exception as exc:
                report["personal"] = str(exc)

        if want in ("all", "college"):
            try:
                from actions.college_intelligence import get_college_intelligence
                from core.connectors import default_connector_registry
                g = default_connector_registry.get("google")
                if g and hasattr(g, "is_paused") and g.is_paused("college"):
                    report["college"] = "PAUSED"
                else:
                    ci = get_college_intelligence()
                    email = str(ci.config().get("email") or "")
                    res = ci.fetch_calendar_events(days_ahead=days_ahead, max_results=25)
                    report["college"] = res.get("status", "READ_VERIFIED")
                    college_rows = res.get("all_events") if isinstance(res.get("all_events"), list) else (res.get("events") or [])
                    for row in college_rows:
                        eid = str(row.get("id") or "")
                        if not eid:
                            continue
                        events[f"gcal_col_{eid}"] = CalendarEvent(
                            event_id=f"gcal_col_{eid}",
                            title=str(row.get("summary") or "College Event"),
                            start_iso=str(row.get("start_local") or row.get("start") or ""),
                            end_iso=str(row.get("end_local") or row.get("end") or ""),
                            location=str(row.get("location") or ""),
                            source="google_calendar",
                            provenance="OFFICIAL_VERIFIED",
                            account_id="college",
                            account_email=email,
                        )
                        report["synced"] += 1
            except Exception as exc:
                report["college"] = str(exc)

        self._save(events)
        return report


_DEFAULT_CALENDAR = CalendarEngine()


def get_calendar_engine() -> CalendarEngine:
    return _DEFAULT_CALENDAR
