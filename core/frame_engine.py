"""core/frame_engine.py
Universal Typed Interactive Frame Engine for J.A.R.V.I.S Productivity Workspace.

Manages persistent side-by-side interactive frames inside the J.A.R.V.I.S workspace
model (Mail, Calendar, Todo, Documents, PDF Viewer, Datasheets, Images, Reports,
Web Pages, Notes, Terminal, Code Diff, System Health, Stock Market, College ERP,
Outbox) with full lifecycle state transitions, provenance badges, search, stale
tracking, and conversational auto-opening hooks.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root


class FrameType(str, Enum):
    EMAIL = "email"
    MAIL_INBOX = "mail_inbox"
    CALENDAR = "calendar"
    TODO = "todo"
    DOCUMENT = "document"
    PDF_VIEWER = "pdf_viewer"
    DATASHEET = "datasheet"
    IMAGE = "image"
    REPORT = "report"
    WEB_PAGE = "web_page"
    NOTES = "notes"
    TERMINAL = "terminal"
    CODE_DIFF = "code_diff"
    SYSTEM_HEALTH = "system_health"
    STOCK_MARKET = "stock_market"
    COLLEGE_ERP = "college_erp"
    OUTBOX = "outbox"


class FrameLifecycleState(str, Enum):
    CREATED = "CREATED"
    OPEN = "OPEN"
    PINNED = "PINNED"
    SIDE = "SIDE"
    EXPANDED = "EXPANDED"
    MINIMIZED = "MINIMIZED"
    RESTORED = "RESTORED"
    ARCHIVED = "ARCHIVED"


DEFAULT_STALE_AFTER_SEC = 1800.0  # 30 minutes


def _frames_path(storage_path: Optional[Path] = None) -> Path:
    if storage_path is not None:
        return Path(storage_path)
    return profile_root() / "workspace" / "frames.json"


@dataclass
class FrameItem:
    frame_id: str
    frame_type: str
    title: str
    subtitle: str = ""
    payload: Dict[str, Any] = field(default_factory=dict)
    source_provenance: str = "USER_REPORTED"
    citations: List[Dict[str, Any]] = field(default_factory=list)
    context_actions: List[str] = field(default_factory=lambda: ["refresh", "pin", "expand", "minimize", "archive"])
    lifecycle_state: str = FrameLifecycleState.OPEN.value
    previous_state: str = FrameLifecycleState.OPEN.value
    pinned: bool = False
    thread_id: str = ""
    stale_after_sec: float = DEFAULT_STALE_AFTER_SEC
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    last_refreshed_at: float = field(default_factory=time.time)

    def is_stale(self, now: Optional[float] = None) -> bool:
        if self.stale_after_sec <= 0:
            return False
        t = time.time() if now is None else now
        return (t - float(self.last_refreshed_at or self.updated_at)) > float(self.stale_after_sec)

    def to_dict(self, now: Optional[float] = None) -> Dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "frame_type": self.frame_type,
            "title": self.title,
            "subtitle": self.subtitle,
            "payload": dict(self.payload),
            "source_provenance": self.source_provenance,
            "citations": list(self.citations),
            "context_actions": list(self.context_actions),
            "lifecycle_state": self.lifecycle_state,
            "previous_state": self.previous_state,
            "pinned": self.pinned,
            "thread_id": self.thread_id,
            "stale_after_sec": self.stale_after_sec,
            "is_stale": self.is_stale(now),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_refreshed_at": self.last_refreshed_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FrameItem":
        return cls(
            frame_id=str(data.get("frame_id", "")),
            frame_type=str(data.get("frame_type", FrameType.NOTES.value)),
            title=str(data.get("title", "Untitled Frame")),
            subtitle=str(data.get("subtitle", "")),
            payload=dict(data.get("payload") or {}),
            source_provenance=str(data.get("source_provenance", "USER_REPORTED")),
            citations=list(data.get("citations") or []),
            context_actions=list(data.get("context_actions") or ["refresh", "pin", "expand", "minimize", "archive"]),
            lifecycle_state=str(data.get("lifecycle_state", FrameLifecycleState.OPEN.value)),
            previous_state=str(data.get("previous_state", FrameLifecycleState.OPEN.value)),
            pinned=bool(data.get("pinned", False)),
            thread_id=str(data.get("thread_id", "")),
            stale_after_sec=float(data.get("stale_after_sec", DEFAULT_STALE_AFTER_SEC)),
            created_at=float(data.get("created_at") or time.time()),
            updated_at=float(data.get("updated_at") or time.time()),
            last_refreshed_at=float(data.get("last_refreshed_at") or time.time()),
        )


class FrameEngine:
    """Thread-safe persistent interactive Frame Engine with refresh callbacks."""

    def __init__(self, storage_path: Optional[Path] = None):
        self._explicit_path = Path(storage_path) if storage_path is not None else None
        self._lock = threading.RLock()
        self._refreshers: Dict[str, Callable[[FrameItem], Dict[str, Any]]] = {}
        self._cache_sig: Optional[tuple] = None
        self._cache_rows: Optional[List[Dict[str, Any]]] = None

    @property
    def storage_path(self) -> Path:
        return _frames_path(self._explicit_path)

    def _file_sig(self, path: Path) -> tuple:
        try:
            st = path.stat()
            return (str(path), st.st_mtime_ns, st.st_size)
        except OSError:
            return (str(path), 0, -1)

    def _load(self) -> Dict[str, FrameItem]:
        path = self.storage_path
        sig = self._file_sig(path)
        if self._cache_rows is not None and self._cache_sig == sig:
            return {
                str(item["frame_id"]): FrameItem.from_dict(item)
                for item in self._cache_rows
                if isinstance(item, dict) and item.get("frame_id")
            }
        raw = safe_read_json(path, default={}) or {}
        entries = raw.get("frames", []) if isinstance(raw, dict) else []
        loaded: Dict[str, FrameItem] = {}
        clean_rows: List[Dict[str, Any]] = []
        for item in entries:
            if isinstance(item, dict) and item.get("frame_id"):
                frame = FrameItem.from_dict(item)
                loaded[frame.frame_id] = frame
                clean_rows.append(frame.to_dict())
        self._cache_sig = self._file_sig(path)
        self._cache_rows = clean_rows
        return loaded

    def _save(self, frames: Dict[str, FrameItem]) -> None:
        rows = [f.to_dict() for f in frames.values()]
        payload = {
            "version": 1,
            "updated_at": time.time(),
            "frames": rows,
        }
        path = self.storage_path
        atomic_write_json(path, payload)
        self._cache_sig = self._file_sig(path)
        self._cache_rows = rows

    def register_refresher(
        self,
        frame_type: str,
        callback: Callable[[FrameItem], Dict[str, Any]],
    ) -> None:
        key = frame_type.value if isinstance(frame_type, FrameType) else str(frame_type)
        with self._lock:
            self._refreshers[key] = callback

    def create_frame(
        self,
        frame_type: str,
        title: str,
        *,
        subtitle: str = "",
        payload: Optional[Dict[str, Any]] = None,
        source_provenance: str = "USER_REPORTED",
        citations: Optional[List[Dict[str, Any]]] = None,
        context_actions: Optional[List[str]] = None,
        thread_id: str = "",
        initial_state: str = FrameLifecycleState.OPEN.value,
        stale_after_sec: float = DEFAULT_STALE_AFTER_SEC,
        frame_id: Optional[str] = None,
    ) -> FrameItem:
        ft = frame_type.value if isinstance(frame_type, FrameType) else str(frame_type)
        valid_types = {t.value for t in FrameType}
        if ft not in valid_types:
            raise ValueError(f"Unsupported frame_type: {ft!r}")

        with self._lock:
            frames = self._load()
            now = time.time()
            fid = frame_id or f"frm_{uuid.uuid4().hex[:10]}"
            existing = frames.get(fid)
            created_at = existing.created_at if existing else now
            frame = FrameItem(
                frame_id=fid,
                frame_type=ft,
                title=str(title or ft.replace("_", " ").title()),
                subtitle=str(subtitle or ""),
                payload=dict(payload or {}),
                source_provenance=str(source_provenance or "USER_REPORTED"),
                citations=list(citations or []),
                context_actions=list(context_actions or ["refresh", "pin", "expand", "minimize", "archive"]),
                lifecycle_state=initial_state.value if isinstance(initial_state, FrameLifecycleState) else str(initial_state),
                previous_state=existing.lifecycle_state if existing else FrameLifecycleState.CREATED.value,
                pinned=existing.pinned if existing else False,
                thread_id=str(thread_id or (existing.thread_id if existing else "")),
                stale_after_sec=float(stale_after_sec),
                created_at=created_at,
                updated_at=now,
                last_refreshed_at=now,
            )
            frames[fid] = frame
            self._save(frames)
            return frame

    def get_frame(self, frame_id: str) -> Optional[FrameItem]:
        with self._lock:
            return self._load().get(frame_id)

    def transition(self, frame_id: str, target_state: str) -> FrameItem:
        """Executes lifecycle transitions: Create -> Open -> Pin -> Side -> Expand -> Minimize -> Restore -> Archive."""
        state = target_state.value if isinstance(target_state, FrameLifecycleState) else str(target_state).upper()
        valid_states = {s.value for s in FrameLifecycleState}
        if state not in valid_states:
            raise ValueError(f"Unsupported lifecycle state: {state!r}")

        with self._lock:
            frames = self._load()
            frame = frames.get(frame_id)
            if not frame:
                raise KeyError(f"Frame not found: {frame_id}")

            now = time.time()
            if state == FrameLifecycleState.RESTORED.value:
                restore_to = frame.previous_state if frame.previous_state not in (
                    FrameLifecycleState.CREATED.value,
                    FrameLifecycleState.MINIMIZED.value,
                    FrameLifecycleState.ARCHIVED.value,
                    FrameLifecycleState.RESTORED.value,
                ) else FrameLifecycleState.OPEN.value
                frame.previous_state = frame.lifecycle_state
                frame.lifecycle_state = restore_to
            elif state == FrameLifecycleState.PINNED.value:
                frame.pinned = True
                if frame.lifecycle_state in (FrameLifecycleState.MINIMIZED.value, FrameLifecycleState.ARCHIVED.value, FrameLifecycleState.CREATED.value):
                    frame.previous_state = frame.lifecycle_state
                    frame.lifecycle_state = FrameLifecycleState.OPEN.value
            else:
                frame.previous_state = frame.lifecycle_state
                frame.lifecycle_state = state
                if state == FrameLifecycleState.ARCHIVED.value:
                    frame.pinned = False

            frame.updated_at = now
            frames[frame_id] = frame
            self._save(frames)
            return frame

    def unpin(self, frame_id: str) -> FrameItem:
        with self._lock:
            frames = self._load()
            frame = frames.get(frame_id)
            if not frame:
                raise KeyError(f"Frame not found: {frame_id}")
            frame.pinned = False
            frame.updated_at = time.time()
            frames[frame_id] = frame
            self._save(frames)
            return frame

    def update_payload(
        self,
        frame_id: str,
        payload: Dict[str, Any],
        *,
        subtitle: Optional[str] = None,
        source_provenance: Optional[str] = None,
        citations: Optional[List[Dict[str, Any]]] = None,
    ) -> FrameItem:
        with self._lock:
            frames = self._load()
            frame = frames.get(frame_id)
            if not frame:
                raise KeyError(f"Frame not found: {frame_id}")
            now = time.time()
            frame.payload = dict(payload or {})
            if subtitle is not None:
                frame.subtitle = str(subtitle)
            if source_provenance is not None:
                frame.source_provenance = str(source_provenance)
            if citations is not None:
                frame.citations = list(citations)
            frame.updated_at = now
            frame.last_refreshed_at = now
            frames[frame_id] = frame
            self._save(frames)
            return frame

    def refresh_frame(self, frame_id: str) -> Dict[str, Any]:
        with self._lock:
            frame = self._load().get(frame_id)
            if not frame:
                raise KeyError(f"Frame not found: {frame_id}")
            refresher = self._refreshers.get(frame.frame_type)
        if not refresher:
            return {"refreshed": False, "reason": "NO_LIVE_REFRESHER", "frame": frame.to_dict()}
        result = refresher(frame) or {}
        if result.get("payload") is not None:
            updated = self.update_payload(
                frame_id,
                result["payload"],
                subtitle=result.get("subtitle"),
                source_provenance=result.get("source_provenance"),
                citations=result.get("citations"),
            )
            return {"refreshed": True, "frame": updated.to_dict()}
        return {"refreshed": False, "reason": str(result.get("error") or "UNCHANGED"), "frame": frame.to_dict()}

    def list_frames(
        self,
        *,
        include_archived: bool = False,
        frame_type: Optional[str] = None,
        thread_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        with self._lock:
            frames = self._load().values()
            out = []
            for frame in frames:
                if not include_archived and frame.lifecycle_state == FrameLifecycleState.ARCHIVED.value:
                    continue
                if frame_type and frame.frame_type != frame_type:
                    continue
                if thread_id and frame.thread_id != thread_id:
                    continue
                out.append(frame)
            out.sort(key=lambda f: (not f.pinned, -f.updated_at))
            return [f.to_dict() for f in out]

    def search_frames(self, query: str, *, include_archived: bool = True) -> List[Dict[str, Any]]:
        q = (query or "").strip().lower()
        if not q:
            return self.list_frames(include_archived=include_archived)
        with self._lock:
            frames = self._load().values()
            hits = []
            for frame in frames:
                if not include_archived and frame.lifecycle_state == FrameLifecycleState.ARCHIVED.value:
                    continue
                blob = f"{frame.title} {frame.subtitle} {frame.frame_type} {frame.payload}".lower()
                if q in blob:
                    hits.append(frame.to_dict())
            hits.sort(key=lambda d: (not d["pinned"], -d["updated_at"]))
            return hits

    def open_for_intent(self, intent: str, data: Optional[Dict[str, Any]] = None, *, thread_id: str = "") -> Optional[FrameItem]:
        """Conversational hook that opens or refreshes an appropriate typed frame."""
        intent_u = (intent or "").upper()
        payload = dict(data or {})
        if "STOCK" in intent_u:
            sym = str(payload.get("symbol") or "NIFTY").upper()
            return self.create_frame(
                FrameType.STOCK_MARKET,
                title=f"Market: {sym}",
                subtitle="Read-only Stock Market Frame",
                payload=payload,
                source_provenance=str(payload.get("provenance") or "OFFICIAL_VERIFIED"),
                context_actions=["refresh", "pin", "expand"],
                thread_id=thread_id,
                frame_id=f"frm_stock_{sym}",
            )
        if any(k in intent_u for k in ("COLLEGE", "ATTENDANCE", "TIMETABLE", "SCHEDULE")):
            title = "College Attendance" if "ATTENDANCE" in intent_u else ("College Timetable" if any(x in intent_u for x in ("TIMETABLE", "SCHEDULE")) else "SNU Academic Intelligence")
            fid = "frm_college_attendance" if "ATTENDANCE" in intent_u else "frm_college_erp"
            return self.create_frame(
                FrameType.COLLEGE_ERP,
                title=str(payload.get("title") or title),
                subtitle="SNU Attendance & Timetable",
                payload=payload,
                source_provenance=str(payload.get("provenance") or "USER_REPORTED"),
                context_actions=["refresh", "pin", "expand"],
                thread_id=thread_id,
                frame_id=fid,
            )
        if any(k in intent_u for k in ("MAIL", "EMAIL", "INBOX")):
            return self.create_frame(
                FrameType.MAIL_INBOX,
                title=str(payload.get("title") or "Mail Intelligence"),
                subtitle="Inbox, Unanswered & Reply Studio",
                payload=payload,
                source_provenance=str(payload.get("provenance") or "AUTHORIZATION_REQUIRED"),
                context_actions=["refresh", "pin", "send_to_outbox"],
                thread_id=thread_id,
                frame_id="frm_mail_inbox",
            )
        if any(k in intent_u for k in ("CALENDAR", "EVENT")):
            return self.create_frame(
                FrameType.CALENDAR,
                title="Calendar & Conflicts",
                subtitle="Day / Week / Month Agenda",
                payload=payload,
                source_provenance=str(payload.get("provenance") or "USER_REPORTED"),
                context_actions=["refresh", "pin", "send_to_outbox"],
                thread_id=thread_id,
                frame_id="frm_calendar",
            )
        if any(k in intent_u for k in ("SEARCH", "RESEARCH", "WEB", "NEWS")):
            return self.create_frame(
                FrameType.REPORT,
                title=str(payload.get("title") or "Research Brief"),
                subtitle="Source-Cited Summary",
                payload=payload,
                source_provenance="OFFICIAL_VERIFIED",
                citations=list(payload.get("citations") or []),
                context_actions=["pin", "expand", "archive"],
                thread_id=thread_id,
            )
        return None


def refresh_stock_market_frame(frame: FrameItem) -> Dict[str, Any]:
    """Read-only adapter populating Stock Market frame from existing StockMarketEngine."""
    try:
        from actions.stock_market import stock_market_engine
        symbol = str(frame.payload.get("symbol") or "NIFTY")
        res = stock_market_engine.get_quote(symbol)
        mkt = stock_market_engine.get_market_status()
        enriched = dict(res) if isinstance(res, dict) else {"raw": res}
        enriched.setdefault("symbol", symbol)
        enriched.setdefault("exchange", "NSE" if str(enriched.get("symbol", "")).endswith((".NS", "^NSEI", "^NSEBANK")) else "GLOBAL")
        enriched["market_hours"] = mkt
        enriched["read_only"] = True
        enriched["freshness"] = "LIVE" if enriched.get("success") else "UNAVAILABLE"
        return {
            "payload": enriched,
            "subtitle": f"{enriched.get('exchange', '')} {enriched.get('currency', '')} · Market: {mkt.get('status', mkt) if isinstance(mkt, dict) else mkt}".strip(" ·"),
            "source_provenance": "OFFICIAL_VERIFIED" if enriched.get("success") else "UNAVAILABLE",
        }
    except Exception as exc:
        return {"error": str(exc)}


_DEFAULT_FRAME_ENGINE = FrameEngine()
_DEFAULT_FRAME_ENGINE.register_refresher(FrameType.STOCK_MARKET.value, refresh_stock_market_frame)


def get_frame_engine() -> FrameEngine:
    return _DEFAULT_FRAME_ENGINE
