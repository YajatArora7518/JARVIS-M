"""core/boards_engine.py
Workspace Boards Manager for J.A.R.V.I.S Productivity Workspace.

Manages independent contextual boards:
  - Personal
  - College
  - Development
  - Research

Each board preserves its associated Frames, chat threads, layout preferences,
saved views, and connected sources without destroying shared JARVIS history when
switching between boards.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root


DEFAULT_BOARD_SPECS: List[Dict[str, Any]] = [
    {
        "board_id": "personal",
        "name": "Personal",
        "description": "Inbox, weekly agenda, tasks, reminders & daily assistant chats.",
        "default_section": "Home",
        "connected_sources": ["google", "microsoft_outlook", "whatsapp"],
        "suggested_frame_types": ["mail_inbox", "calendar", "todo", "outbox"],
    },
    {
        "board_id": "college",
        "name": "College",
        "description": "SNU 16-session timetable, attendance provenance, assignments & academic mail.",
        "default_section": "College",
        "connected_sources": ["university", "google"],
        "suggested_frame_types": ["college_erp", "pdf_viewer", "todo", "mail_inbox"],
    },
    {
        "board_id": "development",
        "name": "Development",
        "description": "Coding tasks (Qwen 2.5), GitHub repos, project docs, system health & MCP.",
        "default_section": "Frames",
        "connected_sources": ["github"],
        "suggested_frame_types": ["document", "code_diff", "system_health", "notes"],
    },
    {
        "board_id": "research",
        "name": "Research",
        "description": "Web pages as live frames, PDFs, source-cited reports & revision plans.",
        "default_section": "Documents",
        "connected_sources": ["google"],
        "suggested_frame_types": ["report", "web_page", "pdf_viewer", "datasheet"],
    },
]


def _boards_path(storage_path: Optional[Path] = None) -> Path:
    if storage_path is not None:
        return Path(storage_path)
    return profile_root() / "workspace" / "boards.json"


@dataclass
class WorkspaceBoard:
    board_id: str
    name: str
    description: str = ""
    default_section: str = "Home"
    connected_sources: List[str] = field(default_factory=list)
    suggested_frame_types: List[str] = field(default_factory=list)
    pinned_frame_ids: List[str] = field(default_factory=list)
    chat_thread_ids: List[str] = field(default_factory=list)
    active_thread_id: str = ""
    saved_views: List[Dict[str, Any]] = field(default_factory=list)
    layout_prefs: Dict[str, Any] = field(default_factory=dict)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "board_id": self.board_id,
            "name": self.name,
            "description": self.description,
            "default_section": self.default_section,
            "connected_sources": list(self.connected_sources),
            "suggested_frame_types": list(self.suggested_frame_types),
            "pinned_frame_ids": list(self.pinned_frame_ids),
            "chat_thread_ids": list(self.chat_thread_ids),
            "active_thread_id": self.active_thread_id,
            "saved_views": list(self.saved_views),
            "layout_prefs": dict(self.layout_prefs),
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "WorkspaceBoard":
        return cls(
            board_id=str(data.get("board_id", "personal")),
            name=str(data.get("name", "Personal")),
            description=str(data.get("description", "")),
            default_section=str(data.get("default_section", "Home")),
            connected_sources=list(data.get("connected_sources") or []),
            suggested_frame_types=list(data.get("suggested_frame_types") or []),
            pinned_frame_ids=list(data.get("pinned_frame_ids") or []),
            chat_thread_ids=list(data.get("chat_thread_ids") or []),
            active_thread_id=str(data.get("active_thread_id", "")),
            saved_views=list(data.get("saved_views") or []),
            layout_prefs=dict(data.get("layout_prefs") or {}),
            updated_at=float(data.get("updated_at") or time.time()),
        )


class BoardsEngine:
    """Thread-safe persistent Boards manager preserving cross-board history and frames."""

    def __init__(self, storage_path: Optional[Path] = None):
        self._explicit_path = Path(storage_path) if storage_path is not None else None
        self._lock = threading.RLock()

    @property
    def storage_path(self) -> Path:
        return _boards_path(self._explicit_path)

    def _load_raw(self) -> Dict[str, Any]:
        raw = safe_read_json(self.storage_path, default={}) or {}
        boards_list = raw.get("boards", []) if isinstance(raw, dict) else []
        by_id: Dict[str, WorkspaceBoard] = {}
        _retired_tokens = {"stock", "stocks", "stock_market", "stock_watchlist", "market_watch", "frm_stock_watchlist", "frm_stock_market"}
        for item in boards_list:
            if isinstance(item, dict) and item.get("board_id"):
                b = WorkspaceBoard.from_dict(item)
                b.connected_sources = [s for s in b.connected_sources if str(s).strip().lower() not in _retired_tokens]
                b.suggested_frame_types = [s for s in b.suggested_frame_types if str(s).strip().lower() not in _retired_tokens]
                b.pinned_frame_ids = [s for s in b.pinned_frame_ids if str(s).strip().lower() not in _retired_tokens]
                by_id[b.board_id] = b
        for spec in DEFAULT_BOARD_SPECS:
            bid = spec["board_id"]
            if bid not in by_id:
                by_id[bid] = WorkspaceBoard.from_dict(spec)
        active = str(raw.get("active_board_id") or "personal")
        if active not in by_id:
            active = "personal"
        return {"active_board_id": active, "boards": by_id}

    def _save_raw(self, state: Dict[str, Any]) -> None:
        atomic_write_json(
            self.storage_path,
            {
                "version": 1,
                "active_board_id": state["active_board_id"],
                "updated_at": time.time(),
                "boards": [b.to_dict() for b in state["boards"].values()],
            },
        )

    def list_boards(self) -> List[Dict[str, Any]]:
        with self._lock:
            state = self._load_raw()
            active = state["active_board_id"]
            out = []
            for b in state["boards"].values():
                d = b.to_dict()
                d["is_active"] = b.board_id == active
                out.append(d)
            return out

    def get_active_board(self) -> WorkspaceBoard:
        with self._lock:
            state = self._load_raw()
            return state["boards"][state["active_board_id"]]

    def get_board(self, board_id: str) -> Optional[WorkspaceBoard]:
        with self._lock:
            return self._load_raw()["boards"].get(board_id)

    def switch_board(self, board_id: str) -> WorkspaceBoard:
        with self._lock:
            state = self._load_raw()
            if board_id not in state["boards"]:
                raise KeyError(f"Unknown board: {board_id}")
            state["active_board_id"] = board_id
            state["boards"][board_id].updated_at = time.time()
            self._save_raw(state)
            return state["boards"][board_id]

    def attach_frame(self, board_id: str, frame_id: str) -> WorkspaceBoard:
        with self._lock:
            state = self._load_raw()
            b = state["boards"].get(board_id)
            if not b:
                raise KeyError(f"Unknown board: {board_id}")
            if frame_id and frame_id not in b.pinned_frame_ids:
                b.pinned_frame_ids.append(frame_id)
                b.updated_at = time.time()
                self._save_raw(state)
            return b

    def attach_chat_thread(self, board_id: str, thread_id: str, *, make_active: bool = True) -> WorkspaceBoard:
        with self._lock:
            state = self._load_raw()
            b = state["boards"].get(board_id)
            if not b:
                raise KeyError(f"Unknown board: {board_id}")
            if thread_id and thread_id not in b.chat_thread_ids:
                b.chat_thread_ids.append(thread_id)
            if make_active and thread_id:
                b.active_thread_id = thread_id
            b.updated_at = time.time()
            self._save_raw(state)
            return b

    def save_board_layout(self, board_id: str, layout_prefs: Dict[str, Any]) -> WorkspaceBoard:
        with self._lock:
            state = self._load_raw()
            b = state["boards"].get(board_id)
            if not b:
                raise KeyError(f"Unknown board: {board_id}")
            b.layout_prefs.update(dict(layout_prefs or {}))
            b.updated_at = time.time()
            self._save_raw(state)
            return b


_DEFAULT_BOARDS = BoardsEngine()


def get_boards_engine() -> BoardsEngine:
    return _DEFAULT_BOARDS


def _ui_prefs_path() -> Path:
    return profile_root() / "settings" / "workspace_prefs.json"


def get_ui_launch_preference() -> str:
    """Single primary desktop interface: always Pure-White J.A.R.V.I.S Productivity Workspace."""
    data = safe_read_json(_ui_prefs_path(), default={}) or {}
    val = str(data.get("default_interface") or "workspace").lower()
    return "workspace" if val in ("workspace", "hud", "") else "workspace"


def set_ui_launch_preference(mode: str) -> str:
    """Persist workspace-only UI mode (legacy HUD launch is archived and disabled)."""
    _ = mode
    atomic_write_json(_ui_prefs_path(), {"default_interface": "workspace", "updated_at": time.time()})
    return "workspace"
